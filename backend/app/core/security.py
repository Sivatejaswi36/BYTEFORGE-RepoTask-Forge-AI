"""Security guards: path traversal prevention, upload validation, secret masking, and sandbox policy."""

from __future__ import annotations

import os
import posixpath
import re
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import SecurityPolicyError

_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_SAFE_ARCHIVE_EXTENSIONS = (".zip", ".tar.gz", ".tgz", ".tar")


def sanitize_relative_path(raw_path: str) -> str:
    """Validate and normalize a repository-relative file path.

    Rejects empty paths, control/null characters, absolute POSIX or Windows paths,
    UNC prefixes, drive-qualified paths, and any ``..`` traversal segments.
    Returns a canonical POSIX-style relative path.
    """
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise SecurityPolicyError(
            "Repository file path must be a non-empty string.",
            error_code="INVALID_FILE_PATH",
        )

    if _CONTROL_CHARS_RE.search(raw_path):
        raise SecurityPolicyError(
            "Repository file path contains disallowed control or null characters.",
            error_code="INVALID_FILE_PATH",
        )

    normalized_slashes = raw_path.replace("\\", "/")

    if normalized_slashes.startswith("/") or normalized_slashes.startswith("//"):
        raise SecurityPolicyError(
            f"Absolute or UNC paths are forbidden: {raw_path!r}",
            error_code="PATH_TRAVERSAL_REJECTED",
        )

    if _DRIVE_PREFIX_RE.match(normalized_slashes):
        raise SecurityPolicyError(
            f"Drive-qualified paths are forbidden: {raw_path!r}",
            error_code="PATH_TRAVERSAL_REJECTED",
        )

    raw_segments = [seg for seg in normalized_slashes.split("/") if seg != ""]
    if not raw_segments:
        raise SecurityPolicyError(
            f"Repository file path resolves to root: {raw_path!r}",
            error_code="INVALID_FILE_PATH",
        )

    if any(seg in {"..", "."} for seg in raw_segments):
        if any(seg == ".." for seg in raw_segments):
            raise SecurityPolicyError(
                f"Parent directory traversal ('..') is forbidden: {raw_path!r}",
                error_code="PATH_TRAVERSAL_REJECTED",
            )
        raw_segments = [seg for seg in raw_segments if seg != "."]
        if not raw_segments:
            raise SecurityPolicyError(
                f"Repository file path cannot resolve to '.': {raw_path!r}",
                error_code="INVALID_FILE_PATH",
            )

    canonical = posixpath.normpath("/".join(raw_segments))
    if canonical in {".", ".."} or canonical.startswith("../") or canonical.startswith("/"):
        raise SecurityPolicyError(
            f"Path escapes repository root: {raw_path!r}",
            error_code="PATH_TRAVERSAL_REJECTED",
        )

    return canonical


def validate_archive_filename(filename: str) -> str:
    """Validate an uploaded repository archive filename and extension."""
    sanitized = sanitize_relative_path(filename)
    basename = os.path.basename(sanitized)
    lowered = basename.lower()
    if not lowered.endswith(_SAFE_ARCHIVE_EXTENSIONS):
        raise SecurityPolicyError(
            f"Unsupported archive format for {basename!r}. Allowed: {_SAFE_ARCHIVE_EXTENSIONS}",
            error_code="UNSUPPORTED_ARCHIVE_FORMAT",
        )
    return basename


def validate_upload_limits(
    *,
    total_bytes: int,
    file_count: int,
    max_upload_bytes: int,
    max_files_per_repo: int,
    max_single_file_bytes: int | None = None,
    largest_file_bytes: int = 0,
) -> None:
    """Enforce strict byte-size and file-count limits for repository ingestion."""
    if total_bytes < 0 or file_count < 0 or largest_file_bytes < 0:
        raise SecurityPolicyError(
            "Upload sizes and counts cannot be negative.",
            error_code="INVALID_UPLOAD_METRICS",
        )

    if total_bytes > max_upload_bytes:
        raise SecurityPolicyError(
            f"Repository upload size ({total_bytes} bytes) exceeds limit ({max_upload_bytes} bytes).",
            error_code="UPLOAD_SIZE_EXCEEDED",
            details={"total_bytes": total_bytes, "max_upload_bytes": max_upload_bytes},
        )

    if file_count > max_files_per_repo:
        raise SecurityPolicyError(
            f"Repository file count ({file_count}) exceeds limit ({max_files_per_repo}).",
            error_code="FILE_COUNT_EXCEEDED",
            details={"file_count": file_count, "max_files_per_repo": max_files_per_repo},
        )

    if max_single_file_bytes is not None and largest_file_bytes > max_single_file_bytes:
        raise SecurityPolicyError(
            (
                f"Single file size ({largest_file_bytes} bytes) exceeds limit "
                f"({max_single_file_bytes} bytes)."
            ),
            error_code="SINGLE_FILE_SIZE_EXCEEDED",
            details={
                "largest_file_bytes": largest_file_bytes,
                "max_single_file_bytes": max_single_file_bytes,
            },
        )


