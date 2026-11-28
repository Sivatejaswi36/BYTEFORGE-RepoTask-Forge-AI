"""System health and pipeline capability inspection endpoints."""

from fastapi import APIRouter, Depends

from app.core.config import AppConfig, get_settings
from app.models.common import HealthResponse, ServiceCapability
from app.services.harbor_runner import HarborRunnerService
from app.services.interfaces import get_capability_catalog

router = APIRouter(tags=["System"])


@router.get("/health", response_model=HealthResponse, summary="Platform health and redacted config")
async def get_health(config: AppConfig = Depends(get_settings)) -> HealthResponse:
    """Return operational status, runtime tool readiness, and redacted runtime config."""
    env_status = await HarborRunnerService(config).inspect_environment()
    return HealthResponse(
        status="ok",
        phase="Phase 6 + Innodata Hackathon (Harbor v0.25.x)",
        version=config.app_version,
        sandbox_enforced=not config.sandbox_policy.allow_host_execution,
        docker_available=env_status.docker_available,
        git_available=env_status.git_available,
        harbor_available=env_status.harbor_available,
        harbor_version=env_status.harbor_version,
        python_version=env_status.python_version,
        harbor_python_compatible=env_status.harbor_python_compatible,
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
