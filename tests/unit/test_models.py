"""Unit tests for all 8 core domain models and validation invariants."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.errors import SecurityPolicyError, ValidationFailedError
from app.models.common import ExecutionStatus, TaskCategory, TaskDifficulty, TestFramework
from app.models.repository import Repository, RepositoryFile, RepositorySourceType
from app.models.solution import FilePatch, PatchOperation, ReferenceSolution
from app.models.task import CodingTask, TaskRequirement
from app.models.testing import (
    RegressionReport,
    TestCaseSpec,
    TestExecutionMetrics,
    TestSuite,
    ValidationResult,
)
from app.services.benchmark_reporting import aggregate_observed_results

SAMPLE_SHA256 = "a" * 64


def test_repository_and_file_valid() -> None:
    repo_file = RepositoryFile(
        path="src/auth/tokens.py",
        language="python",
        size_bytes=1200,
        sha256=SAMPLE_SHA256,
        line_count=45,
    )
    repo = Repository(
        name="auth-service",
        source_type=RepositorySourceType.ARCHIVE_UPLOAD,
        source_reference="auth-service.zip",
        total_files=1,
        total_bytes=1200,
        primary_language="python",
        files=[repo_file],
    )
    assert repo.files[0].path == "src/auth/tokens.py"
    assert repo.total_files == 1


def test_repository_rejects_duplicate_paths() -> None:
    file_a = RepositoryFile(path="src/app.py", size_bytes=10, sha256=SAMPLE_SHA256)
    file_b = RepositoryFile(path="src/app.py", size_bytes=20, sha256=SAMPLE_SHA256)
    with pytest.raises(ValidationError, match="Duplicate repository file path"):
        Repository(
            name="dup-repo",
            source_type=RepositorySourceType.ARCHIVE_UPLOAD,
            source_reference="dup.zip",
            total_files=2,
            total_bytes=30,
            files=[file_a, file_b],
        )


def test_coding_task_and_requirements_validation() -> None:
    req = TaskRequirement(
        id="REQ-1",
        title="Validate JWT expiration",
        description="Reject expired JWT tokens during bearer verification.",
        acceptance_criteria=["Expired token returns 401", "Valid token succeeds"],
        target_files=["src/auth/tokens.py"],
    )
    task = CodingTask(
        repository_id=uuid4(),
        title="Enforce strict JWT expiration check",
        problem_statement="Currently expired tokens are accepted when leeway is negative.",
        category=TaskCategory.BUGFIX,
        difficulty=TaskDifficulty.MEDIUM,
        requirements=[req],
        affected_paths=["src/auth/tokens.py"],
    )
    assert task.requirements[0].id == "REQ-1"


def test_coding_task_rejects_duplicate_requirement_ids() -> None:
    req1 = TaskRequirement(
        id="REQ-1",
        title="First req",
        description="First requirement description text.",
        acceptance_criteria=["Criterion A"],
    )
    req2 = TaskRequirement(
        id="REQ-1",
        title="Second req",
        description="Second requirement description text.",
        acceptance_criteria=["Criterion B"],
    )
    with pytest.raises(ValidationError, match="unique IDs"):
        CodingTask(
            repository_id=uuid4(),
            title="Duplicate req task",
            problem_statement="A sufficiently long problem statement for validation.",
            category=TaskCategory.FEATURE,
            difficulty=TaskDifficulty.EASY,
            requirements=[req1, req2],
            affected_paths=["src/main.py"],
        )


def test_reference_solution_and_test_suite_models() -> None:
    repo_id = uuid4()
    task_id = uuid4()
    solution = ReferenceSolution(
        task_id=task_id,
        repository_id=repo_id,
        summary="Enforce expiration comparison in verify_token.",
        patches=[
            FilePatch(
                path="src/auth/tokens.py",
                operation=PatchOperation.MODIFY,
                unified_diff="@@ -10,2 +10,3 @@\n+    check_exp(payload)\n",
                lines_added=1,
                lines_removed=0,
            )
        ],
        addressed_requirement_ids=["REQ-1"],
        patch_sha256=SAMPLE_SHA256,
        model_identifier="test-model",
    )
    suite = TestSuite(
        task_id=task_id,
        repository_id=repo_id,
        framework=TestFramework.PYTEST,
        test_files={"tests/test_tokens_exp.py": "def test_expired_rejected(): assert True\n"},
        test_cases=[
            TestCaseSpec(
                name="test_expired_rejected",
                file_path="tests/test_tokens_exp.py",
                target_requirement_id="REQ-1",
                description="Ensures expired tokens fail verification.",
            )
        ],
    )
    assert solution.patches[0].path == "src/auth/tokens.py"
    assert suite.framework == TestFramework.PYTEST


def test_validation_result_enforces_fail_before_fix_and_network_isolation() -> None:
    base_fail = TestExecutionMetrics(
        total_tests=2, passed=0, failed=2, skipped=0, errored=0, duration_seconds=1.1
    )
    sol_pass = TestExecutionMetrics(
        total_tests=2, passed=2, failed=0, skipped=0, errored=0, duration_seconds=1.2
    )

    valid = ValidationResult(
        task_id=uuid4(),
        solution_id=uuid4(),
        test_suite_id=uuid4(),
        sandbox_image="repotask-sandbox:base",
        network_disabled=True,
        base_execution_status=ExecutionStatus.FAILED,
        base_metrics=base_fail,
        solution_execution_status=ExecutionStatus.PASSED,
        solution_metrics=sol_pass,
        is_valid_task=True,
    )
    assert valid.is_valid_task is True

    # Cannot mark valid if base tests already passed (no fail-before-fix proof)
    with pytest.raises(ValidationError, match="base_execution_status to be FAILED"):
        ValidationResult(
            task_id=uuid4(),
            solution_id=uuid4(),
            test_suite_id=uuid4(),
            sandbox_image="repotask-sandbox:base",
            network_disabled=True,
            base_execution_status=ExecutionStatus.PASSED,
            base_metrics=sol_pass,
            solution_execution_status=ExecutionStatus.PASSED,
            solution_metrics=sol_pass,
            is_valid_task=True,
        )

    # Cannot record validation with network enabled
    with pytest.raises(ValidationError, match="network enabled"):
        ValidationResult(
            task_id=uuid4(),
            solution_id=uuid4(),
            test_suite_id=uuid4(),
            sandbox_image="repotask-sandbox:base",
            network_disabled=False,
            base_execution_status=ExecutionStatus.FAILED,
            base_metrics=base_fail,
            solution_execution_status=ExecutionStatus.PASSED,
            solution_metrics=sol_pass,
            is_valid_task=True,
        )


def test_regression_report_and_deterministic_benchmark_aggregation() -> None:
    repo_id = uuid4()
    baseline = TestExecutionMetrics(
        total_tests=5, passed=5, failed=0, skipped=0, errored=0, duration_seconds=2.0
    )
    post = TestExecutionMetrics(
        total_tests=5, passed=4, failed=1, skipped=0, errored=0, duration_seconds=2.1
    )

    with pytest.raises(ValidationError, match="regression_detected must be True"):
        RegressionReport(
            repository_id=repo_id,
            task_id=uuid4(),
            solution_id=uuid4(),
            sandbox_image="repotask-sandbox:base",
            baseline_metrics=baseline,
            post_patch_metrics=post,
            newly_failing_tests=["tests/test_login.py::test_session"],
            regression_detected=False,
        )

    reg = RegressionReport(
        repository_id=repo_id,
        task_id=uuid4(),
        solution_id=uuid4(),
        sandbox_image="repotask-sandbox:base",
        baseline_metrics=baseline,
        post_patch_metrics=post,
        newly_failing_tests=["tests/test_login.py::test_session"],
        regression_detected=True,
    )

    val = ValidationResult(
        task_id=reg.task_id,
        solution_id=reg.solution_id,
        test_suite_id=uuid4(),
        sandbox_image="repotask-sandbox:base",
        network_disabled=True,
        base_execution_status=ExecutionStatus.FAILED,
        base_metrics=TestExecutionMetrics(
            total_tests=1, passed=0, failed=1, skipped=0, errored=0, duration_seconds=0.5
        ),
        solution_execution_status=ExecutionStatus.PASSED,
        solution_metrics=TestExecutionMetrics(
            total_tests=1, passed=1, failed=0, skipped=0, errored=0, duration_seconds=0.5
        ),
        is_valid_task=True,
    )

    report = aggregate_observed_results(
        repository_id=repo_id,
        validations=[val],
        regressions=[reg],
    )
    assert report.total_tasks_evaluated == 1
    assert report.valid_tasks_count == 1
    assert report.regressions_detected_count == 1
    assert report.pass_rate == 1.0

    with pytest.raises(ValidationFailedError):
        aggregate_observed_results(repository_id=repo_id, validations=[], regressions=[])


def test_file_patch_rejects_path_traversal() -> None:
    with pytest.raises(SecurityPolicyError):
        FilePatch(
            path="../../etc/passwd",
            operation=PatchOperation.MODIFY,
            unified_diff="--- a/x\n+++ b/x\n",
        )
