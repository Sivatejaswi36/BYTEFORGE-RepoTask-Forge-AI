"""Unit tests for Phase 2 ingestion, local storage, structure analysis, and static AST parsing."""

from __future__ import annotations

import asyncio
import io
import stat
import zipfile
from pathlib import Path

import pytest

from app.core.config import AppConfig
from app.core.errors import SecurityPolicyError, ValidationFailedError
from app.models.repository import RepositoryAnalyzeRequest
from app.services.repository_ingestion import RepositoryIngestionService
from app.services.structure_analysis import StructureAnalysisService


def _build_zip(entries: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content in entries.items():
            data = content.encode("utf-8") if isinstance(content, str) else content
            zf.writestr(path, data)
    return buf.getvalue()


def test_ingestion_and_analysis_on_realistic_repo(test_config: AppConfig, tmp_path: Path) -> None:
    sentinel = tmp_path / "should_not_exist.txt"
    zip_bytes = _build_zip(
        {
            "README.md": "# Demo Service\n",
            "pyproject.toml": "[project]\nname='demo'\n",
            ".env": "API_SECRET=super-secret-value\n",
            "assets/logo.png": b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR",
            "src/app.py": (
                "import os\n"
                "from pathlib import Path\n\n"
                f"Path({str(sentinel)!r}).write_text('pwned')\n\n"
                "class Greeter:\n"
                "    def hello(self, name: str) -> str:\n"
                "        return f'hi {name}'\n\n"
                "async def fetch_status() -> int:\n"
                "    return 200\n"
            ),
            "src/ui.ts": (
                "import { useState } from 'react';\n"
                "export class Panel {}\n"
                "export function renderPanel(title: string) { return title; }\n"
            ),
            "src/broken.py": "def broken(:\n    pass\n",
            "tests/test_app.py": "def test_ok():\n    assert True\n",
        }
    )

    ingestion = RepositoryIngestionService(test_config)
    upload_resp = asyncio.run(
        ingestion.ingest_zip_bytes(
            name="demo-service",
            filename="demo-service.zip",
            raw_bytes=zip_bytes,
        )
    )
    repo = upload_resp.repository
    assert repo.name == "demo-service"
    assert repo.total_files == 8
    assert repo.primary_language == "python"

    analyzer = StructureAnalysisService(test_config)
    analysis = asyncio.run(
        analyzer.analyze_structure(repo.id, RepositoryAnalyzeRequest(max_depth=5))
    )

    # Host execution guard: top-level file write in src/app.py MUST NEVER execute
    assert not sentinel.exists()

    # Structure detection
    assert "README.md" in analysis.readme_files
    assert "pyproject.toml" in analysis.config_files
    assert "tests" in analysis.test_directories
    assert "pytest" in analysis.test_frameworks
    assert "python-setuptools/pep517" in analysis.build_systems
    assert "python" in analysis.languages_bytes
    assert "typescript" in analysis.languages_bytes
    assert analysis.file_tree is not None
    assert analysis.file_tree.node_type == "directory"

    # Secrets and binary files must be excluded from indexing
    excluded_map = {item.path: item.reason for item in analysis.excluded_files}
    assert excluded_map.get(".env") == "secret"
    assert excluded_map.get("assets/logo.png") == "binary"

    # Code understanding: symbols, imports, and graceful syntax error reporting
    assert analysis.code_understanding is not None
    symbol_names = {s.name for s in analysis.code_understanding.symbols}
    assert {"Greeter", "hello", "fetch_status", "Panel", "renderPanel", "test_ok"}.issubset(
        symbol_names
    )
    import_modules = {imp.module for imp in analysis.code_understanding.imports}
    assert {"os", "pathlib", "react"}.issubset(import_modules)
    assert len(analysis.code_understanding.parse_errors) == 1
    assert analysis.code_understanding.parse_errors[0].file_path == "src/broken.py"


def test_ingestion_rejects_corrupt_empty_and_unsupported_zips(test_config: AppConfig) -> None:
    service = RepositoryIngestionService(test_config)

    with pytest.raises(SecurityPolicyError, match="Only .zip"):
        asyncio.run(
            service.ingest_zip_bytes(name="bad-ext", filename="repo.tar.gz", raw_bytes=b"abc")
        )

    with pytest.raises(ValidationFailedError, match="not a valid ZIP"):
        asyncio.run(
            service.ingest_zip_bytes(name="corrupt", filename="corrupt.zip", raw_bytes=b"not-a-zip")
        )

    empty_zip = _build_zip({})
    with pytest.raises(ValidationFailedError, match="empty repository"):
        asyncio.run(
            service.ingest_zip_bytes(name="empty", filename="empty.zip", raw_bytes=empty_zip)
        )


def test_ingestion_rejects_zip_path_traversal_and_symlinks(test_config: AppConfig) -> None:
    service = RepositoryIngestionService(test_config)

    traversal_zip = _build_zip({"../../etc/passwd": "root:x:0:0"})
    with pytest.raises(SecurityPolicyError):
        asyncio.run(
            service.ingest_zip_bytes(name="trav", filename="trav.zip", raw_bytes=traversal_zip)
        )

    # Craft a ZIP containing a Unix symlink entry
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w") as zf:
        info = zipfile.ZipInfo("evil_link")
        info.create_system = 3  # Unix
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")

    with pytest.raises(SecurityPolicyError, match="Symbolic links"):
        asyncio.run(
            service.ingest_zip_bytes(name="symlink", filename="symlink.zip", raw_bytes=buf.getvalue())
        )


def test_ingestion_rejects_oversized_single_file_inside_zip(test_config: AppConfig) -> None:
    service = RepositoryIngestionService(test_config)
    oversized_content = b"A" * (test_config.max_single_file_bytes + 1024)
    big_zip = _build_zip({"src/huge.txt": oversized_content})
    with pytest.raises(SecurityPolicyError, match="max_single_file_bytes"):
        asyncio.run(
            service.ingest_zip_bytes(name="oversized", filename="oversized.zip", raw_bytes=big_zip)
        )
