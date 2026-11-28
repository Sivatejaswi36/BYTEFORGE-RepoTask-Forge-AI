"""CodingTask and TaskRequirement Pydantic schemas."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from app.core.security import sanitize_relative_path
from app.models.common import ForgeBaseModel, TaskCategory, TaskDifficulty, utc_now


class TaskRequirement(ForgeBaseModel):
    """Atomic, testable requirement belonging to a CodingTask."""

    id: str = Field(..., min_length=2, max_length=32, pattern=r"^REQ-[A-Za-z0-9_-]+$")
    title: str = Field(..., min_length=3, max_length=160)
    description: str = Field(..., min_length=10, max_length=2000)
    acceptance_criteria: list[str] = Field(..., min_length=1, max_length=20)
    target_files: list[str] = Field(default_factory=list, max_length=50)
    is_mandatory: bool = True

    @field_validator("acceptance_criteria")
    @classmethod
    def validate_non_empty_criteria(cls, values: list[str]) -> list[str]:
        cleaned = [item.strip() for item in values if item.strip()]
        if not cleaned:
            raise ValueError("acceptance_criteria must contain at least one non-empty item.")
        return cleaned

    @field_validator("target_files")
    @classmethod
    def validate_target_paths(cls, values: list[str]) -> list[str]:
        return [sanitize_relative_path(path) for path in values]


class TaskQualityScore(ForgeBaseModel):
    """Transparent, rubric-based quality evaluation for a generated CodingTask."""

    overall_score: float = Field(..., ge=0.0, le=1.0)
    requirement_clarity: float = Field(..., ge=0.0, le=1.0)
    acceptance_criteria_completeness: float = Field(..., ge=0.0, le=1.0)
    repository_relevance: float = Field(..., ge=0.0, le=1.0)
    testability: float = Field(..., ge=0.0, le=1.0)
    difficulty_consistency: float = Field(..., ge=0.0, le=1.0)
    passed_threshold: bool
    reasons: list[str] = Field(default_factory=list)


class CodingTask(ForgeBaseModel):
    """Realistic software engineering task grounded in a specific repository snapshot."""

    id: UUID = Field(default_factory=uuid4)
    repository_id: UUID
    title: str = Field(..., min_length=5, max_length=200)
    problem_statement: str = Field(..., min_length=20, max_length=10_000)
    rationale: str = Field(default="", max_length=3000)
    category: TaskCategory
    difficulty: TaskDifficulty
    requirements: list[TaskRequirement] = Field(..., min_length=1, max_length=30)
    affected_paths: list[str] = Field(..., min_length=1, max_length=100)
    constraints: list[str] = Field(default_factory=list, max_length=30)
    base_commit_sha: str | None = Field(default=None, min_length=7, max_length=64)
    estimated_minutes: int = Field(default=30, ge=5, le=480)
    quality_score: TaskQualityScore | None = None
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("affected_paths")
    @classmethod
    def validate_affected_paths(cls, values: list[str]) -> list[str]:
        return [sanitize_relative_path(path) for path in values]

    @model_validator(mode="after")
    def validate_unique_requirement_ids(self) -> "CodingTask":
        req_ids = [req.id for req in self.requirements]
        if len(req_ids) != len(set(req_ids)):
            raise ValueError("Task requirements must have unique IDs.")
        return self


class TaskGenerationRequest(ForgeBaseModel):
    """Request contract for AI task generation against an analyzed repository."""

    repository_id: UUID
    target_count: int = Field(default=3, ge=1, le=20)
    difficulty_filter: list[TaskDifficulty] = Field(default_factory=list, max_length=4)
    category_filter: list[TaskCategory] = Field(default_factory=list, max_length=5)
    focus_paths: list[str] = Field(default_factory=list, max_length=25)
    hackathon_mode: bool = False

    @field_validator("focus_paths")
    @classmethod
    def validate_focus_paths(cls, values: list[str]) -> list[str]:
        return [sanitize_relative_path(path) for path in values]

    @model_validator(mode="after")
    def validate_hackathon_constraints(self) -> "TaskGenerationRequest":
        if self.hackathon_mode:
            if self.target_count != 5:
                raise ValueError("Hackathon mode requires target_count=5 distinct coding tasks.")
            if TaskCategory.BUGFIX in self.category_filter:
                raise ValueError("Hackathon mode excludes bugfix tasks; generate feature tasks only.")
        return self


class TaskGenerationResponse(ForgeBaseModel):
    """Response contract containing generated tasks."""

    repository_id: UUID
    tasks: list[CodingTask]
    model_identifier: str = Field(..., min_length=1, max_length=128)
    generated_at: datetime = Field(default_factory=utc_now)