def mask_secret(value: str | None) -> str:
    """Mask API keys or tokens so secrets are never leaked in responses or logs."""
    if value is None or not value.strip():
        return "<not-configured>"
    trimmed = value.strip()
    if len(trimmed) <= 8:
        return "****"
    return f"{trimmed[:3]}***{trimmed[-3:]}"


@dataclass(frozen=True)
class ContainerSandboxPolicy:
    """Security policy governing isolated execution of untrusted repository code.

    Untrusted repository code, generated patches, and generated tests MUST run
    only inside an isolated container enforcing these invariants. Host execution
    is strictly prohibited.
    """

    runtime: str = "docker"
    image: str = "repotask-sandbox:base"
    timeout_seconds: int = 120
    memory_limit: str = "1024m"
    cpu_limit: float = 1.0
    pids_limit: int = 128
    network_disabled: bool = True
    read_only_rootfs: bool = True
    run_as_non_root: bool = True
    allow_host_execution: bool = False

    def __post_init__(self) -> None:
        if self.allow_host_execution:
            raise SecurityPolicyError(
                "Host execution of untrusted repository code is permanently forbidden.",
                error_code="HOST_EXECUTION_FORBIDDEN",
            )
        if not self.network_disabled:
            raise SecurityPolicyError(
                "Sandbox containers must disable outbound/inbound networking.",
                error_code="SANDBOX_NETWORK_FORBIDDEN",
            )
        if not self.run_as_non_root:
            raise SecurityPolicyError(
                "Sandbox containers must execute as a non-root user.",
                error_code="SANDBOX_ROOT_FORBIDDEN",
            )
        if self.timeout_seconds < 5 or self.timeout_seconds > 900:
            raise SecurityPolicyError(
                "Sandbox timeout must be between 5 and 900 seconds.",
                error_code="INVALID_SANDBOX_TIMEOUT",
            )
        if self.cpu_limit <= 0 or self.cpu_limit > 8.0:
            raise SecurityPolicyError(
                "Sandbox CPU limit must be in (0, 8.0].",
                error_code="INVALID_SANDBOX_CPU",
            )

    def to_docker_flags(self, workspace_mount: str) -> list[str]:
        """Render hardening flags for container invocation without executing anything."""
        validate_workspace_mount(workspace_mount)
        flags = [
            "--rm",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            f"--cpus={self.cpu_limit}",
            f"--memory={self.memory_limit}",
            f"--pids-limit={self.pids_limit}",
            "--user=65534:65534",
            "-v",
            f"{workspace_mount}:/workspace:rw",
            "-w",
            "/workspace",
        ]
        if self.network_disabled:
            flags.append("--network=none")
        if self.read_only_rootfs:
            flags.extend(["--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=256m"])
        return flags


_FORBIDDEN_MOUNT_SEGMENTS = frozenset({".ssh", ".aws", ".gnupg", ".kube", "system32", "windows", "etc"})


def validate_workspace_mount(workspace_mount: str) -> str:
    """Reject mounting sensitive host directories or filesystem roots into a container."""
    if not isinstance(workspace_mount, str) or not workspace_mount.strip():
        raise SecurityPolicyError("Workspace mount path cannot be empty.", error_code="INVALID_MOUNT_PATH")

    resolved = Path(workspace_mount).resolve()
    if resolved == resolved.parent:
        raise SecurityPolicyError(
            f"Mounting filesystem root into a container is forbidden: {workspace_mount!r}",
            error_code="SENSITIVE_MOUNT_FORBIDDEN",
        )

    lowered_parts = {part.lower() for part in resolved.parts}
    if lowered_parts & _FORBIDDEN_MOUNT_SEGMENTS:
        raise SecurityPolicyError(
            f"Mounting sensitive host directory into a container is forbidden: {workspace_mount!r}",
            error_code="SENSITIVE_MOUNT_FORBIDDEN",
        )

    home_dir = Path.home().resolve()
    if resolved == home_dir:
        raise SecurityPolicyError(
            "Mounting the user's home directory directly into a container is forbidden.",
            error_code="SENSITIVE_MOUNT_FORBIDDEN",
        )

    return str(resolved)
