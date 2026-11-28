"""TestSuite, ValidationResult, RegressionReport, and BenchmarkReport Pydantic schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from app.core.security import sanitize_relative_path
from app.models.common import (
    ExecutionStatus,
    ForgeBaseModel,
    TestFramework,
    utc_now,
)


class TestCaseSpec(ForgeBaseModel):
    """Individual generated test case linked to a TaskRequirement."""

    name: str = Field(..., min_length=2, max_length=200)
    file_path: str = Field(..., min_length=1, max_length=512)
    target_requirement_id: str = Field(..., min_length=2, max_length=32, pattern=r"^REQ-[A-Za-z0-9_-]+$")
    test_type: str = Field(default="positive", pattern=r"^(positive|negative|edge_case)$")
    description: str = Field(..., min_length=5, max_length=1000)

    @field_validator("file_path")
    @classmethod
    def validate_file_path(cls, value: str) -> str:
        return sanitize_relative_path(value)


class TestSuite(ForgeBaseModel):
    """Collection of generated feature tests verifying a CodingTask."""

    id: UUID = Field(default_factory=uuid4)
    task_id: UUID
    repository_id: UUID
    solution_id: UUID | None = None
    framework: TestFramework
    test_files: dict[str, str] = Field(..., min_length=1)
    test_cases: list[TestCaseSpec] = Field(..., min_length=1, max_length=200)
    syntax_validated: bool = False
    execution_status: ExecutionStatus = ExecutionStatus.PENDING
    is_independently_verified: bool = False
    model_identifier: str | None = Field(default=None, max_length=128)
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("test_files")
    @classmethod
    def validate_test_files(cls, value: dict[str, str]) -> dict[str, str]:
        validated: dict[str, str] = {}
        for raw_path, content in value.items():
            clean_path = sanitize_relative_path(raw_path)
            if not content.strip():
                raise ValueError(f"Generated test file {clean_path!r} cannot be empty.")
            validated[clean_path] = content
        return validated

    @model_validator(mode="after")
    def validate_unverified_status(self) -> "TestSuite":
        if not self.is_independently_verified and self.execution_status == ExecutionStatus.PASSED:
            raise ValueError(
                "Generated TestSuite cannot have execution_status=PASSED without independent verification."
            )
        return self


class TestExecutionMetrics(ForgeBaseModel):
    """Measured test run counts from an isolated container execution."""

    total_tests: int = Field(..., ge=0)
    passed: int = Field(..., ge=0)
    failed: int = Field(..., ge=0)
    skipped: int = Field(..., ge=0)
    errored: int = Field(default=0, ge=0)
    duration_seconds: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def validate_counts_sum(self) -> "TestExecutionMetrics":
        accounted = self.passed + self.failed + self.skipped + self.errored
        if accounted != self.total_tests:
            raise ValueError(
                f"Test counts ({accounted}) do not equal total_tests ({self.total_tests})."
            )
        return self


class TestCaseResult(ForgeBaseModel):
    """Observed outcome for an individual test case in a container run."""

    name: str = Field(..., min_length=1, max_length=256)
    status: ExecutionStatus
    duration_seconds: float = Field(..., ge=0.0)
    failure_message: str | None = Field(default=None, max_length=4000)


class ValidationResult(ForgeBaseModel):
    """Independent validation proof: feature tests fail on base repo and pass with solution."""

    id: UUID = Field(default_factory=uuid4)
    repository_id: UUID | None = None
    task_id: UUID
    solution_id: UUID
    test_suite_id: UUID
    runtime_used: str = Field(default="python", min_length=1, max_length=64)
    sandbox_image: str = Field(..., min_length=1, max_length=200)
    network_disabled: bool = True
    base_execution_status: ExecutionStatus
    base_exit_code: int | None = None
    base_metrics: TestExecutionMetrics
    base_stdout: str = Field(default="", max_length=50_000)
    base_stderr: str = Field(default="", max_length=50_000)
    solution_execution_status: ExecutionStatus
    solution_exit_code: int | None = None
    solution_metrics: TestExecutionMetrics
    solution_stdout: str = Field(default="", max_length=50_000)
    solution_stderr: str = Field(default="", max_length=50_000)
    case_results: list[TestCaseResult] = Field(default_factory=list)
    is_valid_task: bool
    failure_reason: str | None = Field(default=None, max_length=2000)
    executed_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_integrity_invariants(self) -> "ValidationResult":
        if not self.network_disabled:
            raise ValueError("ValidationResult cannot be recorded with sandbox network enabled.")
        if self.is_valid_task:
            # Fail-to-pass invariant: feature tests must fail on base and pass on reference solution.
            if self.base_execution_status != ExecutionStatus.FAILED:
                raise ValueError(
                    "is_valid_task=True requires base_execution_status to be FAILED (fail-before-fix)."
                )
            if self.solution_execution_status != ExecutionStatus.PASSED:
                raise ValueError(
                    "is_valid_task=True requires solution_execution_status to be PASSED."
                )
            if self.solution_metrics.failed > 0 or self.solution_metrics.errored > 0:
                raise ValueError(
                    "is_valid_task=True cannot have failing or errored tests in solution_metrics."
                )
        return self


class RegressionReport(ForgeBaseModel):
    """Comparison of existing repository test suite before and after applying a solution."""

    id: UUID = Field(default_factory=uuid4)
    repository_id: UUID
    task_id: UUID
    solution_id: UUID
    runtime_used: str = Field(default="python", min_length=1, max_length=64)
    sandbox_image: str = Field(..., min_length=1, max_length=200)
    baseline_status: ExecutionStatus = ExecutionStatus.PASSED
    baseline_exit_code: int | None = None
    baseline_metrics: TestExecutionMetrics
    post_patch_status: ExecutionStatus = ExecutionStatus.PASSED
    post_patch_exit_code: int | None = None
    post_patch_metrics: TestExecutionMetrics
    newly_failing_tests: list[str] = Field(default_factory=list)
    pre_existing_failures: list[str] = Field(default_factory=list)
    newly_passing_tests: list[str] = Field(default_factory=list)
    regression_detected: bool
    executed_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_regression_consistency(self) -> "RegressionReport":
        if self.newly_failing_tests and not self.regression_detected:
            raise ValueError(
                "regression_detected must be True when newly_failing_tests is non-empty."
            )
        return self


class TestGenerationRequest(ForgeBaseModel):
    """Request contract for generating feature tests for a CodingTask."""

    task_id: UUID
    repository_id: UUID
    solution_id: UUID | None = None
    framework: TestFramework
    include_edge_cases: bool = True


class TaskValidationRequest(ForgeBaseModel):
    """Request contract for running fail-to-pass container validation."""

    repository_id: UUID | None = None
    task_id: UUID
    solution_id: UUID
    test_suite_id: UUID
    timeout_seconds: int = Field(default=120, ge=5, le=900)


class RegressionRunRequest(ForgeBaseModel):
    """Request contract for running repository baseline vs post-patch regression tests."""

    repository_id: UUID
    task_id: UUID
    solution_id: UUID
    timeout_seconds: int = Field(default=180, ge=5, le=900)


class ReportGenerationRequest(ForgeBaseModel):
    """Request contract for compiling a benchmark report from observed validation/regression runs."""

    repository_id: UUID
    task_id: UUID | None = None
    solution_id: UUID | None = None
    validation_result_ids: list[UUID] = Field(default_factory=list, max_length=100)
    regression_report_ids: list[UUID] = Field(default_factory=list, max_length=100)
    format: str = Field(default="json", pattern=r"^(json|markdown)$")


class BenchmarkReport(ForgeBaseModel):
    """Structured verification report derived strictly from recorded ValidationResult/RegressionReport rows."""

    id: UUID = Field(default_factory=uuid4)
    repository_id: UUID
    overall_status: str = Field(
        default="incomplete",
        pattern=r"^(verified|failed|incomplete|unsupported_runtime)$",
    )
    status_reasons: list[str] = Field(default_factory=list)
    total_tasks_evaluated: int = Field(..., ge=0)
    valid_tasks_count: int = Field(..., ge=0)
    regressions_detected_count: int = Field(..., ge=0)
    pass_rate: float = Field(..., ge=0.0, le=1.0)
    repository_summary: dict[str, Any] = Field(default_factory=dict)
    task_details: list[dict[str, Any]] = Field(default_factory=list)
    solution_summaries: list[dict[str, Any]] = Field(default_factory=list)
    validation_results: list[ValidationResult] = Field(default_factory=list)
    regression_reports: list[RegressionReport] = Field(default_factory=list)
    execution_environment: dict[str, Any] = Field(default_factory=dict)
    security_configuration: dict[str, Any] = Field(default_factory=dict)
    validation_result_ids: list[UUID] = Field(default_factory=list)
    regression_report_ids: list[UUID] = Field(default_factory=list)
    markdown_report: str | None = None
    generated_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_benchmark_bounds(self) -> "BenchmarkReport":
        if self.valid_tasks_count > self.total_tasks_evaluated:
            raise ValueError("valid_tasks_count cannot exceed total_tasks_evaluated.")
        return self
