"""Module 1: Repository Ingestion service with safe ZIP validation and isolated extraction."""

from __future__ import annotations

import ast
import asyncio
import base64
import binascii
import hashlib
import io
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path
from uuid import uuid4

from app.core.errors import (
    GitIngestionError,
    SandboxUnavailableError,
    SecurityPolicyError,
    ValidationFailedError,
)
from app.core.logging import get_logger
from app.core.security import sanitize_relative_path, validate_upload_limits
from app.models.common import PhaseStatus
from app.models.repository import (
    Repository,
    RepositoryFile,
    RepositorySourceType,
    RepositoryUploadRequest,
    RepositoryUploadResponse,
)
from app.services.container_sandbox import DockerContainerExecutor, SandboxCommandSpec
from app.services.file_classifier import (
    detect_language,
    is_binary_content,
    is_secret_path,
    is_test_path,
)
from app.services.interfaces import PipelineService
from app.services.storage import LocalRepositoryStorage

logger = get_logger("repository_ingestion")

_CHUNK_SIZE = 65_536
_ZIP_MAGIC_PREFIXES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_SAFE_GIT_REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,128}$")
_FULL_SHA40_RE = re.compile(r"^[a-fA-F0-9]{40}$")


class RepositoryIngestionService(PipelineService):
    """Handles safe intake, ZIP validation, path-safe extraction, hashing, and indexing."""

    module_id = "repository_ingestion"
    display_name = "Repository Ingestion"
    stage_order = 1
    phase_status = PhaseStatus.IMPLEMENTED

    def __init__(self, config) -> None:
        super().__init__(config)
        self.storage = LocalRepositoryStorage(config)

    def validate_upload_request(self, request: RepositoryUploadRequest) -> None:
        """Validate upload bounds against configured platform security limits."""
        if request.archive_size_bytes is not None:
            validate_upload_limits(
                total_bytes=request.archive_size_bytes,
                file_count=0,
                max_upload_bytes=self.config.max_upload_bytes,
                max_files_per_repo=self.config.max_files_per_repo,
            )

    async def ingest(self, request: RepositoryUploadRequest) -> RepositoryUploadResponse:
        """Ingest a repository from JSON upload request (base64 ZIP or verified git_https clone)."""
        self.validate_upload_request(request)

        if request.source_type == RepositorySourceType.GIT_HTTPS:
            return await self.ingest_git_repo(
                name=request.name,
                git_url=str(request.git_url),
                git_ref=request.git_ref,
                commit_sha=request.commit_sha,
                hackathon_mode=request.hackathon_mode,
                verify_baseline_tests=request.verify_baseline_tests,
            )

        if not request.archive_base64:
            raise ValidationFailedError(
                "archive_base64 is required when uploading a ZIP repository via JSON.",
                error_code="MISSING_ARCHIVE_PAYLOAD",
            )

        try:
            raw_bytes = base64.b64decode(request.archive_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValidationFailedError(
                "archive_base64 is not valid base64-encoded data.",
                error_code="INVALID_BASE64_ARCHIVE",
            ) from exc

        if request.archive_size_bytes is not None and len(raw_bytes) != request.archive_size_bytes:
            raise ValidationFailedError(
                (
                    f"Decoded archive size ({len(raw_bytes)} bytes) does not match "
                    f"declared archive_size_bytes ({request.archive_size_bytes})."
                ),
                error_code="ARCHIVE_SIZE_MISMATCH",
            )

        return await self.ingest_zip_bytes(
            name=request.name,
            filename=request.archive_filename or f"{request.name}.zip",
            raw_bytes=raw_bytes,
            expected_sha256=request.archive_sha256,
        )

    async def ingest_zip_bytes(
        self,
        *,
        name: str,
        filename: str,
        raw_bytes: bytes,
        expected_sha256: str | None = None,
    ) -> RepositoryUploadResponse:
        """Validate and safely extract a ZIP archive into repository-isolated local storage."""
        clean_filename = sanitize_relative_path(filename)
        if not clean_filename.lower().endswith(".zip"):
            raise SecurityPolicyError(
                f"Unsupported archive format for {clean_filename!r}. Only .zip uploads are supported.",
                error_code="UNSUPPORTED_ARCHIVE_FORMAT",
            )

        if not raw_bytes:
            raise ValidationFailedError(
                "Uploaded ZIP file is empty (0 bytes).",
                error_code="EMPTY_UPLOAD",
            )

        validate_upload_limits(
            total_bytes=len(raw_bytes),
            file_count=0,
            max_upload_bytes=self.config.max_upload_bytes,
            max_files_per_repo=self.config.max_files_per_repo,
        )

        if expected_sha256 is not None:
            actual_digest = hashlib.sha256(raw_bytes).hexdigest().lower()
            if actual_digest != expected_sha256.lower():
                raise SecurityPolicyError(
                    "Uploaded archive SHA-256 digest does not match declared archive_sha256.",
                    error_code="ARCHIVE_CHECKSUM_MISMATCH",
                )

        if not raw_bytes.startswith(_ZIP_MAGIC_PREFIXES):
            raise ValidationFailedError(
                "Uploaded file is not a valid ZIP archive.",
                error_code="INVALID_ZIP_ARCHIVE",
            )

        repo_id = uuid4()
        workspace_root = self.storage.initialize_workspace(repo_id).resolve()

        try:
            repo_files, total_extracted_bytes, lang_bytes = self._extract_zip_safely(
                raw_bytes=raw_bytes,
                workspace_root=workspace_root,
            )
        except Exception:
            self.storage.cleanup_repository(repo_id)
            raise

        primary_language = (
            max(lang_bytes.items(), key=lambda item: item[1])[0] if lang_bytes else None
        )

        repository = Repository(
            id=repo_id,
            name=name,
            source_type=RepositorySourceType.ARCHIVE_UPLOAD,
            source_reference=clean_filename,
            total_files=len(repo_files),
            total_bytes=total_extracted_bytes,
            primary_language=primary_language,
            files=repo_files,
        )
        self.storage.save_repository(repository)
        logger.info(
            "Ingested repository repo_id=%s name=%s files=%d bytes=%d",
            repository.id,
            repository.name,
            repository.total_files,
            repository.total_bytes,
        )
        return RepositoryUploadResponse(repository=repository)

    def _extract_zip_safely(
        self,
        *,
        raw_bytes: bytes,
        workspace_root: Path,
    ) -> tuple[list[RepositoryFile], int, dict[str, int]]:
        """Extract regular files from a ZIP buffer while blocking traversal, symlinks, and zip bombs."""
        try:
            zf_ctx = zipfile.ZipFile(io.BytesIO(raw_bytes), mode="r")
        except (zipfile.BadZipFile, OSError) as exc:
            raise ValidationFailedError(
                "Uploaded ZIP archive is corrupted or unreadable.",
                error_code="INVALID_ZIP_ARCHIVE",
            ) from exc

        repo_files: list[RepositoryFile] = []
        seen_paths: set[str] = set()
        total_extracted_bytes = 0
        language_bytes: dict[str, int] = {}

        with zf_ctx as zf:
            for info in zf.infolist():
                if info.flag_bits & 0x1:
                    raise SecurityPolicyError(
                        f"Encrypted ZIP entries are not permitted: {info.filename!r}",
                        error_code="ENCRYPTED_ARCHIVE_ENTRY",
                    )

                unix_mode = (info.external_attr >> 16) & 0o170000
                if unix_mode != 0:
                    if stat.S_ISLNK(unix_mode):
                        raise SecurityPolicyError(
                            f"Symbolic links inside ZIP archives are forbidden: {info.filename!r}",
                            error_code="SYMLINK_ENTRY_FORBIDDEN",
                        )
                    if not (stat.S_ISREG(unix_mode) or stat.S_ISDIR(unix_mode)):
                        raise SecurityPolicyError(
                            f"Special non-regular archive entry forbidden: {info.filename!r}",
                            error_code="UNSUPPORTED_ARCHIVE_ENTRY",
                        )

                if info.is_dir():
                    if info.filename and info.filename.strip("/"):
                        sanitize_relative_path(info.filename.rstrip("/"))
                    continue

                rel_path = sanitize_relative_path(info.filename)
                if rel_path in seen_paths:
                    raise ValidationFailedError(
                        f"Duplicate file path in archive: {rel_path!r}",
                        error_code="DUPLICATE_ARCHIVE_PATH",
                    )
                seen_paths.add(rel_path)

                if len(repo_files) + 1 > self.config.max_files_per_repo:
                    raise SecurityPolicyError(
                        f"Archive exceeds maximum file limit ({self.config.max_files_per_repo}).",
                        error_code="FILE_COUNT_EXCEEDED",
                    )

                if info.file_size > self.config.max_single_file_bytes:
                    raise SecurityPolicyError(
                        (
                            f"Archive entry {rel_path!r} ({info.file_size} bytes) exceeds "
                            f"max_single_file_bytes ({self.config.max_single_file_bytes})."
                        ),
                        error_code="SINGLE_FILE_SIZE_EXCEEDED",
                    )

                target_path = (workspace_root / rel_path).resolve()
                if not target_path.is_relative_to(workspace_root):
                    raise SecurityPolicyError(
                        f"Extracted path escapes workspace root: {rel_path!r}",
                        error_code="PATH_TRAVERSAL_REJECTED",
                    )
                target_path.parent.mkdir(parents=True, exist_ok=True)

                file_hash = hashlib.sha256()
                actual_size = 0
                sample_head = bytearray()

                with zf.open(info, mode="r") as src, target_path.open("wb") as dst:
                    while True:
                        chunk = src.read(_CHUNK_SIZE)
                        if not chunk:
                            break
                        actual_size += len(chunk)
                        if actual_size > self.config.max_single_file_bytes:
                            raise SecurityPolicyError(
                                f"Decompressed entry {rel_path!r} exceeds single-file limit.",
                                error_code="SINGLE_FILE_SIZE_EXCEEDED",
                            )
                        total_extracted_bytes += len(chunk)
                        if total_extracted_bytes > self.config.max_upload_bytes:
                            raise SecurityPolicyError(
                                (
                                    f"Decompressed repository size exceeds limit "
                                    f"({self.config.max_upload_bytes} bytes)."
                                ),
                                error_code="EXTRACTED_SIZE_EXCEEDED",
                            )
                        if len(sample_head) < 8192:
                            sample_head.extend(chunk[: 8192 - len(sample_head)])
                        file_hash.update(chunk)
                        dst.write(chunk)

                is_binary = is_binary_content(rel_path, bytes(sample_head))
                language = "binary" if is_binary else detect_language(rel_path)

                line_count = 0
                if not is_binary and not is_secret_path(rel_path):
                    text = target_path.read_text(encoding="utf-8", errors="replace")
                    line_count = len(text.splitlines())

                if not is_binary and language != "unknown":
                    language_bytes[language] = language_bytes.get(language, 0) + actual_size

                repo_files.append(
                    RepositoryFile(
                        path=rel_path,
                        language=language,
                        size_bytes=actual_size,
                        sha256=file_hash.hexdigest(),
                        line_count=line_count,
                        is_test_file=is_test_path(rel_path),
                        is_binary=is_binary,
                    )
                )

        if not repo_files:
            raise ValidationFailedError(
                "Uploaded ZIP archive contains no extractable files (empty repository).",
                error_code="EMPTY_REPOSITORY",
            )

        return repo_files, total_extracted_bytes, language_bytes

    @staticmethod
    def normalize_git_url(url: str) -> str:
        """Normalize an HTTPS Git repository URL for allowlist comparison."""
        cleaned = url.strip().rstrip("/")
        if cleaned.endswith(".git"):
            cleaned = cleaned[:-4]
        return cleaned

    def is_approved_hackathon_repo(self, git_url: str) -> bool:
        """Return True if git_url matches the configured approved hackathon allowlist."""
        normalized = self.normalize_git_url(git_url).lower()
        approved = {
            self.normalize_git_url(item).lower() for item in self.config.approved_hackathon_repos
        }
        return normalized in approved

    async def _run_git(self, args: list[str], *, cwd: Path | None = None) -> tuple[int, str, str]:
        """Run git CLI safely without invoking a shell."""
        git_bin = shutil.which(self.config.git_cli_bin)
        if not git_bin:
            raise GitIngestionError(
                f"Git CLI executable {self.config.git_cli_bin!r} is not installed on the host.",
                error_code="GIT_CLI_UNAVAILABLE",
                status_code=503,
            )
        env = dict(os.environ)
        env["GIT_TERMINAL_PROMPT"] = "0"
        proc = await asyncio.create_subprocess_exec(
            git_bin,
            *args,
            cwd=str(cwd) if cwd is not None else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(),
                timeout=float(self.config.git_clone_timeout_seconds),
            )
        except asyncio.TimeoutError as exc:
            proc.kill()
            await proc.communicate()
            raise GitIngestionError(
                f"Git command timed out after {self.config.git_clone_timeout_seconds}s.",
                error_code="GIT_TIMEOUT",
                status_code=504,
            ) from exc
        return (
            proc.returncode or 0,
            stdout_b.decode("utf-8", errors="replace").strip(),
            stderr_b.decode("utf-8", errors="replace").strip(),
        )

    async def ingest_git_repo(
        self,
        *,
        name: str,
        git_url: str,
        git_ref: str = "main",
        commit_sha: str | None = None,
        hackathon_mode: bool = False,
        verify_baseline_tests: bool = False,
    ) -> RepositoryUploadResponse:
        """Clone an approved upstream HTTPS repository into isolated storage and verify its commit."""
        normalized_url = self.normalize_git_url(git_url)
        approved = self.is_approved_hackathon_repo(normalized_url)
        if not approved:
            raise GitIngestionError(
                (
                    f"Repository URL {normalized_url!r} is not in the approved Hackathon allowlist: "
                    f"{list(self.config.approved_hackathon_repos)}"
                ),
                error_code="UNAPPROVED_HACKATHON_REPOSITORY",
                status_code=400,
                details={"approved_repositories": list(self.config.approved_hackathon_repos)},
            )

        clean_ref = git_ref.strip()
        if not clean_ref or clean_ref.startswith("-") or not _SAFE_GIT_REF_RE.match(clean_ref):
            raise ValidationFailedError(
                f"Invalid git_ref {git_ref!r}.",
                error_code="INVALID_GIT_REF",
            )

        pinned_sha: str | None = None
        if commit_sha is not None and commit_sha.strip():
            candidate = commit_sha.strip().lower()
            if not _FULL_SHA40_RE.match(candidate):
                raise ValidationFailedError(
                    "commit_sha must be a full 40-character hexadecimal Git commit hash.",
                    error_code="INVALID_COMMIT_SHA",
                )
            pinned_sha = candidate
        elif (
            hackathon_mode
            and self.normalize_git_url(normalized_url).lower()
            == self.normalize_git_url(self.config.default_click_repo_url).lower()
            and clean_ref in {"main", "HEAD"}
        ):
            pinned_sha = self.config.default_click_base_commit.lower()

        target_checkout = pinned_sha or clean_ref

        with tempfile.TemporaryDirectory(prefix="repotask_git_") as tmp_root:
            clone_dir = Path(tmp_root) / "repo"
            rc, out, err = await self._run_git(
                ["clone", "--no-checkout", git_url, str(clone_dir)]
            )
            if rc != 0:
                raise GitIngestionError(
                    f"Failed to clone Git repository {git_url!r}: {err or out}",
                    error_code="GIT_CLONE_FAILED",
                    status_code=502,
                    details={"git_url": git_url, "stderr": err[:500]},
                )

            rc, out, err = await self._run_git(
                ["-c", "core.symlinks=false", "checkout", "--detach", target_checkout],
                cwd=clone_dir,
            )
            if rc != 0:
                raise GitIngestionError(
                    f"Failed to checkout ref/commit {target_checkout!r}: {err or out}",
                    error_code="GIT_CHECKOUT_FAILED",
                    status_code=422,
                    details={"target_ref": target_checkout, "stderr": err[:500]},
                )

            rc, head_out, head_err = await self._run_git(["rev-parse", "HEAD"], cwd=clone_dir)
            resolved_sha = head_out.strip().lower()
            if rc != 0 or not _FULL_SHA40_RE.match(resolved_sha):
                raise GitIngestionError(
                    f"Unable to resolve verified 40-character HEAD commit SHA: {head_err or head_out}",
                    error_code="GIT_HEAD_UNRESOLVED",
                    status_code=500,
                )

            if pinned_sha is not None and resolved_sha != pinned_sha:
                raise GitIngestionError(
                    f"Checked-out commit {resolved_sha} does not match requested commit {pinned_sha}.",
                    error_code="COMMIT_SHA_MISMATCH",
                    status_code=422,
                )

            repo_id = uuid4()
            workspace_root = self.storage.initialize_workspace(repo_id).resolve()
            try:
                repo_files, total_bytes, lang_bytes, discovered_tests = self._copy_cloned_tree(
                    source_root=clone_dir.resolve(),
                    workspace_root=workspace_root,
                )
            except Exception:
                self.storage.cleanup_repository(repo_id)
                raise

        primary_language = (
            max(lang_bytes.items(), key=lambda item: item[1])[0] if lang_bytes else None
        )
        baseline_verified = False
        baseline_status = "static_indexed"
        baseline_count = len(discovered_tests)

        if verify_baseline_tests:
            executor = DockerContainerExecutor(self.config.sandbox_policy)
            try:
                cmd = ("python", "-m", "pytest", "-q") if primary_language == "python" else ("npm", "test")
                baseline_run = await executor.execute(
                    SandboxCommandSpec(
                        workspace_path=str(self.storage.workspace_dir(repo_id)),
                        command=cmd,
                        timeout_seconds=min(self.config.sandbox_policy.timeout_seconds, 180),
                    )
                )
                baseline_verified = baseline_run.exit_code == 0
                baseline_status = "passed" if baseline_verified else "failed"
            except SandboxUnavailableError:
                baseline_verified = False
                baseline_status = "docker_unavailable_static_indexed"

        repository = Repository(
            id=repo_id,
            name=name,
            source_type=RepositorySourceType.GIT_HTTPS,
            source_reference=normalized_url,
            default_branch=clean_ref,
            commit_sha=resolved_sha,
            total_files=len(repo_files),
            total_bytes=total_bytes,
            primary_language=primary_language,
            baseline_verified=baseline_verified,
            baseline_test_status=baseline_status,
            baseline_test_count=baseline_count,
            baseline_tests=discovered_tests[:1000],
            hackathon_approved=approved,
            files=repo_files,
        )
        self.storage.save_repository(repository)
        logger.info(
            "Cloned repository repo_id=%s url=%s commit=%s files=%d baseline_tests=%d status=%s",
            repository.id,
            normalized_url,
            resolved_sha,
            repository.total_files,
            baseline_count,
            baseline_status,
        )
        return RepositoryUploadResponse(repository=repository)

    def _copy_cloned_tree(
        self,
        *,
        source_root: Path,
        workspace_root: Path,
    ) -> tuple[list[RepositoryFile], int, dict[str, int], list[str]]:
        """Copy checked-out repository files into workspace_root without .git or symlinks."""
        repo_files: list[RepositoryFile] = []
        total_bytes = 0
        language_bytes: dict[str, int] = {}
        discovered_tests: list[str] = []

        for current_root, dir_names, file_names in os.walk(source_root, followlinks=False):
            dir_names[:] = sorted(d for d in dir_names if d != ".git")
            current_path = Path(current_root)
            for fname in sorted(file_names):
                src_file = current_path / fname
                if src_file.is_symlink():
                    raise SecurityPolicyError(
                        f"Symbolic link inside cloned repository is forbidden: {src_file.name!r}",
                        error_code="SYMLINK_ENTRY_FORBIDDEN",
                    )
                rel_posix = src_file.relative_to(source_root).as_posix()
                rel_path = sanitize_relative_path(rel_posix)

                if len(repo_files) + 1 > self.config.max_files_per_repo:
                    raise SecurityPolicyError(
                        f"Cloned repository exceeds maximum file limit ({self.config.max_files_per_repo}).",
                        error_code="FILE_COUNT_EXCEEDED",
                    )

                file_size = src_file.stat().st_size
                if file_size > self.config.max_single_file_bytes:
                    raise SecurityPolicyError(
                        f"Cloned file {rel_path!r} ({file_size} bytes) exceeds single-file limit.",
                        error_code="SINGLE_FILE_SIZE_EXCEEDED",
                    )

                total_bytes += file_size
                if total_bytes > self.config.max_upload_bytes:
                    raise SecurityPolicyError(
                        f"Cloned repository exceeds max size limit ({self.config.max_upload_bytes} bytes).",
                        error_code="EXTRACTED_SIZE_EXCEEDED",
                    )

                dst_file = (workspace_root / rel_path).resolve()
                if not dst_file.is_relative_to(workspace_root):
                    raise SecurityPolicyError(
                        f"Cloned file path escapes workspace root: {rel_path!r}",
                        error_code="PATH_TRAVERSAL_REJECTED",
                    )
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                raw = src_file.read_bytes()
                dst_file.write_bytes(raw)

                digest = hashlib.sha256(raw).hexdigest()
                binary = is_binary_content(rel_path, raw[:8192])
                language = "binary" if binary else detect_language(rel_path)
                line_count = 0
                is_test = is_test_path(rel_path)

                if not binary and not is_secret_path(rel_path):
                    text = raw.decode("utf-8", errors="replace")
                    line_count = len(text.splitlines())
                    if is_test and rel_path.endswith(".py"):
                        discovered_tests.extend(self._extract_pytest_node_ids(rel_path, text))

                if not binary and language != "unknown":
                    language_bytes[language] = language_bytes.get(language, 0) + file_size

                repo_files.append(
                    RepositoryFile(
                        path=rel_path,
                        language=language,
                        size_bytes=file_size,
                        sha256=digest,
                        line_count=line_count,
                        is_test_file=is_test,
                        is_binary=binary,
                    )
                )

        if not repo_files:
            raise ValidationFailedError(
                "Cloned repository contains no extractable files.",
                error_code="EMPTY_REPOSITORY",
            )

        return repo_files, total_bytes, language_bytes, discovered_tests

    @staticmethod
    def _extract_pytest_node_ids(rel_path: str, source: str) -> list[str]:
        """Statically collect pytest node IDs (file::test_fn or file::Class::test_fn) via AST."""
        nodes: list[str] = []
        try:
            tree = ast.parse(source, filename=rel_path)
        except (SyntaxError, ValueError, RecursionError):
            return nodes
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                nodes.append(f"{rel_path}::{node.name}")
            elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test_"):
                        nodes.append(f"{rel_path}::{node.name}::{item.name}")
        return nodes
