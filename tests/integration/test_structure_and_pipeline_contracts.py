"""Integration tests verifying monorepo structure, OpenAPI contract, and service wiring."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import AppConfig
from app.services import (
    BenchmarkReportingService,
    CodeUnderstandingService,
    RegressionTestingService,
    RepositoryIngestionService,
    SolutionGenerationService,
    StructureAnalysisService,
    TaskGenerationService,
    TaskValidationService,
    TestGenerationService,
    get_capability_catalog,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_required_monorepo_structure_and_docs_exist() -> None:
    expected_paths = [
        REPO_ROOT / "README.md",
        REPO_ROOT / ".gitignore",
        REPO_ROOT / ".env.example",
        REPO_ROOT / "frontend" / "package.json",
        REPO_ROOT / "frontend" / "src" / "App.tsx",
        REPO_ROOT / "backend" / "requirements.txt",
        REPO_ROOT / "backend" / "app" / "main.py",
        REPO_ROOT / "docs" / "architecture.md",
        REPO_ROOT / "docs" / "api-specification.md",
        REPO_ROOT / "docs" / "security-design.md",
        REPO_ROOT / "docs" / "testing-strategy.md",
        REPO_ROOT / "docs" / "roadmap.md",
    ]
    for path in expected_paths:
        assert path.exists(), f"Missing expected foundation file: {path}"


def test_openapi_schema_exposes_all_core_routes(client: TestClient) -> None:
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    paths = resp.json()["paths"]
    required_routes = {
        "/api/v1/health",
        "/api/v1/capabilities",
        "/api/v1/repositories",
        "/api/v1/repositories/upload",
        "/api/v1/repositories/{repo_id}",
        "/api/v1/repositories/{repo_id}/analyze",
        "/api/v1/repositories/{repo_id}/analysis",
        "/api/v1/tasks/generate",
        "/api/v1/tasks/{repo_id}",
        "/api/v1/tasks/{repo_id}/{task_id}",
        "/api/v1/solutions/generate",
        "/api/v1/solutions/{repo_id}",
        "/api/v1/solutions/{repo_id}/{solution_id}",
        "/api/v1/tests/generate",
        "/api/v1/tests/{repo_id}",
        "/api/v1/tests/{repo_id}/{suite_id}",
        "/api/v1/validation/run",
        "/api/v1/validation/{repo_id}",
        "/api/v1/validation/{repo_id}/{validation_id}",
        "/api/v1/regression/run",
        "/api/v1/regression/{repo_id}",
        "/api/v1/regression/{repo_id}/{report_id}",
        "/api/v1/reports/generate",
        "/api/v1/reports/{repo_id}",
        "/api/v1/reports/{repo_id}/{report_id}",
    }
    assert required_routes.issubset(set(paths.keys()))


def test_all_nine_service_classes_align_with_capability_catalog(test_config: AppConfig) -> None:
    services = [
        RepositoryIngestionService(test_config),
        StructureAnalysisService(test_config),
        CodeUnderstandingService(test_config),
        TaskGenerationService(test_config),
        SolutionGenerationService(test_config),
        TestGenerationService(test_config),
        TaskValidationService(test_config),
        RegressionTestingService(test_config),
        BenchmarkReportingService(test_config),
    ]
    catalog = get_capability_catalog()
    assert [s.module_id for s in services] == [c.module_id for c in catalog]
    assert [s.stage_order for s in services] == [c.stage_order for c in catalog]
