"""ReferenceSolution and patch Pydantic schemas."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from app.core.security import sanitize_relative_path
from app.models.common import ForgeBaseModel, SHA256_HEX_RE, utc_now


class PatchOperation(str, Enum):
    """Type of change applied to a repository file."""

    CREATE = "create"
    MODIFY = "modify"
    DELETE = "delete"


class FilePatch(ForgeBaseModel):
    """Per-file modification inside a ReferenceSolution."""

    path: str = Field(..., min_length=1, max_length=512)
    operation: PatchOperation
    unified_diff: str = Field(..., min_length=1, max_length=500_000)
    lines_added: int = Field(default=0, ge=0)
    lines_removed: int = Field(default=0, ge=0)

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        return sanitize_relative_path(value)


class ReferenceSolution(ForgeBaseModel):
    """Candidate reference implementation solving a CodingTask."""

    id: UUID = Field(default_factory=uuid4)
    task_id: UUID
    repository_id: UUID
    summary: str = Field(..., min_length=10, max_length=3000)
    explanation: str = Field(default="", max_length=6000)
    patches: list[FilePatch] = Field(..., min_length=1, max_length=200)
    addressed_requirement_ids: list[str] = Field(..., min_length=1, max_length=30)
    patch_sha256: str = Field(..., min_length=64, max_length=64)
    model_identifier: str = Field(..., min_length=1, max_length=128)
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("patch_sha256")
    @classmethod
    def validate_patch_sha256(cls, value: str) -> str:
        if not SHA256_HEX_RE.match(value):
            raise ValueError("patch_sha256 must be a 64-character hex digest.")
        return value.lower()

    @model_validator(mode="after")
    def validate_unique_patch_paths(self) -> "ReferenceSolution":
        paths = [patch.path for patch in self.patches]
        if len(paths) != len(set(paths)):
            raise ValueError("ReferenceSolution cannot contain duplicate patch paths.")
        return self


class SolutionGenerationRequest(ForgeBaseModel):
    """Request contract for synthesizing a reference solution for a CodingTask."""

    task_id: UUID
    repository_id: UUID
    include_explanation: bool = True
    max_files_touched: int = Field(default=15, ge=1, le=100)


class SolutionGenerationResponse(ForgeBaseModel):
    """Response contract for generated reference solution."""

    solution: ReferenceSolution
    generated_at: datetime = Field(default_factory=utc_now)
