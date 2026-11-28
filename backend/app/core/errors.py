"""Structured domain error taxonomy for RepoTask Forge AI."""

from __future__ import annotations

from typing import Any


class ForgeError(Exception):
    """Base exception for all RepoTask Forge AI domain errors."""

    status_code: int = 500
    error_code: str = "FORGE_INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if error_code is not None:
            self.error_code = error_code
        if status_code is not None:
            self.status_code = status_code
        self.details = details or {}


class ValidationFailedError(ForgeError):
    """Raised when input payloads or domain invariants fail validation."""

    status_code = 422
    error_code = "VALIDATION_FAILED"


class SecurityPolicyError(ForgeError):
    """Raised when a security boundary (path traversal, size cap, sandbox policy) is violated."""

    status_code = 400
    error_code = "SECURITY_POLICY_VIOLATION"


class ResourceNotFoundError(ForgeError):
    """Raised when a requested repository, task, solution, or report does not exist."""

    status_code = 404
    error_code = "RESOURCE_NOT_FOUND"


class AIConfigurationError(ForgeError):
    """Raised when an AI operation is invoked without a configured provider, model, or API key."""

    status_code = 503
    error_code = "AI_PROVIDER_NOT_CONFIGURED"


class AIProviderTimeoutError(ForgeError):
    """Raised when an external LLM provider request exceeds its configured timeout."""

    status_code = 504
    error_code = "AI_PROVIDER_TIMEOUT"


class AIProviderResponseError(ForgeError):
    """Raised when an external LLM provider returns an HTTP error, malformed JSON, or invalid schema."""

    status_code = 502
    error_code = "AI_MALFORMED_RESPONSE"


class SandboxUnavailableError(ForgeError):
    """Raised when the isolated container runtime (Docker/OCI) is unavailable."""

    status_code = 503
    error_code = "SANDBOX_RUNTIME_UNAVAILABLE"


class SandboxExecutionError(ForgeError):
    """Raised when container creation or isolated sandbox orchestration fails."""

    status_code = 500
    error_code = "SANDBOX_EXECUTION_FAILED"


class UnsupportedRuntimeError(ForgeError):
    """Raised when a repository's language or test framework has no supported container runtime."""

    status_code = 422
    error_code = "UNSUPPORTED_RUNTIME"


class GitIngestionError(ForgeError):
    """Raised when cloning or checking out an upstream Git repository fails or violates allowlist."""

    status_code = 400
    error_code = "GIT_INGESTION_FAILED"


class HarborUnavailableError(ForgeError):
    """Raised when Harbor v0.25.x CLI, Python >=3.12, or Docker runtime is unavailable."""

    status_code = 503
    error_code = "HARBOR_UNAVAILABLE"


class HarborValidationError(ForgeError):
    """Raised when a Harbor v0.25.x package fails structural or contract validation."""

    status_code = 422
    error_code = "HARBOR_VALIDATION_FAILED"


class NotImplementedServiceError(ForgeError):
    """Raised explicitly by Phase 1 service contracts pending Phase 2+ execution."""

    status_code = 501
    error_code = "PHASE1_NOT_IMPLEMENTED"

    def __init__(
        self,
        service_name: str,
        operation: str,
        *,
        planned_phase: str = "Phase 2+",
        details: dict[str, Any] | None = None,
    ) -> None:
        merged_details: dict[str, Any] = {
            "service": service_name,
            "operation": operation,
            "planned_phase": planned_phase,
        }
        if details:
            merged_details.update(details)
        super().__init__(
            (
                f"Service '{service_name}' operation '{operation}' is defined as an "
                f"architectural contract in Phase 1 and scheduled for {planned_phase}."
            ),
            details=merged_details,
        )
