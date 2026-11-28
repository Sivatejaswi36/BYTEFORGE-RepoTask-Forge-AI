"""API contract and integration tests for Harbor v0.25.x and approved Git endpoints."""

from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient

from app.core.config import AppConfig
from app.main import create_app
from tests.unit.test_harbor_v25 import _seed_harbor_artifacts


def test_health_and_approved_repositories_endpoints(client: TestClient) -> None:
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    body = health.json()
    assert "git_available" in body
    assert "harbor_available" in body
    assert "python_version" in body
    assert "harbor_python_compatible" in body

    approved = client.get("/api/v1/repositories/approved")
    assert approved.status_code == 200
    app_data = approved.json()
    assert "https://github.com/pallets/click" in app_data["approved_repositories"]
    assert app_data["default_click_base_commit"] == "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"

    env_resp = tc_sys = client.get("/api/v1/harbor/environment")
    assert env_resp.status_code == 200
    assert "can_run_harbor" in env_resp.json()

    llm_health = client.get("/api/v1/llm/health")
    assert llm_health.status_code == 200
    assert llm_health.json()["configured"] is False
    assert llm_health.json()["status"] == "unconfigured"


def test_harbor_packaging_zip_download_and_report_endpoints(tmp_path) -> None:
    cfg, repo, task, solution, suite = _seed_harbor_artifacts(tmp_path)
    app = create_app(cfg)
    tc = TestClient(app)

    create_resp = tc.post(
        "/api/v1/harbor/packages",
        json={
            "repository_id": str(repo.id),
            "task_id": str(task.id),
            "solution_id": str(solution.id),
            "test_suite_id": str(suite.id),
        },
    )
    assert create_resp.status_code == 201
    pkg_id = create_resp.json()["id"]

    dl_resp = tc.get(f"/api/v1/harbor/package/{pkg_id}/download")
    assert dl_resp.status_code == 200
    assert dl_resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(dl_resp.content), "r") as zf:
        assert any(name.endswith("/task.toml") for name in zf.namelist())

    batch_dl = tc.get(f"/api/v1/harbor/packages/{repo.id}/download")
    assert batch_dl.status_code == 200

    report_resp = tc.get(f"/api/v1/harbor/report/{repo.id}")
    assert report_resp.status_code == 200
    rep = report_resp.json()
    assert rep["package_count"] == 1
    assert rep["valid_package_count"] == 1
    assert rep["base_commit"] == "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"

    md_resp = tc.get(f"/api/v1/harbor/report/{repo.id}/markdown")
    assert md_resp.status_code == 200
    assert "BYTEFORGE Hackathon Verification Report" in md_resp.text
