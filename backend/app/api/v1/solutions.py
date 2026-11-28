"""Reference solution generation and retrieval API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.v1.tasks import get_llm_provider
from app.core.config import AppConfig, get_settings
from app.models.common import ErrorResponse
from app.models.solution import (
    ReferenceSolution,
    SolutionGenerationRequest,
    SolutionGenerationResponse,
)
from app.services.interfaces import LLMProviderProtocol
from app.services.solution_generation import SolutionGenerationService
from app.services.storage import LocalRepositoryStorage

router = APIRouter(prefix="/solutions", tags=["Solutions"])


@router.post(
    "/generate",
    response_model=SolutionGenerationResponse,
    status_code=201,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
    summary="Generate a reference implementation patch for a coding task",
)
async def generate_solution(
    payload: SolutionGenerationRequest,
    config: AppConfig = Depends(get_settings),
    llm_provider: LLMProviderProtocol = Depends(get_llm_provider),
) -> SolutionGenerationResponse:
    """Generate and separately store a ReferenceSolution without altering uploaded workspace."""
    service = SolutionGenerationService(config, llm_provider=llm_provider)
    return await service.generate_solution(payload)


@router.get(
    "/{repo_id}",
    response_model=list[ReferenceSolution],
    responses={404: {"model": ErrorResponse}},
    summary="List generated reference solutions for a repository",
)
async def list_repository_solutions(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> list[ReferenceSolution]:
    """Return all ReferenceSolutions stored for the specified repository."""
    return LocalRepositoryStorage(config).list_solutions(repo_id)


@router.get(
    "/{repo_id}/{solution_id}",
    response_model=ReferenceSolution,
    responses={404: {"model": ErrorResponse}},
    summary="Get a single generated reference solution",
)
async def get_repository_solution(
    repo_id: UUID,
    solution_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> ReferenceSolution:
    """Return a stored ReferenceSolution by repository ID and solution ID."""
    return LocalRepositoryStorage(config).load_solution(repo_id, solution_id)
