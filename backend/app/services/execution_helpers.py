"""Isolated workspace staging, unified diff applier, and container test output parser."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.core.errors import SecurityPolicyError, ValidationFailedError
from app.core.security import sanitize_relative_path
from app.models.common import ExecutionStatus
from app.models.solution import FilePatch, PatchOperation
from app.models.testing import TestCaseResult, TestExecutionMetrics
from app.services.container_sandbox import ContainerExecutionResult
from app.services.file_classifier import is_secret_path

_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_PYTEST_LINE_RE = re.compile(
    r"^(?P<name>\S+::\S+)\s+(?P<status>PASSED|FAILED|SKIPPED|ERROR|XFAIL|XPASS)(?:\s+\[.*\])?$"
)
_PYTEST_SUMMARY_LINE_RE = re.compile(
    r"^(?P<status>FAILED|ERROR)\s+(?P<name>\S+::\S+)(?:\s+-\s+(?P<msg>.*))?$"
)


def apply_unified_diff(original_text: str, unified_diff: str, *, file_path: str) -> str:
    """Apply a unified diff deterministically to in-memory text without shell tools."""
    diff_lines = unified_diff.splitlines()
    hunk_indices = [idx for idx, line in enumerate(diff_lines) if _HUNK_HEADER_RE.match(line)]
    if not hunk_indices:
        raise ValidationFailedError(
            f"Patch for {file_path!r} contains no valid unified diff hunk headers ('@@ ... @@').",
            error_code="PATCH_APPLY_FAILED",
        )

    orig_lines = original_text.splitlines()
    had_trailing_nl = original_text.endswith("\n")
    result_lines: list[str] = []
    orig_cursor = 0  # 0-based index into orig_lines

    idx = hunk_indices[0]
    while idx < len(diff_lines):
        line = diff_lines[idx]
        match = _HUNK_HEADER_RE.match(line)
        if not match:
            idx += 1
            continue

        old_start = int(match.group(1))
        target_index = max(0, old_start - 1)
        if target_index < orig_cursor or target_index > len(orig_lines):
            raise ValidationFailedError(
                f"Patch hunk out of range for {file_path!r} at line {old_start}.",
                error_code="PATCH_APPLY_FAILED",
            )

        result_lines.extend(orig_lines[orig_cursor:target_index])
        orig_cursor = target_index
        idx += 1

        while idx < len(diff_lines) and not _HUNK_HEADER_RE.match(diff_lines[idx]):
            hline = diff_lines[idx]
            if hline.startswith("\\ No newline at end of file"):
                idx += 1
                continue
            if hline.startswith(" "):
                expected = hline[1:]
                if orig_cursor >= len(orig_lines) or orig_lines[orig_cursor] != expected:
                    raise ValidationFailedError(
                        f"Patch context mismatch in {file_path!r} near line {orig_cursor + 1}.",
                        error_code="PATCH_APPLY_FAILED",
                    )
                result_lines.append(orig_lines[orig_cursor])
                orig_cursor += 1
            elif hline.startswith("-"):
                expected = hline[1:]
                if orig_cursor >= len(orig_lines) or orig_lines[orig_cursor] != expected:
                    raise ValidationFailedError(
                        f"Patch deletion mismatch in {file_path!r} near line {orig_cursor + 1}.",
                        error_code="PATCH_APPLY_FAILED",
                    )
                orig_cursor += 1
            elif hline.startswith("+"):
                result_lines.append(hline[1:])
            elif hline == "":
                # Blank line in diff without leading space
                if orig_cursor < len(orig_lines) and orig_lines[orig_cursor] == "":
                    result_lines.append("")
                    orig_cursor += 1
                else:
                    raise ValidationFailedError(
                        f"Malformed diff line in {file_path!r}.",
                        error_code="PATCH_APPLY_FAILED",
                    )
            else:
                raise ValidationFailedError(
                    f"Unexpected diff prefix in {file_path!r}: {hline[:20]!r}",
                    error_code="PATCH_APPLY_FAILED",
                )
            idx += 1

    result_lines.extend(orig_lines[orig_cursor:])
    output = "\n".join(result_lines)
    if had_trailing_nl or unified_diff.endswith("\n"):
        if output and not output.endswith("\n"):
            output += "\n"
    return output


def render_created_file_from_diff(unified_diff: str) -> str:
    """Extract created file text from a unified diff (falling back to raw text if no hunks)."""
    lines = unified_diff.splitlines()
    has_hunks = any(_HUNK_HEADER_RE.match(line) for line in lines)
    if not has_hunks:
        return unified_diff
    created: list[str] = []
    in_hunk = False
    for line in lines:
        if _HUNK_HEADER_RE.match(line):
            in_hunk = True
            continue
        if not in_hunk:
            continue
        if line.startswith("+"):
            created.append(line[1:])
        elif line.startswith(" "):
            created.append(line[1:])
    text = "\n".join(created)
    return text + "\n" if text and not text.endswith("\n") else text


class IsolatedWorkspaceManager:
    """Stages temporary read/write copies of a repository without altering the original workspace."""

    @contextmanager
    def stage_execution_copy(
        self,
        *,
        source_workspace: Path,
        patches: list[FilePatch] | None = None,
        extra_files: dict[str, str] | None = None,
    ) -> Iterator[Path]:
        """Create an isolated temporary directory, apply patches/test files, and clean up afterwards."""
        resolved_src = source_workspace.resolve()
        if not resolved_src.is_dir():
            raise ValidationFailedError(
                "Source repository workspace directory does not exist.",
                error_code="WORKSPACE_NOT_FOUND",
            )

        temp_root = Path(tempfile.mkdtemp(prefix="repotask_exec_")).resolve()
        try:
            self._copy_safe_tree(resolved_src, temp_root)
            if patches:
                self._apply_patches(temp_root, patches)
            if extra_files:
                self._write_extra_files(temp_root, extra_files)
            yield temp_root
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)

    def _copy_safe_tree(self, src_root: Path, dst_root: Path) -> None:
        for root_str, dirnames, filenames in os.walk(src_root):
            dirnames.sort()
            filenames.sort()
            cur_dir = Path(root_str).resolve()
            if not cur_dir.is_relative_to(src_root):
                continue
            for fname in filenames:
                src_file = (cur_dir / fname).resolve()
                if src_file.is_symlink() or not src_file.is_relative_to(src_root):
                    continue
                rel = sanitize_relative_path(src_file.relative_to(src_root).as_posix())
                if is_secret_path(rel):
                    continue
                dst_file = (dst_root / rel).resolve()
                if not dst_file.is_relative_to(dst_root):
                    raise SecurityPolicyError(f"Staged path escapes temp workspace: {rel!r}")
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dst_file)

    def _apply_patches(self, workspace_root: Path, patches: list[FilePatch]) -> None:
        for patch in patches:
            rel_path = sanitize_relative_path(patch.path)
            if is_secret_path(rel_path):
                raise SecurityPolicyError(
                    f"Refusing to patch protected secret path {rel_path!r}.",
                    error_code="PROTECTED_PATH_FORBIDDEN",
                )
            target = (workspace_root / rel_path).resolve()
            if not target.is_relative_to(workspace_root):
                raise SecurityPolicyError(f"Patch path escapes temp workspace: {rel_path!r}")

            if patch.operation == PatchOperation.CREATE:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(render_created_file_from_diff(patch.unified_diff), encoding="utf-8")
            elif patch.operation == PatchOperation.DELETE:
                if target.is_file():
                    target.unlink()
            elif patch.operation == PatchOperation.MODIFY:
                if not target.is_file():
                    raise ValidationFailedError(
                        f"Cannot modify nonexistent file {rel_path!r} in execution workspace.",
                        error_code="PATCH_TARGET_MISSING",
                    )
                original = target.read_text(encoding="utf-8", errors="replace")
                patched = apply_unified_diff(original, patch.unified_diff, file_path=rel_path)
                target.write_text(patched, encoding="utf-8")

    def _write_extra_files(self, workspace_root: Path, extra_files: dict[str, str]) -> None:
        for raw_path, content in extra_files.items():
            rel_path = sanitize_relative_path(raw_path)
            if is_secret_path(rel_path):
                raise SecurityPolicyError(
                    f"Refusing to stage protected secret path {rel_path!r}.",
                    error_code="PROTECTED_PATH_FORBIDDEN",
                )
            target = (workspace_root / rel_path).resolve()
            if not target.is_relative_to(workspace_root):
                raise SecurityPolicyError(f"Staged test path escapes temp workspace: {rel_path!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")


def parse_container_test_output(exec_result: ContainerExecutionResult) -> tuple[TestExecutionMetrics, list[TestCaseResult]]:
    """Parse real pytest/container stdout into per-case TestCaseResult and TestExecutionMetrics."""
    case_map: dict[str, TestCaseResult] = {}
    failure_msgs: dict[str, str] = {}

    for line in exec_result.stdout.splitlines():
        stripped = line.strip()
        summary_match = _PYTEST_SUMMARY_LINE_RE.match(stripped)
        if summary_match:
            failure_msgs[summary_match.group("name")] = (summary_match.group("msg") or "").strip()
            continue

        line_match = _PYTEST_LINE_RE.match(stripped)
        if line_match:
            name = line_match.group("name")
            raw_status = line_match.group("status")
            if raw_status in {"PASSED", "XFAIL"}:
                status = ExecutionStatus.PASSED
            elif raw_status in {"FAILED", "XPASS"}:
                status = ExecutionStatus.FAILED
            elif raw_status == "SKIPPED":
                status = ExecutionStatus.PENDING
            else:
                status = ExecutionStatus.ERRORED

            case_map[name] = TestCaseResult(
                name=name,
                status=status,
                duration_seconds=0.0,
                failure_message=failure_msgs.get(name),
            )

    # Attach any failure summaries parsed after main test list
    for name, msg in failure_msgs.items():
        if name in case_map and msg and not case_map[name].failure_message:
            existing = case_map[name]
            case_map[name] = TestCaseResult(
                name=existing.name,
                status=existing.status,
                duration_seconds=existing.duration_seconds,
                failure_message=msg[:4000],
            )

    case_results = list(case_map.values())
    if case_results:
        passed = sum(1 for c in case_results if c.status == ExecutionStatus.PASSED)
        failed = sum(1 for c in case_results if c.status == ExecutionStatus.FAILED)
        skipped = sum(1 for c in case_results if c.status == ExecutionStatus.PENDING)
        errored = sum(1 for c in case_results if c.status == ExecutionStatus.ERRORED)
        metrics = TestExecutionMetrics(
            total_tests=len(case_results),
            passed=passed,
            failed=failed,
            skipped=skipped,
            errored=errored,
            duration_seconds=exec_result.duration_seconds,
        )
        return metrics, case_results

    # Fallback when pytest verbose lines aren't present (e.g. collection error, timeout, or unittest)
    if exec_result.status == ExecutionStatus.TIMED_OUT:
        metrics = TestExecutionMetrics(
            total_tests=1, passed=0, failed=0, skipped=0, errored=1, duration_seconds=exec_result.duration_seconds
        )
    elif exec_result.status == ExecutionStatus.PASSED:
        metrics = TestExecutionMetrics(
            total_tests=1, passed=1, failed=0, skipped=0, errored=0, duration_seconds=exec_result.duration_seconds
        )
    elif exec_result.status == ExecutionStatus.FAILED:
        metrics = TestExecutionMetrics(
            total_tests=1, passed=0, failed=1, skipped=0, errored=0, duration_seconds=exec_result.duration_seconds
        )
    else:
        metrics = TestExecutionMetrics(
            total_tests=1, passed=0, failed=0, skipped=0, errored=1, duration_seconds=exec_result.duration_seconds
        )
    return metrics, []
