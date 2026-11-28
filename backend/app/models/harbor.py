"""Harbor v0.25.x task package and agent validation Pydantic schemas."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import Field, field_validator

from app.core.security import sanitize_relative_path
from app.models.common import ForgeBaseModel, utc_now


class HarborAgentMode(str, Enum):
    """Supported Harbor v0.25.x validation agent modes."""

    NOP = "nop"
    ORACLE = "oracle"


class HarborValidationStatus(str, Enum):
    """Outcome of executing Harbor CLI validation."""

    PASSED = "passed"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"
    ERRORED = "errored"


class HarborPackageRequest(ForgeBaseModel):
    """Request to assemble a Harbor v0.25.x task package for one CodingTask."""

    repository_id: UUID
    task_id: UUID
    solution_id: UUID
    test_suite_id: UUID
    license_name: str = Field(default="BSD-3-Clause", min_length=1, max_length=64)


class HarborBatchPackageRequest(ForgeBaseModel):
    """Request to assemble Harbor v0.25.x task packages for all 5 Hackathon tasks."""

    repository_id: UUID
    task_ids: list[UUID] = Field(default_factory=list, max_length=20)
    license_name: str = Field(default="BSD-3-Clause", min_length=1, max_length=64)


class HarborPackageValidationResult(ForgeBaseModel):
    """Structural and secrecy validation result for a Harbor task package."""

    is_valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    checked_files: list[str] = Field(default_factory=list)
    toml_parsed: bool = False
    schema_version: str | None = None
    base_commit: str | None = None
    patch_checked: bool = False
    patch_applicable: bool | None = None


class HarborTaskPackage(ForgeBaseModel):
    """Complete Harbor v0.25.x task directory manifest stored on disk."""

    id: UUID = Field(default_factory=uuid4)
    repository_id: UUID
    task_id: UUID
    solution_id: UUID
    test_suite_id: UUID
    task_slug: str = Field(..., min_length=2, max_length=120, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    package_dir: str = Field(..., min_length=1, max_length=512)
    repo_slug: str = Field(..., min_length=1, max_length=120)
    base_commit: str = Field(..., min_length=40, max_length=64)
    fail_to_pass: list[str] = Field(default_factory=list)
    pass_to_pass: list[str] = Field(default_factory=list)
    files: dict[str, str] = Field(default_factory=dict)
    validation: HarborPackageValidationResult
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("files")
    @classmethod
    def validate_package_paths(cls, value: dict[str, str]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for raw_path, content in value.items():
            cleaned[sanitize_relative_path(raw_path)] = content
        return cleaned


class HarborEnvironmentStatus(ForgeBaseModel):
    """Live host readiness status for Harbor v0.25.x execution."""

    git_available: bool = False
    git_version: str | None = None
    docker_available: bool = False
    docker_version: str | None = None
    harbor_available: bool = False
    harbor_version: str | None = None
    harbor_version_compatible: bool = False
    python_version: str
    harbor_python_compatible: bool = False
    can_run_harbor: bool = False
    blocking_reasons: list[str] = Field(default_factory=list)


class HarborAgentRunRequest(ForgeBaseModel):
    """Request to run `harbor run` for `nop` and/or `oracle` agents."""

    package_id: UUID
    modes: list[HarborAgentMode] = Field(
        default_factory=lambda: [HarborAgentMode.NOP, HarborAgentMode.ORACLE],
        min_length=1,
        max_length=2,
    )
    timeout_seconds: int = Field(default=600, ge=30, le=1800)


class HarborAgentModeResult(ForgeBaseModel):
    """Observed result from running a single Harbor agent (`nop` or `oracle`)."""

    mode: HarborAgentMode
    command: list[str] = Field(default_factory=list)
    status: HarborValidationStatus
    expected_reward: float
    observed_reward: float | None = None
    reward_matched: bool = False
    exit_code: int | None = None
    stdout: str = Field(default="", max_length=50_000)
    stderr: str = Field(default="", max_length=50_000)
    output_dir: str | None = None
    error_reason: str | None = None
    duration_seconds: float = Field(default=0.0, ge=0.0)


class HarborValidationReport(ForgeBaseModel):
    """Combined Harbor `nop` + `oracle` validation report for a task package."""

    id: UUID = Field(default_factory=uuid4)
    package_id: UUID
    task_id: UUID
    repository_id: UUID
    environment: HarborEnvironmentStatus
    results: list[HarborAgentModeResult] = Field(default_factory=list)
    overall_status: HarborValidationStatus
    summary: str = Field(..., min_length=1, max_length=2000)
    executed_at: datetime = Field(default_factory=utc_now)


class HackathonReportResponse(ForgeBaseModel):
    """Downloadable Hackathon verification report across 5 tasks, Harbor packages, and validation."""

    repository_id: UUID
    repository_name: str
    repo_url: str
    base_commit: str | None = None
    baseline_verified: bool = False
    baseline_test_count: int = 0
    task_count: int = 0
    feature_only_compliant: bool = False
    distinct_task_count: int = 0
    package_count: int = 0
    valid_package_count: int = 0
    harbor_environment: HarborEnvironmentStatus
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    packages: list[dict[str, Any]] = Field(default_factory=list)
    harbor_validations: list[HarborValidationReport] = Field(default_factory=list)
    markdown_report: str
    generated_at: datetime = Field(default_factory=utc_now)
