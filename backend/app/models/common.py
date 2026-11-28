"""Common enums, checksum validators, and standard API response envelopes."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


SHA256_HEX_RE = re.compile(r"^[a-fA-F0-9]{64}$")


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class ForgeBaseModel(BaseModel):
    """Base Pydantic model enforcing strict extra-field rejection."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        populate_by_name=True,
    )


class PhaseStatus(str, Enum):
    """Implementation maturity of a platform service or endpoint."""

    IMPLEMENTED = "implemented"
    PHASE1_FOUNDATION = "phase1_foundation"
    PLANNED_PHASE2 = "planned_phase2"
    PLANNED_PHASE3 = "planned_phase3"
    PLANNED_PHASE4 = "planned_phase4"


class TaskDifficulty(str, Enum):
    """Difficulty classification for generated coding tasks."""

    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"
    EXPERT = "expert"


class TaskCategory(str, Enum):
    """Engineering category of a generated coding task."""

    FEATURE = "feature"
    BUGFIX = "bugfix"
    REFACTOR = "refactor"
    PERFORMANCE = "performance"
    SECURITY = "security"


class TestFramework(str, Enum):
    """Supported test runners inside the isolated execution container."""

    PYTEST = "pytest"
    UNITTEST = "unittest"
    VITEST = "vitest"
    JEST = "jest"
    GO_TEST = "go_test"
    CARGO_TEST = "cargo_test"


class ExecutionStatus(str, Enum):
    """Outcome of a container-isolated test or validation run."""

    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    ERRORED = "errored"


class ErrorDetail(ForgeBaseModel):
    """Structured error body returned on any 4xx/5xx API failure."""

    code: str = Field(..., min_length=2, max_length=64)
    message: str = Field(..., min_length=1, max_length=2000)
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(ForgeBaseModel):
    """Standard API error envelope."""

    error: ErrorDetail
    request_id: str | None = None
    timestamp: datetime = Field(default_factory=utc_now)


class ServiceCapability(ForgeBaseModel):
    """Describes the Phase 1 architectural readiness of each pipeline module."""

    module_id: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=120)
    stage_order: int = Field(..., ge=1, le=10)
    status: PhaseStatus
    endpoint: str | None = None
    description: str = Field(..., min_length=1, max_length=500)


class HealthResponse(ForgeBaseModel):
    """Platform health and redacted configuration status."""

    status: str = Field(..., pattern=r"^(ok|degraded)$")
    phase: str
    version: str
    sandbox_enforced: bool
    docker_available: bool = False
    git_available: bool = False
    harbor_available: bool = False
    harbor_version: str | None = None
    python_version: str | None = None
    harbor_python_compatible: bool = False
    configuration: dict[str, Any]
    timestamp: datetime = Field(default_factory=utc_now)
