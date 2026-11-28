"""API integration tests for Phase 2 repository upload, summary, and static analysis endpoints."""

from __future__ import annotations

import base64
import io
import zipfile
from uuid import uuid4

from fastapi.testclient import TestClient


def _make_zip_bytes(entries: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content in entries.items():
            data = content.encode("utf-8") if isinstance(content, str) else content
            zf.writestr(path, data)
    return buf.getvalue()


def test_multipart_upload_summary_and_analysis_end_to_end(client: TestClient) -> None:
    zip_bytes = _make_zip_bytes(
        {
            "README.md": "# Calculator Repo\n",
            "requirements.txt": "pytest>=8.0\n",
            "calc/ops.py": (
                "def add(a: int, b: int) -> int:\n"
                "    return a + b\n"
            ),
            "calc/bad.py": "def incomplete(:\n",
            "tests/test_ops.py": (
                "from calc.ops import add\n\n"
                "def test_add():\n"
                "    assert add(1, 2) == 3\n"
            ),
            ".env": "SECRET_TOKEN=do-not-leak\n",
        }
    )

    upload_resp = client.post(
        "/api/v1/repositories/upload",
        data={"name": "calc-repo"},
        files={"file": ("calc-repo.zip", zip_bytes, "application/zip")},
    )
    assert upload_resp.status_code == 201
    repo = upload_resp.json()["repository"]
    repo_id = repo["id"]
    assert repo["name"] == "calc-repo"
    assert repo["total_files"] == 6

    # List & get summary endpoints
    list_resp = client.get("/api/v1/repositories")
    assert list_resp.status_code == 200
    assert any(item["id"] == repo_id for item in list_resp.json())

    get_resp = client.get(f"/api/v1/repositories/{repo_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == repo_id

    # Analysis endpoint
    analyze_resp = client.post(
        f"/api/v1/repositories/{repo_id}/analyze",
        json={"include_ast_symbols": True, "include_dependency_graph": True, "max_depth": 6},
    )
    assert analyze_resp.status_code == 200
    analysis = analyze_resp.json()
    assert analysis["repository_id"] == repo_id
    assert "README.md" in analysis["readme_files"]
    assert "requirements.txt" in analysis["config_files"]
    assert "tests" in analysis["test_directories"]
    assert "pytest" in analysis["test_frameworks"]
    assert any(e["path"] == ".env" and e["reason"] == "secret" for e in analysis["excluded_files"])
    assert "do-not-leak" not in analyze_resp.text

    symbol_names = {s["name"] for s in analysis["code_understanding"]["symbols"]}
    assert {"add", "test_add"}.issubset(symbol_names)
    assert len(analysis["code_understanding"]["parse_errors"]) == 1

    # Cached analysis GET endpoint
    cached_resp = client.get(f"/api/v1/repositories/{repo_id}/analysis")
    assert cached_resp.status_code == 200
    assert cached_resp.json()["repository_id"] == repo_id


def test_json_base64_and_raw_zip_upload_modes(client: TestClient) -> None:
    zip_bytes = _make_zip_bytes({"main.py": "print('ok')\n"})

    # JSON base64 mode
    b64 = base64.b64encode(zip_bytes).decode("ascii")
    json_resp = client.post(
        "/api/v1/repositories/upload",
        json={
            "name": "json-repo",
            "source_type": "archive_upload",
            "archive_filename": "json-repo.zip",
            "archive_size_bytes": len(zip_bytes),
            "archive_base64": b64,
        },
    )
    assert json_resp.status_code == 201
    assert json_resp.json()["repository"]["name"] == "json-repo"

    # Raw application/zip mode
    raw_resp = client.post(
        "/api/v1/repositories/upload?name=raw-repo",
        content=zip_bytes,
        headers={"Content-Type": "application/zip", "X-Archive-Filename": "raw-repo.zip"},
    )
    assert raw_resp.status_code == 201
    assert raw_resp.json()["repository"]["name"] == "raw-repo"


def test_upload_and_analysis_error_cases(client: TestClient) -> None:
    # Missing repository 404
    missing_id = uuid4()
    assert client.get(f"/api/v1/repositories/{missing_id}").status_code == 404
    assert (
        client.post(f"/api/v1/repositories/{missing_id}/analyze", json={}).status_code == 404
    )

    # Unsupported file type (.txt instead of .zip)
    bad_type = client.post(
        "/api/v1/repositories/upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_type.status_code == 400
    assert bad_type.json()["error"]["code"] == "UNSUPPORTED_ARCHIVE_FORMAT"

    # Corrupt ZIP bytes
    corrupt = client.post(
        "/api/v1/repositories/upload",
        files={"file": ("broken.zip", b"not-a-zip-archive", "application/zip")},
    )
    assert corrupt.status_code == 422
    assert corrupt.json()["error"]["code"] == "INVALID_ZIP_ARCHIVE"

    # Empty ZIP archive
    empty_zip = _make_zip_bytes({})
    empty = client.post(
        "/api/v1/repositories/upload",
        files={"file": ("empty.zip", empty_zip, "application/zip")},
    )
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "EMPTY_REPOSITORY"

    # Path traversal inside ZIP
    evil_zip = _make_zip_bytes({"../../evil.py": "x = 1\n"})
    traversal = client.post(
        "/api/v1/repositories/upload",
        files={"file": ("evil.zip", evil_zip, "application/zip")},
    )
    assert traversal.status_code == 400
    assert traversal.json()["error"]["code"] == "PATH_TRAVERSAL_REJECTED"
