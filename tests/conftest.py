"""Shared Pytest fixtures and path setup."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import AppConfig  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture()
def test_config(tmp_path: Path) -> AppConfig:
    """Return isolated test configuration with tmp_path storage and masked dummy key."""
    return AppConfig(
        app_env="testing",
        storage_root=str(tmp_path / "storage"),
        max_upload_bytes=1_048_576,  # 1 MiB for boundary tests
        max_files_per_repo=100,
        max_single_file_bytes=65_536,
        llm_provider="test-double-unconfigured",
        llm_api_key="sk-test-secret-key-9999",
    )


@pytest.fixture()
def client(test_config: AppConfig) -> TestClient:
    """FastAPI TestClient backed by isolated test_config."""
    app = create_app(config=test_config)
    return TestClient(app)
