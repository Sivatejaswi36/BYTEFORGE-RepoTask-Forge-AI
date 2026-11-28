"""FastAPI application factory and global exception handling."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.core.config import AppConfig, get_settings
from app.core.errors import ForgeError
from app.core.logging import configure_logging
from app.models.common import ErrorDetail, ErrorResponse


def create_app(config: AppConfig | None = None) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    settings = config or get_settings()
    configure_logging()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Modular engineering platform for repository analysis, coding task synthesis, "
            "reference implementations, feature tests, and container-isolated validation."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
    )

    @application.exception_handler(ForgeError)
    async def handle_forge_error(request: Request, exc: ForgeError) -> JSONResponse:
        body = ErrorResponse(
            error=ErrorDetail(
                code=exc.error_code,
                message=exc.message,
                details=exc.details,
            ),
            request_id=request.headers.get("X-Request-ID"),
        )
        return JSONResponse(status_code=exc.status_code, content=body.model_dump(mode="json"))

    @application.exception_handler(RequestValidationError)
    async def handle_request_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        safe_errors = jsonable_encoder(
            exc.errors(),
            custom_encoder={Exception: lambda err: str(err)},
        )
        body = ErrorResponse(
            error=ErrorDetail(
                code="REQUEST_VALIDATION_ERROR",
                message="Request payload failed schema or security validation.",
                details={"errors": safe_errors},
            ),
            request_id=request.headers.get("X-Request-ID"),
        )
        return JSONResponse(status_code=422, content=body.model_dump(mode="json"))

    application.include_router(api_router)
    if config is not None:
        application.dependency_overrides[get_settings] = lambda: settings
    return application


app = create_app()
