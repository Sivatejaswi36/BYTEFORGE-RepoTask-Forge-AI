"""System health and Phase 1 capability inspection endpoints."""

import shutil

from fastapi import APIRouter, Depends

from app.core.config import AppConfig, get_settings
from app.models.common import HealthResponse, ServiceCapability
from app.services.interfaces import get_capability_catalog

router = APIRouter(tags=["System"])


@router.get("/health", response_model=HealthResponse, summary="Platform health and redacted config")
async def get_health(config: AppConfig = Depends(get_settings)) -> HealthResponse:
    """Return operational status, current phase, sandbox readiness, and redacted runtime config."""
    docker_ok = shutil.which(config.sandbox_policy.runtime) is not None
    return HealthResponse(
        status="ok",
        phase="Phase 5 - Full-Stack Platform Integration",
        version=config.app_version,
        sandbox_enforced=not config.sandbox_policy.allow_host_execution,
        docker_available=docker_ok,
        configuration=config.safe_summary(),
    )


@router.get(
    "/capabilities",
    response_model=list[ServiceCapability],
    summary="List pipeline service modules and implementation status",
)
async def list_capabilities() -> list[ServiceCapability]:
    """Return authoritative capability matrix for all 9 pipeline modules."""
    return get_capability_catalog()
