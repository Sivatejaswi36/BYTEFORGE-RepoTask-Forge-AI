"""AI task generation and task retrieval API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.config import AppConfig, get_settings
from app.models.common import ErrorResponse
from app.models.task import CodingTask, TaskGenerationRequest, TaskGenerationResponse
from app.services.interfaces import LLMProviderProtocol
from app.services.llm_provider import build_llm_provider
from app.services.storage import LocalRepositoryStorage
from app.services.task_generation import TaskGenerationService

router = APIRouter(prefix="/tasks", tags=["Tasks"])


def get_llm_provider(config: AppConfig = Depends(get_settings)) -> LLMProviderProtocol:
    """FastAPI dependency resolving the configured LLM provider (overridable in tests)."""
    return build_llm_provider(config)


@router.post(
    "/generate",
    response_model=TaskGenerationResponse,
    status_code=201,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
    summary="Generate grounded coding tasks for an analyzed repository",
)
async def generate_tasks(
    payload: TaskGenerationRequest,
    config: AppConfig = Depends(get_settings),
    llm_provider: LLMProviderProtocol = Depends(get_llm_provider),
) -> TaskGenerationResponse:
    """Generate and score CodingTasks grounded in repository analysis."""
    service = TaskGenerationService(config, llm_provider=llm_provider)
    return await service.generate_tasks(payload)


@router.get(
    "/{repo_id}",
    response_model=list[CodingTask],
    responses={404: {"model": ErrorResponse}},
    summary="List generated coding tasks for a repository",
)
async def list_repository_tasks(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> list[CodingTask]:
    """Return all CodingTasks stored for the specified repository."""
    return LocalRepositoryStorage(config).list_tasks(repo_id)


@router.get(
    "/{repo_id}/{task_id}",
    response_model=CodingTask,
    responses={404: {"model": ErrorResponse}},
    summary="Get a single generated coding task",
)
async def get_repository_task(
    repo_id: UUID,
    task_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> CodingTask:
    """Return a stored CodingTask by repository ID and task ID."""
    return LocalRepositoryStorage(config).load_task(repo_id, task_id)
