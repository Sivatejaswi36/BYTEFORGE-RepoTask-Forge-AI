"""API contract tests verifying system endpoints, Phase 2-4 readiness, and error handling."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


def test_health_endpoint_masks_api_key_and_enforces_sandbox(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["sandbox_enforced"] is True
    assert data["configuration"]["llm_api_key"] == "sk-***999"
    assert "sk-test-secret-key-9999" not in response.text


def test_capabilities_lists_all_nine_implemented_pipeline_modules(client: TestClient) -> None:
    response = client.get("/api/v1/capabilities")
    assert response.status_code == 200
    modules = response.json()
    assert len(modules) == 9
    assert [m["stage_order"] for m in modules] == list(range(1, 10))
    assert all(m["status"] == "implemented" for m in modules)


def test_repository_upload_rejects_oversized_and_unsafe_payloads(client: TestClient) -> None:
    oversized = client.post(
        "/api/v1/repositories/upload",
        json={
            "name": "big-repo",
            "source_type": "archive_upload",
            "archive_filename": "big-repo.zip",
            "archive_size_bytes": 5_000_000,
        },
    )
    assert oversized.status_code == 400
    assert oversized.json()["error"]["code"] == "UPLOAD_SIZE_EXCEEDED"

    insecure_git = client.post(
        "/api/v1/repositories/upload",
        json={
            "name": "bad-url",
            "source_type": "git_https",
            "git_url": "http://example.com/repo.git",
        },
    )
    assert insecure_git.status_code == 422

    traversal = client.post(
        "/api/v1/repositories/upload",
        json={
            "name": "evil-repo",
            "source_type": "archive_upload",
            "archive_filename": "../../evil.zip",
            "archive_size_bytes": 1024,
        },
    )
    assert traversal.status_code == 400
    assert traversal.json()["error"]["code"] == "PATH_TRAVERSAL_REJECTED"


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        (
            "POST",
            "/api/v1/tasks/generate",
            {"repository_id": str(uuid4()), "target_count": 2},
        ),
        (
            "POST",
            "/api/v1/solutions/generate",
            {"task_id": str(uuid4()), "repository_id": str(uuid4())},
        ),
        (
            "POST",
            "/api/v1/tests/generate",
            {"task_id": str(uuid4()), "repository_id": str(uuid4()), "framework": "pytest"},
        ),
    ],
)
def test_phase3_endpoints_fail_explicitly_when_llm_unconfigured(
    client: TestClient,
    method: str,
    path: str,
    payload: dict[str, object],
) -> None:
    response = client.request(method, path, json=payload)
    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] in {"UNSUPPORTED_LLM_PROVIDER", "AI_PROVIDER_NOT_CONFIGURED"}


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        (
            "POST",
            "/api/v1/validation/run",
            {
                "task_id": str(uuid4()),
                "solution_id": str(uuid4()),
                "test_suite_id": str(uuid4()),
            },
        ),
        (
            "POST",
            "/api/v1/regression/run",
            {
                "repository_id": str(uuid4()),
                "task_id": str(uuid4()),
                "solution_id": str(uuid4()),
            },
        ),
        (
            "POST",
            "/api/v1/reports/generate",
            {"repository_id": str(uuid4()), "validation_result_ids": [str(uuid4())]},
        ),
    ],
)
def test_phase4_endpoints_return_404_for_missing_entities(
    client: TestClient,
    method: str,
    path: str,
    payload: dict[str, object],
) -> None:
    response = client.request(method, path, json=payload)
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] in {"TASK_NOT_FOUND", "REPOSITORY_NOT_FOUND"}
