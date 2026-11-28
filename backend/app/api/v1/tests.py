"""Feature test generation and retrieval API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.v1.tasks import get_llm_provider
from app.core.config import AppConfig, get_settings
from app.models.common import ErrorResponse
from app.models.testing import TestGenerationRequest, TestSuite
from app.services.interfaces import LLMProviderProtocol
from app.services.storage import LocalRepositoryStorage
from app.services.test_generation import TestGenerationService

router = APIRouter(prefix="/tests", tags=["Tests"])


@router.post(
    "/generate",
    response_model=TestSuite,
    status_code=201,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
    summary="Generate requirement-linked feature tests for a coding task",
)
async def generate_tests(
    payload: TestGenerationRequest,
    config: AppConfig = Depends(get_settings),
    llm_provider: LLMProviderProtocol = Depends(get_llm_provider),
) -> TestSuite:
    """Generate and statically syntax-validate feature tests without executing code."""
    service = TestGenerationService(config, llm_provider=llm_provider)
    return await service.generate_tests(payload)


@router.get(
    "/{repo_id}",
    response_model=list[TestSuite],
    responses={404: {"model": ErrorResponse}},
    summary="List generated feature test suites for a repository",
)
async def list_test_suites(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> list[TestSuite]:
    """Return all TestSuites stored for the specified repository."""
    return LocalRepositoryStorage(config).list_test_suites(repo_id)


@router.get(
    "/{repo_id}/{suite_id}",
    response_model=TestSuite,
    responses={404: {"model": ErrorResponse}},
    summary="Get a generated feature test suite",
)
async def get_test_suite(
    repo_id: UUID,
    suite_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> TestSuite:
    """Return a generated TestSuite by repository ID and suite ID."""
    return LocalRepositoryStorage(config).load_test_suite(repo_id, suite_id)
