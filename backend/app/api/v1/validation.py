"""Independent task validation API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.config import AppConfig, get_settings
from app.models.common import ErrorResponse
from app.models.testing import TaskValidationRequest, ValidationResult
from app.services.container_sandbox import ContainerExecutorProtocol, DockerContainerExecutor
from app.services.storage import LocalRepositoryStorage
from app.services.task_validation import TaskValidationService

router = APIRouter(prefix="/validation", tags=["Validation"])


def get_container_executor(config: AppConfig = Depends(get_settings)) -> ContainerExecutorProtocol:
    """FastAPI dependency returning the hardened DockerContainerExecutor (overridable in tests)."""
    return DockerContainerExecutor(config.sandbox_policy)


@router.post(
    "/run",
    response_model=ValidationResult,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Run isolated container fail-before-fix and pass-after-solution validation",
)
async def run_validation(
    payload: TaskValidationRequest,
    config: AppConfig = Depends(get_settings),
    executor: ContainerExecutorProtocol = Depends(get_container_executor),
) -> ValidationResult:
    """Execute feature tests before and after patching inside isolated containers."""
    service = TaskValidationService(config, executor=executor)
    return await service.validate_task(payload)


@router.get(
    "/{repo_id}",
    response_model=list[ValidationResult],
    responses={404: {"model": ErrorResponse}},
    summary="List persisted task validation results for a repository",
)
async def list_validation_results(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> list[ValidationResult]:
    """Return all ValidationResult records for the specified repository."""
    return LocalRepositoryStorage(config).list_validation_results(repo_id)


@router.get(
    "/{repo_id}/{validation_id}",
    response_model=ValidationResult,
    responses={404: {"model": ErrorResponse}},
    summary="Retrieve a persisted task validation result",
)
async def get_validation_result(
    repo_id: UUID,
    validation_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> ValidationResult:
    """Return a stored ValidationResult record."""
    return LocalRepositoryStorage(config).load_validation_result(repo_id, validation_id)
