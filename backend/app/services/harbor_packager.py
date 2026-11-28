"""Harbor v0.25.x standardized task packager and validator."""

from __future__ import annotations

import ast
import io
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    import tomli as tomllib

from app.core.config import AppConfig
from app.core.errors import HarborValidationError, SecurityPolicyError
from app.core.logging import get_logger
from app.core.security import sanitize_relative_path
from app.models.harbor import (
    HarborBatchPackageRequest,
    HarborPackageRequest,
    HarborPackageValidationResult,
    HarborTaskPackage,
)
from app.models.repository import Repository
from app.models.solution import PatchOperation, ReferenceSolution
from app.models.task import CodingTask
from app.models.testing import TestSuite
from app.services.storage import LocalRepositoryStorage

logger = get_logger("harbor_packager")

_FULL_SHA40_RE = re.compile(r"^[a-fA-F0-9]{40}$")
_SLUG_INVALID_RE = re.compile(r"[^a-z0-9]+")


class HarborPackagerService:
    """Assembles, validates, and exports Harbor v0.25.x task directories."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.storage = LocalRepositoryStorage(config)

    @staticmethod
    def build_task_slug(task: CodingTask) -> str:
        """Create a deterministic Harbor-compliant lowercase slug for a CodingTask."""
        base = _SLUG_INVALID_RE.sub("-", task.title.lower()).strip("-")[:48] or "task"
        short_id = str(task.id).split("-")[0]
        return f"{base}-{short_id}"

    @staticmethod
    def _derive_repo_slug(repository: Repository) -> str:
        ref = repository.source_reference.rstrip("/")
        if ref.startswith("https://github.com/"):
            return ref[len("https://github.com/") :]
        return repository.name

    @staticmethod
    def _toml_str(value: str) -> str:
        return json.dumps(value)

    def package_task(self, request: HarborPackageRequest) -> HarborTaskPackage:
        """Generate, write to isolated storage, and validate one Harbor v0.25.x task package."""
        repository = self.storage.load_repository(request.repository_id)
        task = self.storage.load_task(request.repository_id, request.task_id)
        solution = self.storage.load_solution(request.repository_id, request.solution_id)
        test_suite = self.storage.load_test_suite(request.repository_id, request.test_suite_id)

        if solution.task_id != task.id:
            raise HarborValidationError(
                f"Solution '{solution.id}' belongs to task '{solution.task_id}', not '{task.id}'.",
                error_code="HARBOR_TASK_MISMATCH",
            )
        if test_suite.task_id != task.id:
            raise HarborValidationError(
                f"TestSuite '{test_suite.id}' belongs to task '{test_suite.task_id}', not '{task.id}'.",
                error_code="HARBOR_TASK_MISMATCH",
            )

        base_commit = (task.base_commit_sha or repository.commit_sha or "").strip().lower()
        if not _FULL_SHA40_RE.match(base_commit):
            raise HarborValidationError(
                "Harbor v0.25.x packaging requires a verified 40-character git base_commit SHA. "
                "Ingest an approved repository via verified Git clone first.",
                error_code="MISSING_BASE_COMMIT",
                details={"repository_id": str(repository.id), "commit_sha": base_commit or None},
            )

        task_slug = self.build_task_slug(task)
        repo_slug = self._derive_repo_slug(repository)
        harbor_root = self.storage.harbor_root_dir(repository.id)
        package_dir = (harbor_root / task_slug).resolve()
        if not package_dir.is_relative_to(harbor_root.resolve()):
            raise SecurityPolicyError("Harbor task slug escapes package directory.")

        fail_to_pass = self._extract_fail_to_pass_nodes(test_suite)
        pass_to_pass = self._extract_pass_to_pass_nodes(repository, test_suite)

        files: dict[str, str] = {}
        files["instruction.md"] = self._render_instruction_md(task)
        files["task.toml"] = self._render_task_toml(
            task=task,
            task_slug=task_slug,
            repo_slug=repo_slug,
            base_commit=base_commit,
            license_name=request.license_name,
            primary_language=repository.primary_language or "python",
        )
        files["environment/Dockerfile"] = self._render_dockerfile(
            repository=repository,
            base_commit=base_commit,
        )
        patch_text = self._render_solution_patch(solution)
        files["solution/solution.patch"] = patch_text
        files["solution/solve.sh"] = self._render_solve_sh()
        files["tests/fail_to_pass.json"] = json.dumps(fail_to_pass, indent=2) + "\n"
        files["tests/pass_to_pass.json"] = json.dumps(pass_to_pass, indent=2) + "\n"
        files["tests/test.sh"] = self._render_test_sh(fail_to_pass=fail_to_pass, pass_to_pass=pass_to_pass)

        for raw_path, content in test_suite.test_files.items():
            clean_rel = sanitize_relative_path(raw_path)
            target_rel = clean_rel if clean_rel.startswith("tests/") else f"tests/{clean_rel}"
            files[target_rel] = content.rstrip() + "\n"

        # Validate structure, TOML, JSON manifests, zero solution/test leaks, and patch apply dry-run
        validation = self.validate_package_contents(
            files=files,
            solution=solution,
            test_suite=test_suite,
            workspace_dir=self.storage.workspace_dir(repository.id),
        )
        if not validation.is_valid:
            raise HarborValidationError(
                f"Harbor package validation failed: {'; '.join(validation.errors)}",
                error_code="HARBOR_VALIDATION_FAILED",
                details={"errors": validation.errors},
            )

        # Write all Harbor task package files cleanly to disk
        package_dir.mkdir(parents=True, exist_ok=True)
        for rel_path, content in files.items():
            clean_rel = sanitize_relative_path(rel_path)
            dst = (package_dir / clean_rel).resolve()
            if not dst.is_relative_to(package_dir):
                raise SecurityPolicyError(f"Harbor file path escapes package dir: {clean_rel!r}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(content, encoding="utf-8", newline="\n")

        package = HarborTaskPackage(
            repository_id=repository.id,
            task_id=task.id,
            solution_id=solution.id,
            test_suite_id=test_suite.id,
            task_slug=task_slug,
            package_dir=str(package_dir),
            repo_slug=repo_slug,
            base_commit=base_commit,
            fail_to_pass=fail_to_pass,
            pass_to_pass=pass_to_pass,
            files=files,
            validation=validation,
        )
        self.storage.save_harbor_package(package)
        logger.info(
            "Packaged Harbor v0.25.x task slug=%s task_id=%s f2p=%d p2p=%d",
            task_slug,
            task.id,
            len(fail_to_pass),
            len(pass_to_pass),
        )
        return package

    def package_batch(self, request: HarborBatchPackageRequest) -> list[HarborTaskPackage]:
        """Package matching tasks (latest solution & test suite per task) into Harbor packages."""
        tasks = self.storage.list_tasks(request.repository_id)
        if request.task_ids:
            wanted = set(request.task_ids)
            tasks = [t for t in tasks if t.id in wanted]

        if not tasks:
            raise HarborValidationError(
                "No tasks available to package for Harbor.",
                error_code="HARBOR_NO_TASKS",
            )

        solutions_by_task: dict[str, ReferenceSolution] = {}
        for sol in self.storage.list_solutions(request.repository_id):
            solutions_by_task.setdefault(str(sol.task_id), sol)

        suites_by_task: dict[str, TestSuite] = {}
        for suite in self.storage.list_test_suites(request.repository_id):
            suites_by_task.setdefault(str(suite.task_id), suite)

        packages: list[HarborTaskPackage] = []
        missing: list[str] = []
        for task in tasks:
            sol = solutions_by_task.get(str(task.id))
            suite = suites_by_task.get(str(task.id))
            if sol is None or suite is None:
                missing.append(f"{task.title} (solution={sol is not None}, tests={suite is not None})")
                continue
            pkg = self.package_task(
                HarborPackageRequest(
                    repository_id=request.repository_id,
                    task_id=task.id,
                    solution_id=sol.id,
                    test_suite_id=suite.id,
                    license_name=request.license_name,
                )
            )
            packages.append(pkg)

        if missing and not packages:
            raise HarborValidationError(
                "Cannot build Harbor packages: selected tasks lack a generated solution or test suite.",
                error_code="HARBOR_ARTIFACTS_INCOMPLETE",
                details={"incomplete_tasks": missing},
            )
        return packages

    def export_single_zip(self, package: HarborTaskPackage) -> bytes:
        """Export one HarborTaskPackage as an in-memory ZIP archive rooted at <task_slug>/."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel_path in sorted(package.files):
                clean_rel = sanitize_relative_path(rel_path)
                zf.writestr(f"{package.task_slug}/{clean_rel}", package.files[rel_path].encode("utf-8"))
        return buf.getvalue()

    def export_batch_zip(self, packages: list[HarborTaskPackage]) -> bytes:
        """Export multiple HarborTaskPackages into one ZIP bundle (<task_slug>/...)."""
        if not packages:
            raise HarborValidationError("No Harbor packages found to export.", error_code="HARBOR_NO_PACKAGES")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for pkg in packages:
                for rel_path in sorted(pkg.files):
                    clean_rel = sanitize_relative_path(rel_path)
                    zf.writestr(f"{pkg.task_slug}/{clean_rel}", pkg.files[rel_path].encode("utf-8"))
        return buf.getvalue()

    def validate_package_contents(
        self,
        *,
        files: dict[str, str],
        solution: ReferenceSolution | None = None,
        test_suite: TestSuite | None = None,
        workspace_dir: Path | None = None,
    ) -> HarborPackageValidationResult:
        """Validate required Harbor v0.25.x layout, TOML schema, JSON manifests, and secrecy rules."""
        required = [
            "instruction.md",
            "task.toml",
            "environment/Dockerfile",
            "solution/solve.sh",
            "solution/solution.patch",
            "tests/test.sh",
            "tests/fail_to_pass.json",
            "tests/pass_to_pass.json",
        ]
        errors: list[str] = []
        warnings: list[str] = []

        for req_path in required:
            content = files.get(req_path)
            if not content or not content.strip():
                errors.append(f"Missing or empty required Harbor file: {req_path}")

        toml_parsed = False
        schema_version: str | None = None
        base_commit: str | None = None

        raw_toml = files.get("task.toml", "")
        if raw_toml.strip():
            try:
                parsed: dict[str, Any] = tomllib.loads(raw_toml)
                toml_parsed = True
                schema_version = str(parsed.get("schema_version") or "")
                metadata = parsed.get("metadata") or {}
                base_commit = str(metadata.get("base_commit") or "")
                if not schema_version:
                    errors.append("task.toml missing top-level schema_version.")
                if not _FULL_SHA40_RE.match(base_commit):
                    errors.append("task.toml [metadata].base_commit must be a 40-char git commit SHA.")
                for section in ("metadata", "verifier", "agent", "environment"):
                    if section not in parsed or not isinstance(parsed[section], dict):
                        errors.append(f"task.toml missing required [{section}] section.")
                env_cfg = parsed.get("environment") or {}
                if env_cfg.get("allow_internet") is not False:
                    errors.append("task.toml [environment].allow_internet must be false.")
            except Exception as exc:
                errors.append(f"Invalid TOML syntax in task.toml: {exc}")

        for manifest_name, non_empty in (("tests/fail_to_pass.json", True), ("tests/pass_to_pass.json", False)):
            raw_json = files.get(manifest_name, "")
            if raw_json.strip():
                try:
                    parsed_list = json.loads(raw_json)
                    if not isinstance(parsed_list, list) or not all(isinstance(i, str) for i in parsed_list):
                        errors.append(f"{manifest_name} must be a JSON array of test ID strings.")
                    elif non_empty and not parsed_list:
                        errors.append(f"{manifest_name} must list at least one feature test.")
                except json.JSONDecodeError as exc:
                    errors.append(f"Invalid JSON in {manifest_name}: {exc}")

        # Verify instruction.md does not leak solution patches or hidden test bodies
        instruction = files.get("instruction.md", "")
        if (
            "diff --git " in instruction
            or "\n+++ b/" in instruction
            or "\n--- a/" in instruction
            or re.search(r"^@@\s+-\d+", instruction, re.MULTILINE)
        ):
            errors.append("instruction.md leaks unified diff patch hunks or headers.")
        if re.search(r"^\s*(?:async\s+)?def\s+test_", instruction, re.MULTILINE):
            errors.append("instruction.md leaks hidden pytest function definitions.")
        if solution is not None:
            if solution.summary.strip() and solution.summary.strip() in instruction:
                warnings.append("instruction.md shares identical wording with solution summary.")
        if test_suite is not None:
            for tc in test_suite.test_cases:
                if tc.name in instruction:
                    errors.append(
                        f"instruction.md leaks hidden evaluation test case name {tc.name!r}."
                    )

        dockerfile = files.get("environment/Dockerfile", "")
        if dockerfile and ("/solution" in dockerfile or "COPY tests" in dockerfile):
            errors.append("environment/Dockerfile must not bake solution or test files into container image.")

        patch_checked = False
        patch_applicable: bool | None = None
        patch_text = files.get("solution/solution.patch", "")
        if workspace_dir is not None and workspace_dir.is_dir() and patch_text.strip():
            patch_checked, patch_applicable, patch_err = self._check_patch_applies(
                workspace_dir=workspace_dir,
                patch_text=patch_text,
                solution=solution,
            )
            if patch_err:
                errors.append(patch_err)

        return HarborPackageValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            checked_files=sorted(files.keys()),
            toml_parsed=toml_parsed,
            schema_version=schema_version,
            base_commit=base_commit,
            patch_checked=patch_checked,
            patch_applicable=patch_applicable,
        )

    def _check_patch_applies(
        self,
        *,
        workspace_dir: Path,
        patch_text: str,
        solution: ReferenceSolution | None,
    ) -> tuple[bool, bool | None, str | None]:
        """Dry-run `git apply --check` on a temporary copy when baseline files exist on disk."""
        git_bin = shutil.which(self.config.git_cli_bin)
        if not git_bin:
            return False, None, None
        if solution is None:
            return False, None, None
        # Only dry-run against workspace files when non-create targets exist in workspace_dir
        non_create = [p.path for p in solution.patches if p.operation != PatchOperation.CREATE]
        if non_create and not all((workspace_dir / p).is_file() for p in non_create):
            return False, None, None

        with tempfile.TemporaryDirectory(prefix="harbor_patch_check_") as tmp_dir:
            tmp_ws = Path(tmp_dir) / "ws"
            shutil.copytree(workspace_dir, tmp_ws, dirs_exist_ok=True)
            patch_file = Path(tmp_dir) / "solution.patch"
            patch_file.write_text(patch_text, encoding="utf-8", newline="\n")
            proc = subprocess.run(
                [git_bin, "apply", "--check", "--whitespace=nowarn", str(patch_file)],
                cwd=str(tmp_ws),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if proc.returncode != 0:
                err_msg = (proc.stderr or proc.stdout or "git apply --check failed").strip()
                return True, False, f"solution.patch does not apply cleanly to baseline: {err_msg[:300]}"
            return True, True, None

    def _render_instruction_md(self, task: CodingTask) -> str:
        """Render clean engineering instructions free of solution diffs and test assertions."""
        lines = [
            f"# {task.title}",
            "",
            "## Problem Description",
            task.problem_statement.strip(),
            "",
        ]
        if task.rationale.strip():
            lines.extend(["## Context & Motivation", task.rationale.strip(), ""])

        lines.append("## Requirements")
        for req in task.requirements:
            lines.append(f"### {req.id}: {req.title}")
            lines.append(req.description.strip())
            lines.append("")
            lines.append("Acceptance criteria:")
            for criterion in req.acceptance_criteria:
                lines.append(f"- {criterion.strip()}")
            if req.target_files:
                lines.append(f"Relevant files: {', '.join(f'`{p}`' for p in req.target_files)}")
            lines.append("")

        if task.affected_paths:
            lines.append("## Relevant Repository Paths")
            for p in task.affected_paths:
                lines.append(f"- `{p}`")
            lines.append("")

        if task.constraints:
            lines.append("## Constraints")
            for c in task.constraints:
                lines.append(f"- {c.strip()}")
            lines.append("")

        return "\n".join(lines).strip() + "\n"

    def _render_task_toml(
        self,
        *,
        task: CodingTask,
        task_slug: str,
        repo_slug: str,
        base_commit: str,
        license_name: str,
        primary_language: str,
    ) -> str:
        return "\n".join(
            [
                'schema_version = "1.4"',
                "",
                "[metadata]",
                f"task_id = {self._toml_str(str(task.id))}",
                f"task_slug = {self._toml_str(task_slug)}",
                f"repo = {self._toml_str(repo_slug)}",
                f"base_commit = {self._toml_str(base_commit)}",
                f"category = {self._toml_str(task.category.value)}",
                f"difficulty = {self._toml_str(task.difficulty.value)}",
                f"license = {self._toml_str(license_name)}",
                f"language = {self._toml_str(primary_language)}",
                "",
                "[verifier]",
                "timeout_sec = 600.0",
                "",
                "[agent]",
                "timeout_sec = 600.0",
                "",
                "[environment]",
                "build_timeout_sec = 600.0",
                "cpus = 1",
                "memory_mb = 2048",
                "storage_mb = 4096",
                "allow_internet = false",
                "",
            ]
        )

    def _render_dockerfile(self, *, repository: Repository, base_commit: str) -> str:
        lang = (repository.primary_language or "python").lower()
        repo_url = (
            repository.source_reference
            if repository.source_reference.startswith("https://")
            else self.config.default_click_repo_url
        )
        if lang in {"typescript", "javascript"}:
            return "\n".join(
                [
                    "FROM node:20-slim",
                    "",
                    "RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*",
                    "",
                    "WORKDIR /app",
                    f"RUN git clone {repo_url} . && git checkout --detach {base_commit}",
                    "RUN npm ci || npm install",
                    "",
                ]
            )
        return "\n".join(
            [
                "FROM python:3.11-slim",
                "",
                "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1",
                "RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*",
                "",
                "WORKDIR /app",
                f"RUN git clone {repo_url} . && git checkout --detach {base_commit}",
                'RUN python -m pip install --no-cache-dir --upgrade pip "pytest>=8,<9" && python -m pip install --no-cache-dir -e .',
                "",
            ]
        )

    @staticmethod
    def _render_solution_patch(solution: ReferenceSolution) -> str:
        """Normalize ReferenceSolution file patches into a single git-apply-ready patch."""
        chunks: list[str] = []
        for patch in solution.patches:
            diff = patch.unified_diff.strip("\n")
            if diff.startswith("diff --git "):
                chunks.append(diff)
                continue
            a_path = "/dev/null" if patch.operation == PatchOperation.CREATE else f"a/{patch.path}"
            b_path = "/dev/null" if patch.operation == PatchOperation.DELETE else f"b/{patch.path}"
            if diff.startswith("--- "):
                chunks.append(f"diff --git a/{patch.path} b/{patch.path}\n{diff}")
            else:
                chunks.append(f"diff --git a/{patch.path} b/{patch.path}\n--- {a_path}\n+++ {b_path}\n{diff}")
        return "\n".join(chunks).strip() + "\n"

    @staticmethod
    def _render_solve_sh() -> str:
        return "\n".join(
            [
                "#!/usr/bin/env bash",
                "set -euo pipefail",
                "",
                "cd /app",
                'git apply --whitespace=nowarn "/solution/solution.patch"',
                "",
            ]
        )

    @staticmethod
    def _render_test_sh(*, fail_to_pass: list[str], pass_to_pass: list[str]) -> str:
        f2p_args = " ".join(json.dumps(t) for t in fail_to_pass)
        return "\n".join(
            [
                "#!/usr/bin/env bash",
                "set -uo pipefail",
                "",
                "cd /app",
                "mkdir -p /logs/verifier",
                'cp -r /tests/. /app/tests/ 2>/dev/null || true',
                "",
                "# 1. Run generated feature tests (fail_to_pass)",
                f"pytest -q {f2p_args}",
                "F2P_STATUS=$?",
                "",
                "# 2. Run repository baseline tests (pass_to_pass) to guard against regressions",
                'python - << "PY"',
                "import json, subprocess, sys",
                'with open("/tests/pass_to_pass.json", encoding="utf-8") as fh:',
                "    baseline = json.load(fh)",
                "if baseline:",
                '    rc = subprocess.call(["pytest", "-q", *baseline[:250]])',
                "    sys.exit(rc)",
                "sys.exit(0)",
                "PY",
                "P2P_STATUS=$?",
                "",
                'if [ "$F2P_STATUS" -eq 0 ] && [ "$P2P_STATUS" -eq 0 ]; then',
                '    echo "1.0" > /logs/verifier/reward.txt',
                "    exit 0",
                "else",
                '    echo "0.0" > /logs/verifier/reward.txt',
                "    exit 1",
                "fi",
                "",
            ]
        )

    @staticmethod
    def _extract_fail_to_pass_nodes(test_suite: TestSuite) -> list[str]:
        nodes: list[str] = []
        for raw_path, source in test_suite.test_files.items():
            clean_rel = sanitize_relative_path(raw_path)
            pkg_rel = clean_rel if clean_rel.startswith("tests/") else f"tests/{clean_rel}"
            if pkg_rel.endswith(".py"):
                try:
                    tree = ast.parse(source, filename=pkg_rel)
                    for node in tree.body:
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                            nodes.append(f"{pkg_rel}::{node.name}")
                        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                            for item in node.body:
                                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test_"):
                                    nodes.append(f"{pkg_rel}::{node.name}::{item.name}")
                except (SyntaxError, ValueError):
                    pass
        if nodes:
            return nodes
        return [
            f"{(tc.file_path if tc.file_path.startswith('tests/') else 'tests/' + tc.file_path)}::{tc.name}"
            for tc in test_suite.test_cases
        ]

    @staticmethod
    def _extract_pass_to_pass_nodes(repository: Repository, test_suite: TestSuite) -> list[str]:
        generated_paths = {
            (sanitize_relative_path(p) if sanitize_relative_path(p).startswith("tests/") else f"tests/{sanitize_relative_path(p)}")
            for p in test_suite.test_files
        }
        filtered = [
            node for node in repository.baseline_tests if node.split("::")[0] not in generated_paths
        ]
        return filtered
