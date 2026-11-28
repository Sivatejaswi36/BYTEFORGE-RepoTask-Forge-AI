"""Unit tests for approved HTTPS Git ingestion, baseline test indexing, and Hackathon 5-task rules."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import pytest

from app.core.config import AppConfig
from app.core.errors import AIProviderResponseError, GitIngestionError, ValidationFailedError
from app.models.common import TaskCategory, TaskDifficulty
from app.models.repository import Repository, RepositoryFile, RepositorySourceType
from app.models.task import TaskGenerationRequest
from app.services.repository_ingestion import RepositoryIngestionService
from app.services.storage import LocalRepositoryStorage
from app.services.task_generation import TaskGenerationService


def _create_local_git_repo(repo_dir: Path) -> str:
    """Create a real git repository on disk with source + pytest files and return HEAD 40-char SHA."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / "src").mkdir(exist_ok=True)
    (repo_dir / "tests").mkdir(exist_ok=True)
    (repo_dir / "src" / "cli.py").write_text(
        "def echo(msg: str) -> str:\n    return msg\n",
        encoding="utf-8",
    )
    (repo_dir / "tests" / "test_cli.py").write_text(
        "from src.cli import echo\n\ndef test_echo():\n    assert echo('hi') == 'hi'\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial baseline"], cwd=repo_dir, check=True, capture_output=True)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo_dir, text=True).strip()
    return sha


def test_git_ingestion_rejects_unapproved_repository(tmp_path: Path) -> None:
    cfg = AppConfig(storage_root=str(tmp_path / "storage"))
    service = RepositoryIngestionService(cfg)

    with pytest.raises(GitIngestionError) as exc_info:
        asyncio.run(
            service.ingest_git_repo(
                name="unapproved",
                git_url="https://github.com/evil/unapproved-repo",
                hackathon_mode=True,
            )
        )
    assert exc_info.value.error_code == "UNAPPROVED_HACKATHON_REPOSITORY"


def test_git_ingestion_clones_real_git_repo_checks_commit_and_indexes_baseline_tests(
    tmp_path: Path,
) -> None:
    upstream_repo = tmp_path / "upstream_click"
    expected_sha = _create_local_git_repo(upstream_repo)
    assert len(expected_sha) == 40

    local_uri = upstream_repo.resolve().as_uri()
    cfg = AppConfig(
        storage_root=str(tmp_path / "storage"),
        approved_hackathon_repos=(local_uri,),
    )
    service = RepositoryIngestionService(cfg)

    result = asyncio.run(
        service.ingest_git_repo(
            name="click-local",
            git_url=local_uri,
            commit_sha=expected_sha,
            hackathon_mode=True,
            verify_baseline_tests=False,
        )
    )
    repo = result.repository
    assert repo.commit_sha == expected_sha
    assert repo.hackathon_approved is True
    assert repo.baseline_test_count == 1
    assert repo.baseline_tests == ["tests/test_cli.py::test_echo"]
    assert repo.baseline_test_status == "static_indexed"


def test_git_ingestion_rejects_invalid_commit_sha_format(tmp_path: Path) -> None:
    cfg = AppConfig(storage_root=str(tmp_path / "storage"))
    service = RepositoryIngestionService(cfg)

    with pytest.raises(ValidationFailedError) as exc_info:
        asyncio.run(
            service.ingest_git_repo(
                name="click",
                git_url="https://github.com/pallets/click",
                commit_sha="not-a-40-char-sha",
                hackathon_mode=True,
            )
        )
    assert exc_info.value.error_code == "INVALID_COMMIT_SHA"


class _StubLLMProvider:
    model_identifier = "stub:test-model"

    def __init__(self, payload: dict) -> None:
        self.payload = payload

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
    ) -> dict[str, object]:
        return self.payload


