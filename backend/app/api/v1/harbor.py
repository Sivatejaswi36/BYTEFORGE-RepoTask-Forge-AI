"""Harbor v0.25.x packaging, ZIP export, agent validation, and hackathon reporting API."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from app.core.config import AppConfig, get_settings
from app.models.common import ErrorResponse, TaskCategory
from app.models.harbor import (
    HackathonReportResponse,
    HarborAgentRunRequest,
    HarborBatchPackageRequest,
    HarborEnvironmentStatus,
    HarborPackageRequest,
    HarborTaskPackage,
    HarborValidationReport,
)
from app.services.harbor_packager import HarborPackagerService
from app.services.harbor_runner import HarborRunnerService
from app.services.storage import LocalRepositoryStorage

router = APIRouter(prefix="/harbor", tags=["Harbor v0.25.x"])


@router.get(
    "/environment",
    response_model=HarborEnvironmentStatus,
    summary="Inspect host Git, Docker, Python >=3.12, and Harbor CLI readiness",
)
async def get_harbor_environment(
    config: AppConfig = Depends(get_settings),
) -> HarborEnvironmentStatus:
    """Report actual host availability of Git, Docker, Python >=3.12, and harbor==0.25.*."""
    return await HarborRunnerService(config).inspect_environment()


@router.post(
    "/packages",
    response_model=HarborTaskPackage,
    status_code=201,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Assemble and validate a Harbor v0.25.x package for one CodingTask",
)
async def create_harbor_package(
    payload: HarborPackageRequest,
    config: AppConfig = Depends(get_settings),
) -> HarborTaskPackage:
    """Create instruction.md, task.toml, environment/Dockerfile, solution/, and tests/ package."""
    return HarborPackagerService(config).package_task(payload)


@router.post(
    "/packages/batch",
    response_model=list[HarborTaskPackage],
    status_code=201,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Assemble Harbor v0.25.x packages for all completed tasks of a repository",
)
async def create_harbor_packages_batch(
    payload: HarborBatchPackageRequest,
    config: AppConfig = Depends(get_settings),
) -> list[HarborTaskPackage]:
    """Assemble Harbor task directories for all packaged tasks in a repository."""
    return HarborPackagerService(config).package_batch(payload)


@router.get(
    "/packages/{repo_id}",
    response_model=list[HarborTaskPackage],
    responses={404: {"model": ErrorResponse}},
    summary="List Harbor task packages created for a repository",
)
async def list_harbor_packages(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> list[HarborTaskPackage]:
    """Return all Harbor v0.25.x packages persisted for the specified repository."""
    return LocalRepositoryStorage(config).list_harbor_packages(repo_id)


@router.get(
    "/package/{package_id}",
    response_model=HarborTaskPackage,
    responses={404: {"model": ErrorResponse}},
    summary="Retrieve a single Harbor task package manifest",
)
async def get_harbor_package(
    package_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> HarborTaskPackage:
    """Return a single HarborTaskPackage by package UUID."""
    return LocalRepositoryStorage(config).find_harbor_package(package_id)


@router.get(
    "/package/{package_id}/download",
    responses={404: {"model": ErrorResponse}},
    summary="Download one Harbor v0.25.x task package as a ZIP archive",
)
async def download_harbor_package_zip(
    package_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> Response:
    """Export one validated Harbor package (<task_slug>/...) as a ZIP archive."""
    package = LocalRepositoryStorage(config).find_harbor_package(package_id)
    zip_bytes = HarborPackagerService(config).export_single_zip(package)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{package.task_slug}.zip"'},
    )


@router.get(
    "/packages/{repo_id}/download",
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Download all Harbor packages for a repository in a single ZIP archive",
)
async def download_harbor_batch_zip(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> Response:
    """Export all Harbor packages belonging to a repository into one ZIP archive."""
    storage = LocalRepositoryStorage(config)
    repo = storage.load_repository(repo_id)
    packages = storage.list_harbor_packages(repo_id)
    zip_bytes = HarborPackagerService(config).export_batch_zip(packages)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{repo.name}-harbor-packages.zip"'},
    )


@router.post(
    "/validate",
    response_model=HarborValidationReport,
    responses={404: {"model": ErrorResponse}},
    summary="Run Harbor v0.25.x nop and oracle agent validation (or report unavailability)",
)
async def validate_harbor_package(
    payload: HarborAgentRunRequest,
    config: AppConfig = Depends(get_settings),
) -> HarborValidationReport:
    """Execute Harbor CLI `nop` (reward=0.0) and `oracle` (reward=1.0) or report honest unavailability."""
    package = LocalRepositoryStorage(config).find_harbor_package(payload.package_id)
    return await HarborRunnerService(config).validate_package(package, payload)


@router.get(
    "/validations/{repo_id}",
    response_model=list[HarborValidationReport],
    responses={404: {"model": ErrorResponse}},
    summary="List Harbor validation reports recorded for a repository",
)
async def list_harbor_validations(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> list[HarborValidationReport]:
    """Return recorded Harbor validation reports for a repository."""
    return LocalRepositoryStorage(config).list_harbor_validations(repo_id)


async def _build_hackathon_report(repo_id: UUID, config: AppConfig) -> HackathonReportResponse:
    storage = LocalRepositoryStorage(config)
    repo = storage.load_repository(repo_id)
    tasks = storage.list_tasks(repo_id)
    packages = storage.list_harbor_packages(repo_id)
    validations = storage.list_harbor_validations(repo_id)
    env_status = await HarborRunnerService(config).inspect_environment()

    feature_only = bool(tasks) and all(t.category != TaskCategory.BUGFIX for t in tasks)
    distinct_titles = {t.title.strip().lower() for t in tasks}
    valid_pkg_count = sum(1 for p in packages if p.validation.is_valid)

    task_summaries = [
        {
            "id": str(t.id),
            "title": t.title,
            "category": t.category.value,
            "difficulty": t.difficulty.value,
            "affected_paths": t.affected_paths,
            "quality_score": t.quality_score.overall_score if t.quality_score else None,
        }
        for t in tasks
    ]
    pkg_summaries = [
        {
            "id": str(p.id),
            "task_id": str(p.task_id),
            "task_slug": p.task_slug,
            "base_commit": p.base_commit,
            "is_valid": p.validation.is_valid,
            "fail_to_pass_count": len(p.fail_to_pass),
            "pass_to_pass_count": len(p.pass_to_pass),
        }
        for p in packages
    ]

    md_lines = [
        f"# BYTEFORGE Hackathon Verification Report — {repo.name}",
        "",
        f"- **Repository ID:** `{repo.id}`",
        f"- **Source Reference:** `{repo.source_reference}`",
        f"- **Pinned Commit (`base_commit`):** `{repo.commit_sha or 'N/A'}`",
        f"- **Hackathon Approved Repo:** `{repo.hackathon_approved}`",
        f"- **Baseline Test Indexing:** `{repo.baseline_test_status}` ({repo.baseline_test_count} tests indexed, docker_verified=`{repo.baseline_verified}`)",
        f"- **Tasks Generated:** {len(tasks)} (distinct titles: {len(distinct_titles)}, non-bugfix compliant: `{feature_only}`)",
        f"- **Harbor v0.25.x Packages:** {len(packages)} total, {valid_pkg_count} structurally valid",
        "",
        "## Host Harbor Execution Readiness",
        f"- **Python Version:** `{env_status.python_version}` (Harbor >=3.12 compatible: `{env_status.harbor_python_compatible}`)",
        f"- **Git Available:** `{env_status.git_available}` ({env_status.git_version or 'N/A'})",
        f"- **Docker Available:** `{env_status.docker_available}` ({env_status.docker_version or 'N/A'})",
        f"- **Harbor CLI Available:** `{env_status.harbor_available}` ({env_status.harbor_version or 'N/A'})",
        f"- **Can Execute `harbor run`:** `{env_status.can_run_harbor}`",
    ]
    if env_status.blocking_reasons:
        md_lines.append("- **Blocking Reasons:**")
        for reason in env_status.blocking_reasons:
            md_lines.append(f"  - {reason}")
    md_lines.extend(["", "## Generated Tasks"])
    for idx, ts in enumerate(task_summaries, start=1):
        md_lines.append(
            f"{idx}. **{ts['title']}** (`{ts['category']}`, `{ts['difficulty']}`, paths: {', '.join(ts['affected_paths'])})"
        )
    md_lines.extend(["", "## Harbor Packages"])
    if not pkg_summaries:
        md_lines.append("_No Harbor packages generated yet._")
    else:
        for ps in pkg_summaries:
            md_lines.append(
                f"- `{ps['task_slug']}` | valid=`{ps['is_valid']}` | fail_to_pass={ps['fail_to_pass_count']} | pass_to_pass={ps['pass_to_pass_count']}"
            )
    md_lines.extend(["", "## Harbor Agent Validation Runs"])
    if not validations:
        md_lines.append("_No Harbor validation runs recorded yet._")
    else:
        for v in validations:
            md_lines.append(f"- Package `{v.package_id}` -> **{v.overall_status.value}**: {v.summary}")

    return HackathonReportResponse(
        repository_id=repo.id,
        repository_name=repo.name,
        repo_url=repo.source_reference,
        base_commit=repo.commit_sha,
        baseline_verified=repo.baseline_verified,
        baseline_test_count=repo.baseline_test_count,
        task_count=len(tasks),
        feature_only_compliant=feature_only,
        distinct_task_count=len(distinct_titles),
        package_count=len(packages),
        valid_package_count=valid_pkg_count,
        harbor_environment=env_status,
        tasks=task_summaries,
        packages=pkg_summaries,
        harbor_validations=validations,
        markdown_report="\n".join(md_lines) + "\n",
    )


@router.get(
    "/report/{repo_id}",
    response_model=HackathonReportResponse,
    responses={404: {"model": ErrorResponse}},
    summary="Compile structured JSON & Markdown Hackathon verification report",
)
async def get_hackathon_report(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> HackathonReportResponse:
    """Return full Hackathon compliance, Harbor package, and execution report."""
    return await _build_hackathon_report(repo_id, config)


@router.get(
    "/report/{repo_id}/markdown",
    responses={404: {"model": ErrorResponse}},
    summary="Download Hackathon verification report as Markdown",
)
async def download_hackathon_report_markdown(
    repo_id: UUID,
    config: AppConfig = Depends(get_settings),
) -> Response:
    """Download Hackathon compliance report as a .md file."""
    report = await _build_hackathon_report(repo_id, config)
    return Response(
        content=report.markdown_report.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{report.repository_name}-hackathon-report.md"'
        },
    )
