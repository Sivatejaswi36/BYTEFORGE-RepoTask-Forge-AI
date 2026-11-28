"""Repository and repository-file Pydantic schemas with security validation."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import Field, HttpUrl, field_validator, model_validator

from app.core.security import sanitize_relative_path, validate_archive_filename
from app.models.common import ForgeBaseModel, SHA256_HEX_RE, utc_now


class RepositorySourceType(str, Enum):
    """Supported repository ingestion sources."""

    ARCHIVE_UPLOAD = "archive_upload"
    GIT_HTTPS = "git_https"


class RepositoryFile(ForgeBaseModel):
    """Represents a validated file entry within an ingested repository snapshot."""

    path: str = Field(..., min_length=1, max_length=512)
    language: str = Field(default="unknown", min_length=1, max_length=64)
    size_bytes: int = Field(..., ge=0, le=50_000_000)
    sha256: str = Field(..., min_length=64, max_length=64)
    line_count: int = Field(default=0, ge=0)
    is_test_file: bool = False
    is_binary: bool = False

    @field_validator("path")
    @classmethod
    def validate_safe_relative_path(cls, value: str) -> str:
        return sanitize_relative_path(value)

    @field_validator("sha256")
    @classmethod
    def validate_sha256(cls, value: str) -> str:
        if not SHA256_HEX_RE.match(value):
            raise ValueError("sha256 must be a 64-character hexadecimal digest.")
        return value.lower()


class Repository(ForgeBaseModel):
    """Canonical representation of an ingested repository snapshot."""

    id: UUID = Field(default_factory=uuid4)
    name: str = Field(..., min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._-]+$")
    source_type: RepositorySourceType
    source_reference: str = Field(..., min_length=1, max_length=512)
    default_branch: str = Field(default="main", min_length=1, max_length=128)
    commit_sha: str | None = Field(default=None, min_length=7, max_length=64)
    total_files: int = Field(..., ge=0, le=50_000)
    total_bytes: int = Field(..., ge=0, le=524_288_000)
    primary_language: str | None = Field(default=None, max_length=64)
    detected_frameworks: list[str] = Field(default_factory=list, max_length=50)
    baseline_verified: bool = False
    baseline_test_status: str = Field(default="not_run", max_length=64)
    baseline_test_count: int = Field(default=0, ge=0)
    baseline_tests: list[str] = Field(default_factory=list)
    hackathon_approved: bool = False
    files: list[RepositoryFile] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_inventory_consistency(self) -> "Repository":
        if self.files and self.total_files < len(self.files):
            raise ValueError("total_files cannot be smaller than the number of enumerated files.")
        seen_paths: set[str] = set()
        for entry in self.files:
            if entry.path in seen_paths:
                raise ValueError(f"Duplicate repository file path detected: {entry.path!r}")
            seen_paths.add(entry.path)
        return self


class RepositoryUploadRequest(ForgeBaseModel):
    """Request contract for uploading/registering a repository snapshot."""

    name: str = Field(..., min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._-]+$")
    source_type: RepositorySourceType
    archive_filename: str | None = Field(default=None, max_length=255)
    archive_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    archive_size_bytes: int | None = Field(default=None, ge=1, le=52_428_800)
    archive_base64: str | None = Field(default=None, min_length=1)
    git_url: HttpUrl | None = None
    git_ref: str = Field(default="main", min_length=1, max_length=128)
    commit_sha: str | None = Field(default=None, min_length=7, max_length=64)
    hackathon_mode: bool = False
    verify_baseline_tests: bool = False

    @field_validator("archive_filename")
    @classmethod
    def validate_archive_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_archive_filename(value)

    @field_validator("archive_sha256")
    @classmethod
    def validate_archive_digest(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not SHA256_HEX_RE.match(value):
            raise ValueError("archive_sha256 must be a 64-character hex digest.")
        return value.lower()

    @model_validator(mode="after")
    def validate_source_fields(self) -> "RepositoryUploadRequest":
        if self.source_type == RepositorySourceType.ARCHIVE_UPLOAD:
            if not self.archive_filename or self.archive_size_bytes is None:
                raise ValueError(
                    "archive_filename and archive_size_bytes are required for archive_upload."
                )
        elif self.source_type == RepositorySourceType.GIT_HTTPS:
            if self.git_url is None:
                raise ValueError("git_url is required for git_https source_type.")
            if self.git_url.scheme != "https":
                raise ValueError("Only https:// git URLs are permitted.")
        return self


class RepositoryUploadResponse(ForgeBaseModel):
    """Response returned once a repository snapshot is accepted."""

    repository: Repository
    accepted_at: datetime = Field(default_factory=utc_now)


class FileTreeNode(ForgeBaseModel):
    """Node in a structured repository file tree."""

    name: str = Field(..., min_length=1, max_length=255)
    path: str = Field(..., min_length=1, max_length=512)
    node_type: str = Field(..., pattern=r"^(directory|file)$")
    size_bytes: int = Field(default=0, ge=0)
    language: str | None = None
    children: list["FileTreeNode"] = Field(default_factory=list)


FileTreeNode.model_rebuild()


class ExcludedFileEntry(ForgeBaseModel):
    """Records a repository file excluded from static indexing and why."""

    path: str = Field(..., min_length=1, max_length=512)
    reason: str = Field(..., pattern=r"^(binary|secret|oversized)$")

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        return sanitize_relative_path(value)


class CodeSymbol(ForgeBaseModel):
    """Static symbol extracted from source code without execution."""

    name: str = Field(..., min_length=1, max_length=255)
    kind: str = Field(..., pattern=r"^(function|async_function|class|method)$")
    file_path: str = Field(..., min_length=1, max_length=512)
    line_number: int = Field(..., ge=1)
    end_line: int | None = Field(default=None, ge=1)
    parent_name: str | None = None
    parameters: list[str] = Field(default_factory=list)

    @field_validator("file_path")
    @classmethod
    def validate_file_path(cls, value: str) -> str:
        return sanitize_relative_path(value)


class FileImport(ForgeBaseModel):
    """Static import edge extracted from a source file."""

    file_path: str = Field(..., min_length=1, max_length=512)
    module: str = Field(..., min_length=1, max_length=255)
    names: list[str] = Field(default_factory=list)
    line_number: int = Field(..., ge=1)

    @field_validator("file_path")
    @classmethod
    def validate_file_path(cls, value: str) -> str:
        return sanitize_relative_path(value)


class FileParseError(ForgeBaseModel):
    """Graceful record of a source file that failed static parsing."""

    file_path: str = Field(..., min_length=1, max_length=512)
    language: str = Field(..., min_length=1, max_length=64)
    error_type: str = Field(..., min_length=1, max_length=120)
    message: str = Field(..., min_length=1, max_length=500)

    @field_validator("file_path")
    @classmethod
    def validate_file_path(cls, value: str) -> str:
        return sanitize_relative_path(value)


class CodeUnderstandingSummary(ForgeBaseModel):
    """Aggregated static code understanding output across analyzed files."""

    analyzed_files: int = Field(..., ge=0)
    symbols: list[CodeSymbol] = Field(default_factory=list)
    imports: list[FileImport] = Field(default_factory=list)
    parse_errors: list[FileParseError] = Field(default_factory=list)
    unsupported_files: list[str] = Field(default_factory=list)


class RepositoryAnalyzeRequest(ForgeBaseModel):
    """Request contract for static structure and code understanding analysis."""

    include_ast_symbols: bool = True
    include_dependency_graph: bool = True
    max_depth: Annotated[int, Field(ge=1, le=25)] = 10


class RepositoryAnalysisResponse(ForgeBaseModel):
    """Structured static analysis output for an ingested repository."""

    repository_id: UUID
    languages_bytes: dict[str, int] = Field(default_factory=dict)
    languages_files: dict[str, int] = Field(default_factory=dict)
    extensions_count: dict[str, int] = Field(default_factory=dict)
    build_systems: list[str] = Field(default_factory=list)
    test_frameworks: list[str] = Field(default_factory=list)
    test_directories: list[str] = Field(default_factory=list)
    readme_files: list[str] = Field(default_factory=list)
    config_files: list[str] = Field(default_factory=list)
    entrypoints: list[str] = Field(default_factory=list)
    excluded_files: list[ExcludedFileEntry] = Field(default_factory=list)
    file_tree: FileTreeNode | None = None
    total_lines: int = Field(default=0, ge=0)
    module_count: int = Field(..., ge=0)
    symbol_count: int = Field(..., ge=0)
    code_understanding: CodeUnderstandingSummary | None = None
    analyzed_at: datetime = Field(default_factory=utc_now)
