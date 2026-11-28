"""Unit tests for LLM provider adapters, context safety, task quality scoring, and test-suite invariants."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import AppConfig
from app.core.errors import (
    AIConfigurationError,
    AIProviderResponseError,
    AIProviderTimeoutError,
)
from app.models.common import ExecutionStatus, TaskCategory, TaskDifficulty, TestFramework
from app.models.repository import Repository, RepositoryAnalysisResponse, RepositoryFile, RepositorySourceType
from app.models.task import CodingTask, TaskRequirement
from app.models.testing import TestCaseSpec, TestSuite
from app.services.context_builder import RepositoryContextBuilder
from app.services.llm_provider import (
    AnthropicProvider,
    GeminiProvider,
    OpenAICompatibleProvider,
    build_llm_provider,
    extract_json_object,
)
from app.services.task_quality import TaskQualityEvaluator


def test_build_llm_provider_requires_valid_config() -> None:
    with pytest.raises(AIConfigurationError, match="No LLM provider"):
        build_llm_provider(AppConfig(llm_provider="unconfigured"))

    with pytest.raises(AIConfigurationError, match="Unsupported LLM_PROVIDER"):
        build_llm_provider(AppConfig(llm_provider="unknown_vendor", llm_model="x", llm_api_key="k"))

    with pytest.raises(AIConfigurationError, match="LLM_MODEL is required"):
        build_llm_provider(AppConfig(llm_provider="openai", llm_model="", llm_api_key="k"))

    with pytest.raises(AIConfigurationError, match="LLM_API_KEY is missing"):
        build_llm_provider(AppConfig(llm_provider="openai", llm_model="gpt-4o", llm_api_key=""))

    provider = build_llm_provider(
        AppConfig(llm_provider="openai", llm_model="gpt-4o-mini", llm_api_key="sk-test")
    )
    assert isinstance(provider, OpenAICompatibleProvider)
    assert provider.model_identifier == "openai:gpt-4o-mini"
    assert isinstance(
        build_llm_provider(AppConfig(llm_provider="anthropic", llm_model="claude-3-5-sonnet", llm_api_key="k")),
        AnthropicProvider,
    )
    assert isinstance(
        build_llm_provider(AppConfig(llm_provider="gemini", llm_model="gemini-2.5-flash", llm_api_key="k")),
        GeminiProvider,
    )


def test_extract_json_object_handles_fences_and_malformed_inputs() -> None:
    parsed = extract_json_object("```json\n{\"tasks\": [1]}\n```")
    assert parsed == {"tasks": [1]}

    with pytest.raises(AIProviderResponseError, match="empty response"):
        extract_json_object("   ")

    with pytest.raises(AIProviderResponseError, match="not valid JSON"):
        extract_json_object("{bad json")

    with pytest.raises(AIProviderResponseError, match="top-level JSON object"):
        extract_json_object("[1, 2, 3]")


def test_http_provider_retries_timeouts_and_error_handling(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = AppConfig(
        llm_provider="openai",
        llm_model="gpt-4o-mini",
        llm_api_key="sk-secret",
        llm_max_retries=1,
        llm_timeout_seconds=1.0,
    )
    provider = OpenAICompatibleProvider(cfg)

    attempts = {"count": 0}

    def retry_then_ok_handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        assert request.headers["Authorization"] == "Bearer sk-secret"
        if attempts["count"] == 1:
            return httpx.Response(503, json={"error": "temporary overload"})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps({"ok": True})}}]},
        )

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: real_async_client(transport=httpx.MockTransport(retry_then_ok_handler), **kwargs),
    )

    result = asyncio.run(
        provider.generate_structured(system_prompt="sys", user_prompt="usr", schema_name="Test")
    )
    assert result == {"ok": True}
    assert attempts["count"] == 2

    # Timeout raises AIProviderTimeoutError
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: real_async_client(transport=httpx.MockTransport(timeout_handler), **kwargs),
    )
    with pytest.raises(AIProviderTimeoutError):
        asyncio.run(
            provider.generate_structured(system_prompt="sys", user_prompt="usr", schema_name="Test")
        )

    # Non-retryable 401 raises AIProviderResponseError
    def auth_fail_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid key"})

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: real_async_client(transport=httpx.MockTransport(auth_fail_handler), **kwargs),
    )
    with pytest.raises(AIProviderResponseError, match="HTTP 401"):
        asyncio.run(
            provider.generate_structured(system_prompt="sys", user_prompt="usr", schema_name="Test")
        )


def test_context_builder_excludes_secrets_and_enforces_size_limit(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / ".env").write_text("AWS_SECRET_ACCESS_KEY=super-secret-value\n", encoding="utf-8")
    (ws / "main.py").write_text("def run():\n    return 'hello'\n" + ("# pad\n" * 400), encoding="utf-8")

    repo = Repository(
        name="ctx-repo",
        source_type=RepositorySourceType.ARCHIVE_UPLOAD,
        source_reference="ctx.zip",
        total_files=2,
        total_bytes=3000,
        primary_language="python",
        files=[
            RepositoryFile(path=".env", language="unknown", size_bytes=40, sha256="a" * 64),
            RepositoryFile(path="main.py", language="python", size_bytes=2500, sha256="b" * 64),
        ],
    )
    analysis = RepositoryAnalysisResponse(
        repository_id=repo.id,
        languages_bytes={"python": 2500},
        entrypoints=["main.py"],
        module_count=1,
        symbol_count=1,
    )
    cfg = AppConfig(llm_max_context_chars=1200)
    context = RepositoryContextBuilder(cfg).build_prompt_context(
        repository=repo,
        analysis=analysis,
        workspace_root=ws,
    )
    assert len(context) <= 1200
    assert "super-secret-value" not in context
    assert "<untrusted_repo_file path=\"main.py\">" in context


def test_task_quality_evaluator_distinguishes_high_and_low_quality_tasks() -> None:
    repo = Repository(
        name="calc",
        source_type=RepositorySourceType.ARCHIVE_UPLOAD,
        source_reference="calc.zip",
        total_files=1,
        total_bytes=100,
        primary_language="python",
        files=[RepositoryFile(path="calc/ops.py", language="python", size_bytes=100, sha256="c" * 64)],
    )
    evaluator = TaskQualityEvaluator()

    strong_task = CodingTask(
        repository_id=repo.id,
        title="Add zero-division guard to calc/ops.py divide helper",
        problem_statement=(
            "The calc/ops.py module lacks explicit error handling when dividing by zero, "
            "which raises an unhandled ZeroDivisionError to API callers."
        ),
        rationale="Prevents unhandled exceptions in calc/ops.py and standardizes domain validation.",
        category=TaskCategory.BUGFIX,
        difficulty=TaskDifficulty.EASY,
        requirements=[
            TaskRequirement(
                id="REQ-1",
                title="Raise ValueError on zero divisor",
                description="Update divide(a, b) in calc/ops.py to raise ValueError when b == 0.",
                acceptance_criteria=[
                    "Calling divide(10, 0) raises ValueError with descriptive message.",
                    "Calling divide(10, 2) returns 5.0 as expected for valid divisors.",
                ],
                target_files=["calc/ops.py"],
            )
        ],
        affected_paths=["calc/ops.py"],
        constraints=["Preserve function signature for divide(a, b)."],
        estimated_minutes=20,
    )
    strong_score = evaluator.evaluate(task=strong_task, repository=repo)
    assert strong_score.passed_threshold is True
    assert strong_score.overall_score >= 0.85

    weak_task = CodingTask(
        repository_id=repo.id,
        title="Improve everything",
        problem_statement="Make things work properly across files.",
        rationale="",
        category=TaskCategory.REFACTOR,
        difficulty=TaskDifficulty.EXPERT,
        requirements=[
            TaskRequirement(
                id="REQ-1",
                title="Do work",
                description="Clean up everything so it can work properly.",
                acceptance_criteria=["Looks nice"],
                target_files=[],
            )
        ],
        affected_paths=["nonexistent/module.py"],
        constraints=[],
        estimated_minutes=10,
    )
    weak_score = evaluator.evaluate(task=weak_task, repository=repo)
    assert weak_score.passed_threshold is False
    assert weak_score.repository_relevance == 0.0
    assert len(weak_score.reasons) >= 4


def test_test_suite_cannot_claim_passed_without_independent_verification() -> None:
    with pytest.raises(ValidationError, match="without independent verification"):
        TestSuite(
            task_id=uuid4(),
            repository_id=uuid4(),
            framework=TestFramework.PYTEST,
            test_files={"tests/test_x.py": "def test_x():\n    assert True\n"},
            test_cases=[
                TestCaseSpec(
                    name="test_x",
                    file_path="tests/test_x.py",
                    target_requirement_id="REQ-1",
                    test_type="positive",
                    description="Verifies happy path.",
                )
            ],
            execution_status=ExecutionStatus.PASSED,
            is_independently_verified=False,
        )
