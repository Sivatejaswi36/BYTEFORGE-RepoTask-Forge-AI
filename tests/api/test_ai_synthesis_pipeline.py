"""API integration tests for Phase 3 AI synthesis endpoints using deterministic test doubles."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.v1.tasks import get_llm_provider
from app.core.config import AppConfig
from app.core.errors import AIProviderTimeoutError
from app.main import create_app


def _zip_repo(entries: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content in entries.items():
            zf.writestr(path, content.encode("utf-8"))
    return buf.getvalue()


class DeterministicMockLLMProvider:
    """Test-only deterministic LLMProviderProtocol double (never used in production)."""

    def __init__(self, responses: dict[str, Any] | list[Any], *, model_id: str = "mock:deterministic") -> None:
        self._responses = responses
        self._model_id = model_id
        self.calls: list[dict[str, str]] = []

    @property
    def model_identifier(self) -> str:
        return self._model_id

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
    ) -> dict[str, Any]:
        self.calls.append(
            {"system_prompt": system_prompt, "user_prompt": user_prompt, "schema_name": schema_name}
        )
        if isinstance(self._responses, list):
            item = self._responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        value = self._responses[schema_name]
        if isinstance(value, Exception):
            raise value
        return value


def _upload_sample_repo(client: TestClient) -> str:
    zip_bytes = _zip_repo(
        {
            "README.md": "# Ledger\n",
            "ledger/math_ops.py": (
                "def divide(a: float, b: float) -> float:\n"
                "    return a / b\n"
            ),
            ".env": "SECRET_KEY=top-secret-never-send-to-llm\n",
            "tests/test_math_ops.py": (
                "from ledger.math_ops import divide\n\n"
                "def test_divide():\n"
                "    assert divide(10, 2) == 5.0\n"
            ),
        }
    )
    resp = client.post(
        "/api/v1/repositories/upload",
        data={"name": "ledger-repo"},
        files={"file": ("ledger.zip", zip_bytes, "application/zip")},
    )
    assert resp.status_code == 201
    return resp.json()["repository"]["id"]


def test_full_phase3_task_solution_and_test_synthesis_flow(test_config: AppConfig) -> None:
    provider = DeterministicMockLLMProvider(
        {
            "_LLMTaskBatchPayload": {
                "tasks": [
                    {
                        "title": "Handle zero divisor in ledger/math_ops.py divide",
                        "problem_statement": (
                            "divide(a, b) in ledger/math_ops.py raises an unhandled ZeroDivisionError "
                            "instead of raising a descriptive ValueError when b is 0."
                        ),
                        "rationale": "Prevents uncaught arithmetic crashes in ledger/math_ops.py.",
                        "category": "bugfix",
                        "difficulty": "easy",
                        "requirements": [
                            {
                                "id": "REQ-1",
                                "title": "Reject zero divisor",
                                "description": "Raise ValueError('divisor cannot be zero') when b == 0 in divide().",
                                "acceptance_criteria": [
                                    "divide(10, 0) raises ValueError with 'zero' in message.",
                                    "divide(9, 3) returns 3.0 unchanged.",
                                ],
                                "target_files": ["ledger/math_ops.py"],
                            }
                        ],
                        "affected_paths": ["ledger/math_ops.py"],
                        "constraints": ["Keep divide(a: float, b: float) -> float signature."],
                        "estimated_minutes": 15,
                    }
                ]
            },
            "_LLMSolutionPayload": {
                "summary": "Add explicit zero-divisor validation to divide() in ledger/math_ops.py.",
                "explanation": "Checks if b == 0 before division and raises ValueError while preserving return type.",
                "addressed_requirement_ids": ["REQ-1"],
                "patches": [
                    {
                        "path": "ledger/math_ops.py",
                        "operation": "modify",
                        "unified_diff": (
                            "--- a/ledger/math_ops.py\n"
                            "+++ b/ledger/math_ops.py\n"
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
                        "import pytest\n"
                        "from ledger.math_ops import divide\n\n"
                        "def test_divide_positive():\n"
                        "    assert divide(9, 3) == 3.0\n\n"
                        "def test_divide_zero_negative():\n"
                        "    with pytest.raises(ValueError):\n"
                        "        divide(9, 0)\n\n"
                        "def test_divide_negative_float_edge_case():\n"
                        "    assert divide(-7.5, 2.5) == -3.0\n"
                    )
                },
                "test_cases": [
                    {
                        "name": "test_divide_positive",
                        "file_path": "tests/test_divide_guard.py",
                        "target_requirement_id": "REQ-1",
                        "test_type": "positive",
                        "description": "Verifies normal division returns expected float quotient.",
                    },
                    {
                        "name": "test_divide_zero_negative",
                        "file_path": "tests/test_divide_guard.py",
                        "target_requirement_id": "REQ-1",
                        "test_type": "negative",
                        "description": "Verifies zero divisor raises ValueError.",
                    },
                    {
                        "name": "test_divide_negative_float_edge_case",
                        "file_path": "tests/test_divide_guard.py",
                        "target_requirement_id": "REQ-1",
                        "test_type": "edge_case",
                        "description": "Verifies negative floating point dividend works accurately.",
                    },
                ],
            },
        }
    )

    app = create_app(config=test_config)
    app.dependency_overrides[get_llm_provider] = lambda: provider
    client = TestClient(app)

    repo_id = _upload_sample_repo(client)
    workspace_file = Path(test_config.storage_root) / "repositories" / repo_id / "workspace" / "ledger" / "math_ops.py"
    original_source = workspace_file.read_text(encoding="utf-8")

    # 1. Task generation
    task_resp = client.post("/api/v1/tasks/generate", json={"repository_id": repo_id, "target_count": 1})
    assert task_resp.status_code == 201
    tasks = task_resp.json()["tasks"]
    assert len(tasks) == 1
    task = tasks[0]
    task_id = task["id"]
    assert task["quality_score"]["passed_threshold"] is True
    assert task["rationale"]
    # Secrets from .env must NEVER be included in LLM prompt context
    assert "top-secret-never-send-to-llm" not in provider.calls[0]["user_prompt"]

    # Task retrieval endpoints
    assert len(client.get(f"/api/v1/tasks/{repo_id}").json()) == 1
    assert client.get(f"/api/v1/tasks/{repo_id}/{task_id}").status_code == 200

    # 2. Solution generation
    sol_resp = client.post(
        "/api/v1/solutions/generate",
        json={"repository_id": repo_id, "task_id": task_id},
    )
    assert sol_resp.status_code == 201
    solution = sol_resp.json()["solution"]
    solution_id = solution["id"]
    assert solution["patches"][0]["path"] == "ledger/math_ops.py"
    assert len(solution["patch_sha256"]) == 64

    # Original uploaded workspace file must NEVER be silently modified!
    assert workspace_file.read_text(encoding="utf-8") == original_source
    assert client.get(f"/api/v1/solutions/{repo_id}/{solution_id}").status_code == 200

    # 3. Test generation
    test_resp = client.post(
        "/api/v1/tests/generate",
        json={
            "repository_id": repo_id,
            "task_id": task_id,
            "solution_id": solution_id,
            "framework": "pytest",
            "include_edge_cases": True,
        },
    )
    assert test_resp.status_code == 201
    suite = test_resp.json()
    assert suite["syntax_validated"] is True
    assert suite["execution_status"] == "pending"
    assert suite["is_independently_verified"] is False
    assert suite["solution_id"] == solution_id
    assert client.get(f"/api/v1/tests/{repo_id}/{suite['id']}").status_code == 200


def test_phase3_error_handling_invalid_ids_duplicates_bad_schemas_and_timeouts(test_config: AppConfig) -> None:
    provider = DeterministicMockLLMProvider(
        [
            # Call 1: Task generation with invalid/ungrounded affected_paths
            {
                "tasks": [
                    {
                        "title": "Unrelated task",
                        "problem_statement": "Modify a nonexistent file unrelated to repo.",
                        "rationale": "Should be rejected by grounding check.",
                        "category": "feature",
                        "difficulty": "easy",
                        "requirements": [
                            {
                                "id": "REQ-1",
                                "title": "Fake req",
                                "description": "Modify fake/nonexistent.py file.",
                                "acceptance_criteria": ["File updated"],
                            }
                        ],
                        "affected_paths": ["fake/nonexistent.py"],
                    }
                ]
            },
            # Call 2: Valid task first time
            {
                "tasks": [
                    {
                        "title": "Validate divide inputs",
                        "problem_statement": "Validate divisor inside ledger/math_ops.py divide function.",
                        "rationale": "Avoids division by zero crashes.",
                        "category": "bugfix",
                        "difficulty": "easy",
                        "requirements": [
                            {
                                "id": "REQ-1",
                                "title": "Check divisor",
                                "description": "Raise ValueError if b == 0 in ledger/math_ops.py.",
                                "acceptance_criteria": ["divide(1, 0) raises ValueError"],
                                "target_files": ["ledger/math_ops.py"],
                            }
                        ],
                        "affected_paths": ["ledger/math_ops.py"],
                    }
                ]
            },
            # Call 3: Duplicate title on repeat generation -> rejected
            {
                "tasks": [
                    {
                        "title": "Validate divide inputs",
                        "problem_statement": "Duplicate task statement for ledger/math_ops.py.",
                        "rationale": "Duplicate check.",
                        "category": "bugfix",
                        "difficulty": "easy",
                        "requirements": [
                            {
                                "id": "REQ-1",
                                "title": "Check divisor",
                                "description": "Raise ValueError if b == 0 in ledger/math_ops.py.",
                                "acceptance_criteria": ["divide(1, 0) raises ValueError"],
                            }
                        ],
                        "affected_paths": ["ledger/math_ops.py"],
                    }
                ]
            },
            # Call 4: Malformed schema response for solution generation
            {"summary": "Too short"},
            # Call 5: Syntax-invalid generated test suite
            {
                "test_files": {"tests/test_bad.py": "def test_broken(:\n    pass\n"},
                "test_cases": [
                    {
                        "name": "test_broken",
                        "file_path": "tests/test_bad.py",
                        "target_requirement_id": "REQ-1",
                        "test_type": "positive",
                        "description": "Broken syntax test.",
                    }
                ],
            },
            # Call 6: Timeout error
            AIProviderTimeoutError("Timed out calling provider"),
        ]
    )

    app = create_app(config=test_config)
    app.dependency_overrides[get_llm_provider] = lambda: provider
    client = TestClient(app)

    # Invalid repository ID -> 404
    missing_repo = str(uuid4())
    assert (
        client.post("/api/v1/tasks/generate", json={"repository_id": missing_repo}).status_code == 404
    )

    repo_id = _upload_sample_repo(client)

    # Invalid task ID -> 404
    assert (
        client.post(
            "/api/v1/solutions/generate",
            json={"repository_id": repo_id, "task_id": str(uuid4())},
        ).status_code
        == 404
    )

    # Call 1: Ungrounded task rejected (502 AI_UNGROUNDED_TASK)
    ungrounded = client.post("/api/v1/tasks/generate", json={"repository_id": repo_id})
    assert ungrounded.status_code == 502
    assert ungrounded.json()["error"]["code"] == "AI_UNGROUNDED_TASK"

    # Call 2: Valid task saved
    ok_task = client.post("/api/v1/tasks/generate", json={"repository_id": repo_id})
    assert ok_task.status_code == 201
    task_id = ok_task.json()["tasks"][0]["id"]

    # Call 3: Duplicate task rejected
    dup = client.post("/api/v1/tasks/generate", json={"repository_id": repo_id})
    assert dup.status_code == 502
    assert dup.json()["error"]["code"] == "AI_NO_VALID_TASKS_PRODUCED"

    # Call 4: Invalid model schema response on solution generation -> 502 AI_SCHEMA_VALIDATION_FAILED
    bad_sol = client.post(
        "/api/v1/solutions/generate",
        json={"repository_id": repo_id, "task_id": task_id},
    )
    assert bad_sol.status_code == 502
    assert bad_sol.json()["error"]["code"] == "AI_SCHEMA_VALIDATION_FAILED"

    # Call 5: Syntax-invalid generated test rejected -> 502 GENERATED_TEST_SYNTAX_INVALID
    bad_test = client.post(
        "/api/v1/tests/generate",
        json={"repository_id": repo_id, "task_id": task_id, "framework": "pytest"},
    )
    assert bad_test.status_code == 502
    assert bad_test.json()["error"]["code"] == "GENERATED_TEST_SYNTAX_INVALID"

    # Call 6: Timeout -> 504 AI_PROVIDER_TIMEOUT
    timed_out = client.post(
        "/api/v1/tests/generate",
        json={"repository_id": repo_id, "task_id": task_id, "framework": "pytest"},
    )
    assert timed_out.status_code == 504
    assert timed_out.json()["error"]["code"] == "AI_PROVIDER_TIMEOUT"
