"""Module 9: Verification Benchmark and Reporting service."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.core.config import AppConfig
from app.core.errors import ValidationFailedError
from app.core.logging import get_logger
from app.models.common import PhaseStatus
from app.models.testing import (
    BenchmarkReport,
    RegressionReport,
    ReportGenerationRequest,
    ValidationResult,
)
from app.services.interfaces import PipelineService
from app.services.storage import LocalRepositoryStorage

logger = get_logger("benchmark_reporting")


def aggregate_observed_results(
    *,
    repository_id: UUID,
    validations: list[ValidationResult],
    regressions: list[RegressionReport],
) -> BenchmarkReport:
    """Deterministically compile a BenchmarkReport strictly from observed run records."""
    if not validations:
        raise ValidationFailedError(
            "Cannot build a BenchmarkReport without at least one observed ValidationResult.",
            error_code="EMPTY_VALIDATION_RESULTS",
        )

    total = len(validations)
    valid_count = sum(1 for item in validations if item.is_valid_task)
    regression_count = sum(1 for item in regressions if item.regression_detected)

    return BenchmarkReport(
        repository_id=repository_id,
        overall_status="verified" if (valid_count == total and regression_count == 0) else "failed",
        total_tasks_evaluated=total,
        valid_tasks_count=valid_count,
        regressions_detected_count=regression_count,
        pass_rate=round(valid_count / total, 4),
        validation_results=validations,
        regression_reports=regressions,
        validation_result_ids=[item.id for item in validations],
        regression_report_ids=[item.id for item in regressions],
    )


class BenchmarkReportingService(PipelineService):
    """Aggregates verified validation and regression runs into reproducible structured reports."""

    module_id = "benchmark_reporting"
    display_name = "Benchmark & Reporting"
    stage_order = 9
    phase_status = PhaseStatus.IMPLEMENTED

    def __init__(self, config: AppConfig) -> None:
        super().__init__(config)
        self.storage = LocalRepositoryStorage(config)

    async def generate_report(self, request: ReportGenerationRequest) -> BenchmarkReport:
        """Compile and persist a structured verification report strictly from observed records."""
        repo = self.storage.load_repository(request.repository_id)

        validations: list[ValidationResult] = [
            self.storage.load_validation_result(request.repository_id, vid)
            for vid in request.validation_result_ids
        ]
        regressions: list[RegressionReport] = [
            self.storage.load_regression_report(request.repository_id, rid)
            for rid in request.regression_report_ids
        ]

        task_ids: list[UUID] = []
        solution_ids: list[UUID] = []
        if request.task_id is not None:
            task_ids.append(request.task_id)
        if request.solution_id is not None:
            solution_ids.append(request.solution_id)
        for v in validations:
            if v.task_id not in task_ids:
                task_ids.append(v.task_id)
            if v.solution_id not in solution_ids:
                solution_ids.append(v.solution_id)
        for r in regressions:
            if r.task_id not in task_ids:
                task_ids.append(r.task_id)
            if r.solution_id not in solution_ids:
                solution_ids.append(r.solution_id)

        task_details: list[dict[str, Any]] = []
        for tid in task_ids:
            task = self.storage.load_task(request.repository_id, tid)
            task_details.append(
                {
                    "id": str(task.id),
                    "title": task.title,
                    "category": task.category.value,
                    "difficulty": task.difficulty.value,
                    "affected_paths": task.affected_paths,
                    "requirements_count": len(task.requirements),
                    "quality_score": task.quality_score.model_dump(mode="json") if task.quality_score else None,
                }
            )

        solution_summaries: list[dict[str, Any]] = []
        for sid in solution_ids:
            sol = self.storage.load_solution(request.repository_id, sid)
            solution_summaries.append(
                {
                    "id": str(sol.id),
                    "task_id": str(sol.task_id),
                    "summary": sol.summary,
                    "patched_files": [p.path for p in sol.patches],
                    "patch_sha256": sol.patch_sha256,
                    "model_identifier": sol.model_identifier,
                }
            )

        total = len(validations)
        valid_count = sum(1 for v in validations if v.is_valid_task)
        regression_count = sum(1 for r in regressions if r.regression_detected)
        pass_rate = round(valid_count / total, 4) if total > 0 else 0.0

        status_reasons: list[str] = []
        if total == 0:
            overall_status = "incomplete"
            status_reasons.append("No ValidationResult records were provided; independent execution has not completed.")
        else:
            invalid_items = [v for v in validations if not v.is_valid_task]
            if invalid_items:
                for item in invalid_items:
                    status_reasons.append(
                        f"Validation {item.id} failed: {item.failure_reason or 'task validation unsuccessful'}."
                    )
            if regression_count > 0:
                for reg in regressions:
                    if reg.regression_detected:
                        status_reasons.append(
                            f"Regression {reg.id} detected newly failing tests: {reg.newly_failing_tests}."
                        )
            if not regressions:
                status_reasons.append("No RegressionReport records attached; regression status incomplete.")
                overall_status = "incomplete" if not invalid_items else "failed"
            elif invalid_items or regression_count > 0:
                overall_status = "failed"
            else:
                overall_status = "verified"
                status_reasons.append("All executed task validations passed fail-before-fix and pass-after-solution with zero regressions.")

        policy = self.config.sandbox_policy
        security_configuration = {
            "host_execution_blocked": not policy.allow_host_execution,
            "network_disabled": policy.network_disabled,
            "read_only_rootfs": policy.read_only_rootfs,
            "run_as_non_root": policy.run_as_non_root,
            "cpu_limit": policy.cpu_limit,
            "memory_limit": policy.memory_limit,
            "pids_limit": policy.pids_limit,
            "timeout_seconds": policy.timeout_seconds,
        }
        execution_environment = {
            "sandbox_runtime": policy.runtime,
            "sandbox_image": policy.image,
            "runtimes_used": sorted({v.runtime_used for v in validations} | {r.runtime_used for r in regressions}),
        }
        repository_summary = {
            "id": str(repo.id),
            "name": repo.name,
            "primary_language": repo.primary_language,
            "total_files": repo.total_files,
            "total_bytes": repo.total_bytes,
        }

        markdown_text: str | None = None
        if request.format == "markdown":
            markdown_text = self._render_markdown(
                repo_name=repo.name,
                overall_status=overall_status,
                status_reasons=status_reasons,
                total=total,
                valid_count=valid_count,
                regression_count=regression_count,
                pass_rate=pass_rate,
            )

        report = BenchmarkReport(
            repository_id=request.repository_id,
            overall_status=overall_status,
            status_reasons=status_reasons,
            total_tasks_evaluated=total,
            valid_tasks_count=valid_count,
            regressions_detected_count=regression_count,
            pass_rate=pass_rate,
            repository_summary=repository_summary,
            task_details=task_details,
            solution_summaries=solution_summaries,
            validation_results=validations,
            regression_reports=regressions,
            execution_environment=execution_environment,
            security_configuration=security_configuration,
            validation_result_ids=[v.id for v in validations],
            regression_report_ids=[r.id for r in regressions],
            markdown_report=markdown_text,
        )
        self.storage.save_benchmark_report(report)
        logger.info(
            "Generated benchmark report report_id=%s repo_id=%s status=%s pass_rate=%.4f",
            report.id,
            report.repository_id,
            overall_status,
            pass_rate,
        )
        return report

    def _render_markdown(
        self,
        *,
        repo_name: str,
        overall_status: str,
        status_reasons: list[str],
        total: int,
        valid_count: int,
        regression_count: int,
        pass_rate: float,
    ) -> str:
        lines = [
            f"# Verification Report — {repo_name}",
            "",
            f"- **Overall Status:** `{overall_status}`",
            f"- **Tasks Validated:** `{valid_count}/{total}` (`pass_rate={pass_rate:.2%}`)",
            f"- **Regressions Detected:** `{regression_count}`",
            "",
            "## Status Reasons",
        ]
        lines.extend(f"- {reason}" for reason in status_reasons)
        return "\n".join(lines)
