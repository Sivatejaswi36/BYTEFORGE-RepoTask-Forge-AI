"""Module 1: Repository Ingestion service with safe ZIP validation and isolated extraction."""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import stat
import zipfile
from pathlib import Path
from uuid import uuid4

from app.core.errors import NotImplementedServiceError, SecurityPolicyError, ValidationFailedError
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
        """Ingest a repository from JSON upload request (base64 ZIP or git_https contract)."""
        self.validate_upload_request(request)

        if request.source_type == RepositorySourceType.GIT_HTTPS:
            raise NotImplementedServiceError(
                self.module_id,
                "ingest_git_https",
                planned_phase="Phase 3+",
                details={"repository_name": request.name, "source_type": request.source_type.value},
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
