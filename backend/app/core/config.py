"""Typed application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv

from app.core.security import ContainerSandboxPolicy, mask_secret

load_dotenv()


def _parse_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"Environment variable {name} must be >= {minimum}, got {value}")
    return value


def _parse_float(name: str, default: float, minimum: float = 0.1) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be a number, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"Environment variable {name} must be >= {minimum}, got {value}")
    return value


def _parse_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Environment variable {name} must be a boolean, got {raw!r}")


def _parse_csv(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    items = tuple(part.strip() for part in raw.split(",") if part.strip())
    return items or default


@dataclass(frozen=True)
class AppConfig:
    """Immutable runtime configuration for RepoTask Forge AI.

    Secrets such as ``llm_api_key`` are stored with ``repr=False`` and must never
    be serialized into API responses or diagnostic logs.
    """

    app_name: str = "RepoTask Forge AI"
    app_env: str = "development"
    app_version: str = "0.1.0-phase1"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")

    # Input and upload guardrails
    storage_root: str = ".repotask_storage"
    max_upload_bytes: int = 52_428_800  # 50 MiB
    max_files_per_repo: int = 5_000
    max_single_file_bytes: int = 2_097_152  # 2 MiB
    max_prompt_chars: int = 32_000

    # AI provider settings (never exposed unmasked)
    llm_provider: str = "unconfigured"
    llm_model: str = ""
    llm_api_key: str = field(default="", repr=False)
    llm_base_url: str = ""
    llm_timeout_seconds: float = 45.0
    llm_max_retries: int = 2
    llm_max_context_chars: int = 24_000

    # Container sandbox settings
    sandbox_policy: ContainerSandboxPolicy = field(default_factory=ContainerSandboxPolicy)

    # Innodata Hackathon / Harbor v0.25.x / Git baseline settings
    git_cli_bin: str = "git"
    git_clone_timeout_seconds: int = 120
    harbor_cli_bin: str = "harbor"
    harbor_timeout_seconds: int = 600
    approved_hackathon_repos: tuple[str, ...] = (
        "https://github.com/pallets/click",
        "https://github.com/colinhacks/zod",
        "https://github.com/open-source-parsers/jsoncpp",
    )
    default_click_repo_url: str = "https://github.com/pallets/click"
    default_click_base_commit: str = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"

    def safe_summary(self) -> dict[str, object]:
        """Return a redacted configuration summary safe for health/diagnostics."""
        return {
            "app_name": self.app_name,
            "app_env": self.app_env,
            "app_version": self.app_version,
            "max_upload_bytes": self.max_upload_bytes,
            "max_files_per_repo": self.max_files_per_repo,
            "max_single_file_bytes": self.max_single_file_bytes,
            "llm_provider": self.llm_provider,
            "llm_model_configured": bool(self.llm_model),
            "llm_api_key": mask_secret(self.llm_api_key),
            "llm_timeout_seconds": self.llm_timeout_seconds,
            "llm_max_context_chars": self.llm_max_context_chars,
            "sandbox_network_disabled": self.sandbox_policy.network_disabled,
            "sandbox_timeout_seconds": self.sandbox_policy.timeout_seconds,
            "sandbox_allow_host_execution": self.sandbox_policy.allow_host_execution,
            "approved_hackathon_repos": list(self.approved_hackathon_repos),
            "default_click_repo_url": self.default_click_repo_url,
            "default_click_base_commit": self.default_click_base_commit,
            "harbor_cli_bin": self.harbor_cli_bin,
        }


@lru_cache(maxsize=1)
def get_settings() -> AppConfig:
    """Load and cache application settings from environment variables."""
    timeout_s = _parse_int("SANDBOX_TIMEOUT_SECONDS", 120, minimum=5)
    pids_limit = _parse_int("SANDBOX_PIDS_LIMIT", 128, minimum=16)
    network_disabled = _parse_bool("SANDBOX_NETWORK_DISABLED", True)

    sandbox_policy = ContainerSandboxPolicy(
        runtime=os.getenv("SANDBOX_RUNTIME", "docker"),
        image=os.getenv("SANDBOX_IMAGE", "repotask-sandbox:base"),
        timeout_seconds=timeout_s,
        memory_limit=os.getenv("SANDBOX_MEMORY_LIMIT", "1024m"),
        cpu_limit=float(os.getenv("SANDBOX_CPU_LIMIT", "1.0")),
        pids_limit=pids_limit,
        network_disabled=network_disabled,
        read_only_rootfs=True,
        run_as_non_root=True,
        allow_host_execution=False,
    )

    return AppConfig(
        app_name=os.getenv("APP_NAME", "RepoTask Forge AI"),
        app_env=os.getenv("APP_ENV", "development"),
        app_version=os.getenv("APP_VERSION", "0.1.0-phase1"),
        api_host=os.getenv("API_HOST", "127.0.0.1"),
        api_port=_parse_int("API_PORT", 8000, minimum=1),
        cors_origins=_parse_csv(
            "CORS_ORIGINS",
            ("http://localhost:5173", "http://127.0.0.1:5173"),
        ),
        storage_root=os.getenv("STORAGE_ROOT", ".repotask_storage"),
        max_upload_bytes=_parse_int("MAX_UPLOAD_BYTES", 52_428_800, minimum=1024),
        max_files_per_repo=_parse_int("MAX_FILES_PER_REPO", 5_000, minimum=1),
        max_single_file_bytes=_parse_int("MAX_SINGLE_FILE_BYTES", 2_097_152, minimum=1024),
        llm_provider=os.getenv("LLM_PROVIDER", "unconfigured"),
        llm_model=os.getenv("LLM_MODEL", ""),
        llm_api_key=os.getenv("LLM_API_KEY", ""),
        llm_base_url=os.getenv("LLM_BASE_URL", "").strip(),
        llm_timeout_seconds=_parse_float("LLM_TIMEOUT_SECONDS", 45.0, minimum=1.0),
        llm_max_retries=_parse_int("LLM_MAX_RETRIES", 2, minimum=0),
        llm_max_context_chars=_parse_int("LLM_MAX_CONTEXT_CHARS", 24_000, minimum=1000),
        sandbox_policy=sandbox_policy,
        git_cli_bin=os.getenv("GIT_CLI_BIN", "git").strip() or "git",
        git_clone_timeout_seconds=_parse_int("GIT_CLONE_TIMEOUT_SECONDS", 120, minimum=10),
        harbor_cli_bin=os.getenv("HARBOR_CLI_BIN", "harbor").strip() or "harbor",
        harbor_timeout_seconds=_parse_int("HARBOR_TIMEOUT_SECONDS", 600, minimum=30),
        approved_hackathon_repos=_parse_csv(
            "APPROVED_HACKATHON_REPOS",
            (
                "https://github.com/pallets/click",
                "https://github.com/colinhacks/zod",
                "https://github.com/open-source-parsers/jsoncpp",
            ),
        ),
        default_click_repo_url=os.getenv(
            "DEFAULT_CLICK_REPO_URL", "https://github.com/pallets/click"
        ).strip()
        or "https://github.com/pallets/click",
        default_click_base_commit=os.getenv(
            "DEFAULT_CLICK_BASE_COMMIT", "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
        ).strip()
        or "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
    )
