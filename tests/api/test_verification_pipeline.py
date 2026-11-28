"""API integration tests for Phase 4 validation, regression, and verification report endpoints."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.api.v1.tasks import get_llm_provider
from app.api.v1.validation import get_container_executor
from app.core.config import AppConfig
from app.core.errors import SandboxUnavailableError
from app.core.security import ContainerSandboxPolicy
from app.main import create_app
from app.models.common import ExecutionStatus
from app.services.container_sandbox import ContainerExecutionResult, SandboxCommandSpec


def _zip_repo(entries: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content in entries.items():
            zf.writestr(path, content.encode("utf-8"))
    return buf.getvalue()


class _FakeLLMProvider:
    model_identifier = "mock:phase4-test"

    def __init__(self, responses: dict[str, Any]) -> None:
        self._responses = responses

    async def generate_structured(self, *, system_prompt: str, user_prompt: str, schema_name: str) -> dict[str, Any]:
        return self._responses[schema_name]


class _FakeContainerExecutor:
    """Safe deterministic ContainerExecutorProtocol double checking patched workspace contents."""

    def __init__(self, scenario: str = "valid_pass") -> None:
        self.policy = ContainerSandboxPolicy()
        self.scenario = scenario
        self.calls: list[SandboxCommandSpec] = []

    async def execute(self, spec: SandboxCommandSpec) -> ContainerExecutionResult:
        self.calls.append(spec)
        if self.scenario == "docker_missing":
            raise SandboxUnavailableError("Docker not installed")
        if self.scenario == "timeout":
            return ContainerExecutionResult(
                status=ExecutionStatus.TIMED_OUT,
                exit_code=124,
                stdout="",
                stderr="Timed out after 5s",
                duration_seconds=5.0,
                image_used=self.policy.image,
            )

        ws = Path(spec.workspace_path)
        ops_code = (ws / "calc" / "ops.py").read_text(encoding="utf-8")
        is_patched = "if b == 0:" in ops_code

        # Feature test validation run vs baseline existing regression test run
        running_feature_test = any("test_divide_guard.py" in arg for arg in spec.command)
        if running_feature_test:
            if self.scenario == "already_passing_on_base":
                return ContainerExecutionResult(
                    status=ExecutionStatus.PASSED,
                    exit_code=0,
                    stdout="tests/test_divide_guard.py::test_div_zero PASSED [100%]\n",
                    stderr="",
                    duration_seconds=0.1,
                    image_used=self.policy.image,
                )
            if not is_patched:
                return ContainerExecutionResult(
                    status=ExecutionStatus.FAILED,
                    exit_code=1,
                    stdout=(
                        "tests/test_divide_guard.py::test_div_ok PASSED [ 50%]\n"
                        "tests/test_divide_guard.py::test_div_zero FAILED [100%]\n"
                        "FAILED tests/test_divide_guard.py::test_div_zero - ZeroDivisionError\n"
                    ),
                    stderr="",
                    duration_seconds=0.15,
                    image_used=self.policy.image,
                )
            if self.scenario == "patch_still_fails":
                return ContainerExecutionResult(
                    status=ExecutionStatus.FAILED,
                    exit_code=1,
                    stdout="tests/test_divide_guard.py::test_div_zero FAILED [100%]\n",
                    stderr="",
                    duration_seconds=0.15,
                    image_used=self.policy.image,
                )
            return ContainerExecutionResult(
                status=ExecutionStatus.PASSED,
                exit_code=0,
                stdout=(
                    "tests/test_divide_guard.py::test_div_ok PASSED [ 50%]\n"
                    "tests/test_divide_guard.py::test_div_zero PASSED [100%]\n"
                ),
                stderr="",
                duration_seconds=0.12,
                image_used=self.policy.image,
            )

        # Existing regression suite run
        if self.scenario == "regression_introduced" and is_patched:
            return ContainerExecutionResult(
                status=ExecutionStatus.FAILED,
                exit_code=1,
                stdout=(
                    "tests/test_ops.py::test_add PASSED [ 50%]\n"
                    "tests/test_ops.py::test_existing_divide FAILED [100%]\n"
                    "FAILED tests/test_ops.py::test_existing_divide - ValueError\n"
                ),
                stderr="",
                duration_seconds=0.2,
                image_used=self.policy.image,
            )
        if self.scenario == "pre_existing_failure":
            return ContainerExecutionResult(
                status=ExecutionStatus.FAILED,
                exit_code=1,
                stdout=(
                    "tests/test_ops.py::test_add PASSED [ 50%]\n"
                    "tests/test_ops.py::test_known_broken FAILED [100%]\n"
                    "FAILED tests/test_ops.py::test_known_broken - AssertionError\n"
                ),
                stderr="",
                duration_seconds=0.2,
                image_used=self.policy.image,
            )
        return ContainerExecutionResult(
            status=ExecutionStatus.PASSED,
            exit_code=0,
            stdout=(
                "tests/test_ops.py::test_add PASSED [ 50%]\n"
                "tests/test_ops.py::test_existing_divide PASSED [100%]\n"
            ),
            stderr="",
            duration_seconds=0.18,
            image_used=self.policy.image,
        )


def _setup_artifacts(client: TestClient) -> tuple[str, str, str, str]:
    zip_bytes = _zip_repo(
        {
            "calc/ops.py": "def divide(a: float, b: float) -> float:\n    return a / b\n",
            "tests/test_ops.py": "from calc.ops import divide\ndef test_existing_divide(): assert divide(8, 2) == 4.0\n",
        }
    )
    repo_id = client.post(
        "/api/v1/repositories/upload",
        data={"name": "calc"},
        files={"file": ("calc.zip", zip_bytes, "application/zip")},
    ).json()["repository"]["id"]

    task_id = client.post(
        "/api/v1/tasks/generate",
        json={"repository_id": repo_id, "target_count": 1},
    ).json()["tasks"][0]["id"]

    sol_id = client.post(
        "/api/v1/solutions/generate",
        json={"repository_id": repo_id, "task_id": task_id},
    ).json()["solution"]["id"]

    suite_id = client.post(
        "/api/v1/tests/generate",
        json={"repository_id": repo_id, "task_id": task_id, "solution_id": sol_id, "framework": "pytest"},
    ).json()["id"]

    return repo_id, task_id, sol_id, suite_id


def _build_client(config: AppConfig, executor: _FakeContainerExecutor) -> TestClient:
    llm = _FakeLLMProvider(
        {
            "_LLMTaskBatchPayload": {
                "tasks": [
                    {
                        "title": "Guard zero divisor in calc/ops.py",
                        "problem_statement": "divide() in calc/ops.py raises ZeroDivisionError instead of ValueError.",
                        "rationale": "Improves input validation in calc/ops.py.",
                        "category": "bugfix",
                        "difficulty": "easy",
                        "requirements": [
                            {
                                "id": "REQ-1",
                                "title": "Raise ValueError when b == 0",
                                "description": "Update divide(a, b) in calc/ops.py to raise ValueError on zero.",
                                "acceptance_criteria": ["divide(4, 0) raises ValueError", "divide(4, 2) returns 2.0"],
                                "target_files": ["calc/ops.py"],
                            }
                        ],
                        "affected_paths": ["calc/ops.py"],
                    }
                ]
            },
            "_LLMSolutionPayload": {
                "summary": "Raise ValueError when divisor is zero in calc/ops.py.",
                "explanation": "Adds explicit zero check before division.",
                "addressed_requirement_ids": ["REQ-1"],
                "patches": [
                    {
                        "path": "calc/ops.py",
                        "operation": "modify",
                        "unified_diff": (
                            "--- a/calc/ops.py\n"
                            "+++ b/calc/ops.py\n"
                            "@@ -1,2 +1,4 @@\n"
                            " def divide(a: float, b: float) -> float:\n"
                            "+    if b == 0:\n"
                            "+        raise ValueError('divisor cannot be zero')\n"
                            "     return a / b\n"
                        ),
                        "lines_added": 2,
                        "lines_removed": 0,
                    }
                ],
            },
            "_LLMTestSuitePayload": {
                "test_files": {
                    "tests/test_divide_guard.py": (
                        "import pytest\nfrom calc.ops import divide\n"
                        "def test_div_ok(): assert divide(4, 2) == 2.0\n"
                        "def test_div_zero():\n    with pytest.raises(ValueError):\n        divide(4, 0)\n"
                    )
                },
                "test_cases": [
                    {
                        "name": "test_div_ok",
                        "file_path": "tests/test_divide_guard.py",
                        "target_requirement_id": "REQ-1",
                        "test_type": "positive",
                        "description": "Happy path.",
                    },
                    {
                        "name": "test_div_zero",
                        "file_path": "tests/test_divide_guard.py",
                        "target_requirement_id": "REQ-1",
                        "test_type": "negative",
                        "description": "Zero divisor check.",
                    },
                ],
            },
        }
    )
    app = create_app(config=config)
    app.dependency_overrides[get_llm_provider] = lambda: llm
    app.dependency_overrides[get_container_executor] = lambda: executor
    return TestClient(app)


def test_full_phase4_validation_regression_and_report_verified(test_config: AppConfig) -> None:
    executor = _FakeContainerExecutor(scenario="valid_pass")
    client = _build_client(test_config, executor)
    repo_id, task_id, sol_id, suite_id = _setup_artifacts(client)

    orig_file = Path(test_config.storage_root) / "repositories" / repo_id / "workspace" / "calc" / "ops.py"
    orig_text = orig_file.read_text(encoding="utf-8")

    # 1. Task Validation
    val_resp = client.post(
        "/api/v1/validation/run",
        json={"repository_id": repo_id, "task_id": task_id, "solution_id": sol_id, "test_suite_id": suite_id},
    )
    assert val_resp.status_code == 200
    val = val_resp.json()
    assert val["is_valid_task"] is True
    assert val["base_execution_status"] == "failed"
    assert val["solution_execution_status"] == "passed"
    assert val["network_disabled"] is True

    # TestSuite is now marked independently verified only AFTER actual execution
    suite_after = client.get(f"/api/v1/tests/{repo_id}/{suite_id}").json()
    assert suite_after["is_independently_verified"] is True
    assert suite_after["execution_status"] == "passed"

    # Original repository remains completely unmodified
    assert orig_file.read_text(encoding="utf-8") == orig_text

    # 2. Regression Testing
    reg_resp = client.post(
        "/api/v1/regression/run",
        json={"repository_id": repo_id, "task_id": task_id, "solution_id": sol_id},
    )
    assert reg_resp.status_code == 200
    reg = reg_resp.json()
    assert reg["regression_detected"] is False
    assert reg["newly_failing_tests"] == []
    assert orig_file.read_text(encoding="utf-8") == orig_text

    # 3. Verification Report (JSON + Markdown)
    rep_resp = client.post(
        "/api/v1/reports/generate",
        json={
            "repository_id": repo_id,
            "validation_result_ids": [val["id"]],
            "regression_report_ids": [reg["id"]],
            "format": "markdown",
        },
    )
    assert rep_resp.status_code == 201
    report = rep_resp.json()
    assert report["overall_status"] == "verified"
    assert report["pass_rate"] == 1.0
    assert report["repository_summary"]["name"] == "calc"
    assert len(report["task_details"]) == 1
    assert len(report["solution_summaries"]) == 1
    assert report["security_configuration"]["network_disabled"] is True
    assert report["security_configuration"]["host_execution_blocked"] is True
    assert "Verification Report" in report["markdown_report"]
    assert client.get(f"/api/v1/reports/{repo_id}/{report['id']}").status_code == 200
    assert len(client.get(f"/api/v1/tests/{repo_id}").json()) == 1
    assert len(client.get(f"/api/v1/validation/{repo_id}").json()) == 1
    assert len(client.get(f"/api/v1/regression/{repo_id}").json()) == 1
    assert len(client.get(f"/api/v1/reports/{repo_id}").json()) == 1


def test_phase4_detects_regressions_separates_pre_existing_and_reports_failures(test_config: AppConfig) -> None:
    executor = _FakeContainerExecutor(scenario="regression_introduced")
    client = _build_client(test_config, executor)
    repo_id, task_id, sol_id, suite_id = _setup_artifacts(client)

    val_id = client.post(
        "/api/v1/validation/run",
        json={"repository_id": repo_id, "task_id": task_id, "solution_id": sol_id, "test_suite_id": suite_id},
    ).json()["id"]

    reg = client.post(
        "/api/v1/regression/run",
        json={"repository_id": repo_id, "task_id": task_id, "solution_id": sol_id},
    ).json()
    assert reg["regression_detected"] is True
    assert reg["newly_failing_tests"] == ["tests/test_ops.py::test_existing_divide"]
    assert reg["pre_existing_failures"] == []

    # Pre-existing failure should NOT be flagged as a new regression
    executor.scenario = "pre_existing_failure"
    pre_reg = client.post(
        "/api/v1/regression/run",
        json={"repository_id": repo_id, "task_id": task_id, "solution_id": sol_id},
    ).json()
    assert pre_reg["regression_detected"] is False
    assert pre_reg["newly_failing_tests"] == []
    assert pre_reg["pre_existing_failures"] == ["tests/test_ops.py::test_known_broken"]

    # Incomplete report (0 validations)
    incomplete = client.post(
        "/api/v1/reports/generate",
        json={"repository_id": repo_id, "task_id": task_id, "solution_id": sol_id},
    ).json()
    assert incomplete["overall_status"] == "incomplete"
    assert incomplete["pass_rate"] == 0.0

    # Failed report when regression was detected
    failed_rep = client.post(
        "/api/v1/reports/generate",
        json={
            "repository_id": repo_id,
            "validation_result_ids": [val_id],
            "regression_report_ids": [reg["id"]],
        },
    ).json()
    assert failed_rep["overall_status"] == "failed"


def test_phase4_handles_timeout_docker_unavailable_and_unsupported_runtime(test_config: AppConfig) -> None:
    # Timeout scenario
    timeout_exec = _FakeContainerExecutor(scenario="timeout")
    client = _build_client(test_config, timeout_exec)
    repo_id, task_id, sol_id, suite_id = _setup_artifacts(client)

    val_timeout = client.post(
        "/api/v1/validation/run",
        json={"repository_id": repo_id, "task_id": task_id, "solution_id": sol_id, "test_suite_id": suite_id},
    ).json()
    assert val_timeout["is_valid_task"] is False
    assert val_timeout["solution_execution_status"] == "timed_out"
    assert client.get(f"/api/v1/tests/{repo_id}/{suite_id}").json()["is_independently_verified"] is False

    # Docker unavailable -> 503 SANDBOX_RUNTIME_UNAVAILABLE
    timeout_exec.scenario = "docker_missing"
    missing_docker = client.post(
        "/api/v1/validation/run",
        json={"repository_id": repo_id, "task_id": task_id, "solution_id": sol_id, "test_suite_id": suite_id},
    )
    assert missing_docker.status_code == 503
    assert missing_docker.json()["error"]["code"] == "SANDBOX_RUNTIME_UNAVAILABLE"

    # Unsupported runtime (Go repo) -> 422 UNSUPPORTED_RUNTIME
    from uuid import UUID
    from app.models.common import TaskCategory, TaskDifficulty
    from app.models.solution import FilePatch, PatchOperation, ReferenceSolution
    from app.models.task import CodingTask, TaskRequirement
    from app.services.storage import LocalRepositoryStorage

    go_zip = _zip_repo({"main.go": "package main\nfunc main() {}\n", "main_test.go": "package main\n"})
    go_repo_id = client.post(
        "/api/v1/repositories/upload",
        data={"name": "go-svc"},
        files={"file": ("go-svc.zip", go_zip, "application/zip")},
    ).json()["repository"]["id"]
    storage = LocalRepositoryStorage(test_config)
    go_task = CodingTask(
        repository_id=UUID(go_repo_id),
        title="Add greeting helper in main.go",
        problem_statement="Add a helper function to main.go that returns a formatted greeting.",
        rationale="Improves modularity in main.go.",
        category=TaskCategory.FEATURE,
        difficulty=TaskDifficulty.EASY,
        requirements=[
            TaskRequirement(
                id="REQ-1",
                title="Add Greet",
                description="Implement Greet() returning hello world.",
                acceptance_criteria=["Greet() returns 'hello world'"],
                target_files=["main.go"],
            )
        ],
        affected_paths=["main.go"],
    )
    storage.save_task(go_task)
    go_sol = ReferenceSolution(
        task_id=go_task.id,
        repository_id=UUID(go_repo_id),
        summary="Add Greet function to main.go.",
        patches=[
            FilePatch(
                path="main.go",
                operation=PatchOperation.MODIFY,
                unified_diff="@@ -1,2 +1,3 @@\n package main\n func main() {}\n+func Greet() string { return \"hello world\" }\n",
                lines_added=1,
                lines_removed=0,
            )
        ],
        addressed_requirement_ids=["REQ-1"],
        patch_sha256="a" * 64,
        model_identifier="mock:go",
    )
    storage.save_solution(go_sol)

    go_reg = client.post(
        "/api/v1/regression/run",
        json={"repository_id": go_repo_id, "task_id": str(go_task.id), "solution_id": str(go_sol.id)},
    )
    assert go_reg.status_code == 422
    assert go_reg.json()["error"]["code"] == "UNSUPPORTED_RUNTIME"
