"""Unit tests for security controls: traversal, upload limits, secret masking, and sandbox policy."""

from __future__ import annotations

import pytest

from app.core.errors import SecurityPolicyError
from app.core.security import (
    ContainerSandboxPolicy,
    mask_secret,
    sanitize_relative_path,
    validate_archive_filename,
    validate_upload_limits,
)


@pytest.mark.parametrize(
    "unsafe_path",
    [
        "",
        "   ",
        "../secret.txt",
        "src/../../etc/passwd",
        "..\\windows\\system32\\cmd.exe",
        "/etc/shadow",
        "\\Windows\\win.ini",
        "//fileserver/share/repo.zip",
        "C:\\Users\\admin\\key.pem",
        "d:/data/file.py",
        "src/app\x00.py",
        ".",
    ],
)
def test_sanitize_relative_path_rejects_traversal_and_unsafe_paths(unsafe_path: str) -> None:
    with pytest.raises(SecurityPolicyError):
        sanitize_relative_path(unsafe_path)


@pytest.mark.parametrize(
    ("raw_path", "expected"),
    [
        ("src/main.py", "src/main.py"),
        ("src\\pkg\\__init__.py", "src/pkg/__init__.py"),
        ("./tests/test_api.py", "tests/test_api.py"),
    ],
)
def test_sanitize_relative_path_normalizes_valid_paths(raw_path: str, expected: str) -> None:
    assert sanitize_relative_path(raw_path) == expected


def test_validate_archive_filename_allowlist() -> None:
    assert validate_archive_filename("my-repo.zip") == "my-repo.zip"
    assert validate_archive_filename("repo.tar.gz") == "repo.tar.gz"

    with pytest.raises(SecurityPolicyError):
        validate_archive_filename("malware.exe")
    with pytest.raises(SecurityPolicyError):
        validate_archive_filename("../escape.zip")


def test_validate_upload_limits_enforces_caps() -> None:
    validate_upload_limits(
        total_bytes=1024,
        file_count=10,
        max_upload_bytes=2048,
        max_files_per_repo=20,
        max_single_file_bytes=512,
        largest_file_bytes=512,
    )

    with pytest.raises(SecurityPolicyError, match="exceeds limit"):
        validate_upload_limits(
            total_bytes=4096,
            file_count=10,
            max_upload_bytes=2048,
            max_files_per_repo=20,
        )

    with pytest.raises(SecurityPolicyError, match="file count"):
        validate_upload_limits(
            total_bytes=1024,
            file_count=25,
            max_upload_bytes=2048,
            max_files_per_repo=20,
        )


def test_mask_secret_never_reveals_full_key() -> None:
    assert mask_secret(None) == "<not-configured>"
    assert mask_secret("   ") == "<not-configured>"
    assert mask_secret("short") == "****"
    masked = mask_secret("sk-proj-1234567890abcdef")
    assert masked == "sk-***def"
    assert "1234567890" not in masked


def test_container_sandbox_policy_blocks_host_execution_and_network() -> None:
    with pytest.raises(SecurityPolicyError, match="Host execution"):
        ContainerSandboxPolicy(allow_host_execution=True)

    with pytest.raises(SecurityPolicyError, match="network"):
        ContainerSandboxPolicy(network_disabled=False)

    with pytest.raises(SecurityPolicyError, match="non-root"):
        ContainerSandboxPolicy(run_as_non_root=False)

    policy = ContainerSandboxPolicy()
    flags = policy.to_docker_flags("/tmp/ws")
    assert "--network=none" in flags
    assert "--cap-drop=ALL" in flags
    assert "--read-only" in flags
    assert "--user=65534:65534" in flags


def test_parse_float_rejects_invalid_and_non_positive_env_values(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import _parse_float

    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "not-a-number")
    with pytest.raises(ValueError, match="must be a number"):
        _parse_float("LLM_TIMEOUT_SECONDS", 45.0, minimum=1.0)

    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "0")
    with pytest.raises(ValueError, match=">= 1.0"):
        _parse_float("LLM_TIMEOUT_SECONDS", 45.0, minimum=1.0)

    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "30.5")
    assert _parse_float("LLM_TIMEOUT_SECONDS", 45.0, minimum=1.0) == 30.5
