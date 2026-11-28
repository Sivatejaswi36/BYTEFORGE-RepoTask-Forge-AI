"""Benchmark and reporting API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.config import AppConfig, get_settings
from app.models.common import ErrorResponse
from app.models.testing import BenchmarkReport, ReportGenerationRequest
from app.services.benchmark_reporting import BenchmarkReportingService
from app.services.storage import LocalRepositoryStorage

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.post(
    "/generate",
    response_model=BenchmarkReport,
    status_code=201,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Generate benchmark report from observed validation and regression records",
)
async def generate_report(
    payload: ReportGenerationRequest,
    config: AppConfig = Depends(get_settings),
) -> BenchmarkReport:
    """Compile and persist a structured report strictly from observed runs."""
    service = BenchmarkReportingService(config)
    return await service.generate_report(payload)


@router.get(
    "/{repo_id}",
    response_model=list[BenchmarkReport],
    responses={404: {"model": ErrorResponse}},
    summary="List persisted verification reports for a repository",
)
async def list_benchmark_reports(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> list[BenchmarkReport]:
    """Return all BenchmarkReport records for the specified repository."""
    return LocalRepositoryStorage(config).list_benchmark_reports(repo_id)


@router.get(
    "/{repo_id}/{report_id}",
    response_model=BenchmarkReport,
    responses={404: {"model": ErrorResponse}},
    summary="Retrieve a persisted benchmark report",
)
async def get_benchmark_report(
    repo_id: UUID,
    report_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> BenchmarkReport:
    """Return a stored BenchmarkReport record."""
    return LocalRepositoryStorage(config).load_benchmark_report(repo_id, report_id)
