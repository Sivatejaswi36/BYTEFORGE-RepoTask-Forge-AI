"""Repository upload, analysis, and summary API endpoints."""

from __future__ import annotations

import json
import os
import re
from email.parser import BytesParser
from email.policy import default as email_default_policy
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import ValidationError

from app.core.config import AppConfig, get_settings
from app.core.errors import SecurityPolicyError, ValidationFailedError
from app.models.common import ErrorResponse
from app.models.repository import (
    Repository,
    RepositoryAnalysisResponse,
    RepositoryAnalyzeRequest,
    RepositoryUploadRequest,
    RepositoryUploadResponse,
)
from app.services.repository_ingestion import RepositoryIngestionService
from app.services.storage import LocalRepositoryStorage
from app.services.structure_analysis import StructureAnalysisService

router = APIRouter(prefix="/repositories", tags=["Repositories"])

_REPO_NAME_SANITIZE_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _derive_repo_name(raw_name: str | None, filename: str) -> str:
    candidate = raw_name.strip() if raw_name and raw_name.strip() else os.path.splitext(os.path.basename(filename))[0]
    cleaned = _REPO_NAME_SANITIZE_RE.sub("-", candidate).strip("-") or "uploaded-repo"
    return cleaned[:120]


def _extract_multipart_zip(
    *,
    content_type: str,
    body: bytes,
    max_body_bytes: int,
) -> tuple[bytes, str, str | None]:
    """Parse multipart/form-data upload using stdlib MIME parser without python-multipart."""
    if len(body) > max_body_bytes + 65_536:
        raise SecurityPolicyError(
            f"Upload body ({len(body)} bytes) exceeds maximum allowed limit.",
            error_code="UPLOAD_SIZE_EXCEEDED",
        )

    mime_bytes = b"Content-Type: " + content_type.encode("latin-1", errors="ignore") + b"\r\n\r\n" + body
    msg = BytesParser(policy=email_default_policy).parsebytes(mime_bytes)
    if not msg.is_multipart():
        raise ValidationFailedError(
            "Malformed multipart/form-data upload payload.",
            error_code="INVALID_MULTIPART_PAYLOAD",
        )

    file_bytes: bytes | None = None
    filename: str | None = None
    repo_name: str | None = None

    for part in msg.iter_parts():
        field_name = part.get_param("name", header="content-disposition")
        if field_name == "file":
            filename = part.get_filename()
            payload = part.get_payload(decode=True)
            file_bytes = payload if isinstance(payload, (bytes, bytearray)) else b""
        elif field_name == "name":
            raw_val = part.get_payload(decode=True)
            if isinstance(raw_val, (bytes, bytearray)):
                repo_name = raw_val.decode("utf-8", errors="replace").strip()

    if file_bytes is None or not filename:
        raise ValidationFailedError(
            "Multipart upload must include a 'file' field with a .zip filename.",
            error_code="MISSING_UPLOAD_FILE",
        )

    return bytes(file_bytes), filename, repo_name


