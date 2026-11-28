"""Regression testing API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.v1.validation import get_container_executor
from app.core.config import AppConfig, get_settings
from app.models.common import ErrorResponse
from app.models.testing import RegressionReport, RegressionRunRequest
from app.services.container_sandbox import ContainerExecutorProtocol
from app.services.regression_testing import RegressionTestingService
from app.services.storage import LocalRepositoryStorage

router = APIRouter(prefix="/regression", tags=["Regression"])


@router.post(
    "/run",
    response_model=RegressionReport,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Run baseline vs post-patch regression suite in isolated container",
)
async def run_regression(
    payload: RegressionRunRequest,
    config: AppConfig = Depends(get_settings),
    executor: ContainerExecutorProtocol = Depends(get_container_executor),
) -> RegressionReport:
    """Execute baseline repository tests before and after patch in isolated containers."""
    service = RegressionTestingService(config, executor=executor)
    return await service.run_regression(payload)


@router.get(
    "/{repo_id}",
    response_model=list[RegressionReport],
    responses={404: {"model": ErrorResponse}},
    summary="List persisted regression reports for a repository",
)
async def list_regression_reports(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> list[RegressionReport]:
    """Return all RegressionReport records for the specified repository."""
    return LocalRepositoryStorage(config).list_regression_reports(repo_id)


@router.get(
    "/{repo_id}/{report_id}",
    response_model=RegressionReport,
    responses={404: {"model": ErrorResponse}},
    summary="Retrieve a persisted regression report",
)
async def get_regression_report(
    repo_id: UUID,
    report_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> RegressionReport:
    """Return a stored RegressionReport record."""
    return LocalRepositoryStorage(config).load_regression_report(repo_id, report_id)
