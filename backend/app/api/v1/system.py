"""System health and pipeline capability inspection endpoints."""

from fastapi import APIRouter, Depends

from app.core.config import AppConfig, get_settings
from app.core.errors import AIConfigurationError, ForgeError
from app.models.common import HealthResponse, ServiceCapability
from app.services.harbor_runner import HarborRunnerService
from app.services.interfaces import get_capability_catalog
from app.services.llm_provider import build_llm_provider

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


@router.get(
    "/llm/health",
    summary="Verify LLM configuration safely without exposing secrets (live ping only if key configured)",
)
async def check_llm_health(config: AppConfig = Depends(get_settings)) -> dict[str, object]:
    """Check whether LLM provider/model/key are configured and optionally verify live connectivity."""
    try:
        provider = build_llm_provider(config)
    except AIConfigurationError as exc:
        return {
            "configured": False,
            "connected": False,
            "provider": config.llm_provider,
            "model": config.llm_model or None,
            "status": "unconfigured",
            "message": exc.message,
        }

    try:
        await provider.generate_structured(
            system_prompt="Reply with JSON {\"status\": \"ok\"}.",
            user_prompt="Health ping.",
            schema_name="LLMHealthPing",
        )
        return {
            "configured": True,
            "connected": True,
            "provider": config.llm_provider,
            "model": config.llm_model,
            "status": "connected",
            "message": f"Connected cleanly via {provider.model_identifier}.",
        }
    except ForgeError as exc:
        return {
            "configured": True,
            "connected": False,
            "provider": config.llm_provider,
            "model": config.llm_model,
            "status": "error",
            "message": exc.message,
        }