@router.post(
    "/upload",
    response_model=RepositoryUploadResponse,
    status_code=201,
    responses={400: {"model": ErrorResponse}, 422: {"model": ErrorResponse}, 501: {"model": ErrorResponse}},
    summary="Upload a ZIP repository snapshot (multipart, raw application/zip, or JSON base64)",
)
async def upload_repository(
    request: Request,
    name: str | None = Query(default=None, max_length=120),
    config: AppConfig = Depends(get_settings),
) -> RepositoryUploadResponse:
    """Validate and ingest a ZIP repository upload into isolated local storage."""
    service = RepositoryIngestionService(config)
    content_type = request.headers.get("content-type", "")
    lowered_ct = content_type.split(";")[0].strip().lower()
    raw_body = await request.body()

    if lowered_ct == "multipart/form-data":
        zip_bytes, filename, form_name = _extract_multipart_zip(
            content_type=content_type,
            body=raw_body,
            max_body_bytes=config.max_upload_bytes,
        )
        resolved_name = _derive_repo_name(name or form_name, filename)
        return await service.ingest_zip_bytes(
            name=resolved_name,
            filename=filename,
            raw_bytes=zip_bytes,
        )

    if lowered_ct in {"application/zip", "application/x-zip-compressed", "application/octet-stream"}:
        filename = request.headers.get("x-archive-filename", f"{name or 'repository'}.zip")
        resolved_name = _derive_repo_name(name or request.headers.get("x-repository-name"), filename)
        return await service.ingest_zip_bytes(
            name=resolved_name,
            filename=filename,
            raw_bytes=raw_body,
        )

    # Default / application/json contract path
    try:
        parsed_json = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationFailedError(
            "Request body must be valid JSON, multipart/form-data, or application/zip.",
            error_code="INVALID_UPLOAD_PAYLOAD",
        ) from exc

    try:
        payload = RepositoryUploadRequest.model_validate(parsed_json)
    except ValidationError as exc:
        raise ValidationFailedError(
            "Repository upload payload failed schema validation.",
            error_code="REQUEST_VALIDATION_ERROR",
            details={"errors": json.loads(exc.json())},
        ) from exc

    return await service.ingest(payload)


@router.get(
    "/approved",
    summary="List approved Innodata Hackathon repositories and default Click baseline",
)
async def list_approved_repositories(
    config: AppConfig = Depends(get_settings),
) -> dict[str, object]:
    """Return approved upstream Git repositories and verified default baseline commit."""
    return {
        "approved_repositories": list(config.approved_hackathon_repos),
        "default_click_repo_url": config.default_click_repo_url,
        "default_click_base_commit": config.default_click_base_commit,
    }


@router.post(
    "/git",
    response_model=RepositoryUploadResponse,
    status_code=201,
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Clone an approved upstream HTTPS Git repository at a verified baseline commit",
)
async def clone_git_repository(
    payload: RepositoryUploadRequest,
    config: AppConfig = Depends(get_settings),
) -> RepositoryUploadResponse:
    """Validate URL allowlist, clone repository safely, checkout commit_sha, and index files."""
    if payload.source_type != "git_https":
        raise ValidationFailedError(
            "/repositories/git requires source_type='git_https'.",
            error_code="INVALID_GIT_SOURCE_TYPE",
        )
    service = RepositoryIngestionService(config)
    return await service.ingest(payload)


@router.get(
    "",
    response_model=list[Repository],
    summary="List all ingested repositories",
)
async def list_repositories(
    config: AppConfig = Depends(get_settings),
) -> list[Repository]:
    """Return metadata summaries for all repositories in isolated local storage."""
    storage = LocalRepositoryStorage(config)
    return storage.list_repositories()


@router.get(
    "/{repo_id}",
    response_model=Repository,
    responses={404: {"model": ErrorResponse}},
    summary="Get repository summary and file inventory",
)
async def get_repository(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> Repository:
    """Return stored Repository metadata and validated file inventory."""
    storage = LocalRepositoryStorage(config)
    return storage.load_repository(repo_id)


@router.post(
    "/{repo_id}/analyze",
    response_model=RepositoryAnalysisResponse,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Analyze repository structure and static source code AST",
)
async def analyze_repository(
    repo_id: UUID,
    payload: RepositoryAnalyzeRequest,
    config: AppConfig = Depends(get_settings),
) -> RepositoryAnalysisResponse:
    """Run static structure and code understanding analysis on an ingested repository."""
    service = StructureAnalysisService(config)
    return await service.analyze_structure(repo_id, payload)


@router.get(
    "/{repo_id}/analysis",
    response_model=RepositoryAnalysisResponse,
    responses={404: {"model": ErrorResponse}},
    summary="Retrieve cached static analysis for a repository",
)
async def get_repository_analysis(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> RepositoryAnalysisResponse:
    """Return persisted RepositoryAnalysisResponse if analysis has already been run."""
    storage = LocalRepositoryStorage(config)
    return storage.load_analysis(repo_id)