def _seed_five_module_repo(tmp_path: Path) -> tuple[AppConfig, Repository]:
    cfg = AppConfig(storage_root=str(tmp_path / "storage"))
    storage = LocalRepositoryStorage(cfg)
    repo = Repository(
        name="click-mini",
        source_type=RepositorySourceType.GIT_HTTPS,
        source_reference="https://github.com/pallets/click",
        commit_sha="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
        total_files=5,
        total_bytes=500,
        primary_language="python",
        hackathon_approved=True,
        files=[
            RepositoryFile(path=f"src/click/mod_{i}.py", language="python", size_bytes=100, sha256="a" * 64, line_count=10)
            for i in range(1, 6)
        ],
    )
    ws = storage.initialize_workspace(repo.id)
    (ws / "src" / "click").mkdir(parents=True, exist_ok=True)
    for i in range(1, 6):
        (ws / "src" / "click" / f"mod_{i}.py").write_text(f"def fn_{i}():\n    return {i}\n", encoding="utf-8")
    storage.save_repository(repo)
    return cfg, repo


def _draft(idx: int, category: str = "feature") -> dict:
    specs = {
        1: ("Support structured JSON help output formatting", "Add an optional json_help parameter to Command help formatting pipelines so CLI schemas serialize cleanly."),
        2: ("Enable cascading prefix aliases on option groups", "Allow OptionGroup definitions to resolve secondary environment variable prefixes automatically at lookup."),
        3: ("Add bounded cache hints for bash completions", "Expose a deterministic cache_ttl attribute on ShellComplete subclasses for expensive autocompletion lookups."),
        4: ("Provide lazy deferred validation callbacks on parameters", "Support deferred validator chains triggered after all sibling arguments finish parsing in Context."),
        5: ("Expose strict ANSI color profile selection override", "Introduce an explicit color_mode enum overriding automatic terminal capability detection across echo calls."),
    }
    title, problem = specs[idx]
    return {
        "title": title,
        "problem_statement": problem,
        "rationale": f"Provides dedicated behavior in module {idx} without altering unrelated paths.",
        "category": category,
        "difficulty": "medium",
        "requirements": [
            {
                "id": "REQ-1",
                "title": f"Feature {idx} behavior",
                "description": problem,
                "acceptance_criteria": [f"fn_{idx} implements requirement behavior accurately"],
                "target_files": [f"src/click/mod_{idx}.py"],
            }
        ],
        "affected_paths": [f"src/click/mod_{idx}.py"],
        "constraints": ["Preserve backward compatibility."],
        "estimated_minutes": 45,
    }


def test_hackathon_mode_rejects_bugfix_filter_and_enforces_five_features(tmp_path: Path) -> None:
    cfg, repo = _seed_five_module_repo(tmp_path)

    with pytest.raises(ValueError, match="excludes bugfix"):
        TaskGenerationRequest(
            repository_id=repo.id,
            target_count=5,
            category_filter=[TaskCategory.BUGFIX],
            hackathon_mode=True,
        )

    # Reject if LLM sneaks in a bugfix reducing valid count below 5
    bad_payload = {"tasks": [_draft(1, "feature"), _draft(2, "bugfix"), _draft(3), _draft(4), _draft(5)]}
    service_bad = TaskGenerationService(cfg, llm_provider=_StubLLMProvider(bad_payload))
    req = TaskGenerationRequest(
        repository_id=repo.id,
        target_count=5,
        category_filter=[TaskCategory.FEATURE],
        hackathon_mode=True,
    )
    with pytest.raises(AIProviderResponseError) as exc_info:
        asyncio.run(service_bad.generate_tasks(req))
    assert exc_info.value.error_code == "HACKATHON_TASK_COUNT_NOT_MET"

    # Accept 5 distinct feature tasks cleanly
    good_payload = {"tasks": [_draft(i, "feature") for i in range(1, 6)]}
    service_good = TaskGenerationService(cfg, llm_provider=_StubLLMProvider(good_payload))
    res = asyncio.run(service_good.generate_tasks(req))
    assert len(res.tasks) == 5
    assert all(t.category == TaskCategory.FEATURE for t in res.tasks)
