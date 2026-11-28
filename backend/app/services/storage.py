"""Local development storage isolated by repository UUID."""

from __future__ import annotations

import shutil
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError

from app.core.config import AppConfig
from app.core.errors import ResourceNotFoundError, SecurityPolicyError
from app.core.logging import get_logger
from app.models.harbor import HarborTaskPackage, HarborValidationReport
from app.models.repository import Repository, RepositoryAnalysisResponse
from app.models.solution import ReferenceSolution
from app.models.task import CodingTask
from app.models.testing import BenchmarkReport, RegressionReport, TestSuite, ValidationResult

logger = get_logger("storage")


class LocalRepositoryStorage:
    """Manages repository-isolated directories and JSON metadata under storage_root."""

    def __init__(self, config: AppConfig) -> None:
        self._base_dir = Path(config.storage_root).resolve() / "repositories"

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def repo_dir(self, repo_id: UUID) -> Path:
        """Return the isolated root directory for a repository UUID."""
        candidate = (self._base_dir / str(repo_id)).resolve()
        if not candidate.is_relative_to(self._base_dir.resolve()):
            raise SecurityPolicyError(
                "Repository storage path escapes storage root.",
                error_code="STORAGE_PATH_ESCAPE",
            )
        return candidate

    def workspace_dir(self, repo_id: UUID) -> Path:
        """Return the directory containing extracted repository files."""
        return self.repo_dir(repo_id) / "workspace"

    def metadata_path(self, repo_id: UUID) -> Path:
        return self.repo_dir(repo_id) / "metadata.json"

    def analysis_path(self, repo_id: UUID) -> Path:
        return self.repo_dir(repo_id) / "analysis.json"

    def initialize_workspace(self, repo_id: UUID) -> Path:
        """Create isolated storage directories for a new repository snapshot."""
        ws = self.workspace_dir(repo_id)
        ws.mkdir(parents=True, exist_ok=True)
        return ws

    def cleanup_repository(self, repo_id: UUID) -> None:
        """Remove a repository directory cleanly (used on failed ingestion)."""
        target = self.repo_dir(repo_id)
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)

    def save_repository(self, repository: Repository) -> None:
        """Persist repository metadata JSON (never contains API keys or secret file contents)."""
        repo_root = self.repo_dir(repository.id)
        repo_root.mkdir(parents=True, exist_ok=True)
        self.metadata_path(repository.id).write_text(
            repository.model_dump_json(indent=2),
            encoding="utf-8",
        )
        logger.info("Saved repository metadata repo_id=%s files=%d", repository.id, repository.total_files)

    def load_repository(self, repo_id: UUID) -> Repository:
        """Load repository metadata by UUID or raise ResourceNotFoundError."""
        path = self.metadata_path(repo_id)
        if not path.is_file():
            raise ResourceNotFoundError(
                f"Repository '{repo_id}' was not found.",
                error_code="REPOSITORY_NOT_FOUND",
                details={"repository_id": str(repo_id)},
            )
        try:
            return Repository.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            raise ResourceNotFoundError(
                f"Stored metadata for repository '{repo_id}' is unreadable.",
                error_code="REPOSITORY_METADATA_CORRUPT",
                details={"repository_id": str(repo_id)},
            ) from exc

    def list_repositories(self) -> list[Repository]:
        """Return all stored repositories sorted by creation timestamp descending."""
        if not self._base_dir.exists():
            return []
        repos: list[Repository] = []
        for entry in self._base_dir.iterdir():
            if not entry.is_dir():
                continue
            meta = entry / "metadata.json"
            if meta.is_file():
                try:
                    repos.append(Repository.model_validate_json(meta.read_text(encoding="utf-8")))
                except ValidationError:
                    logger.warning("Skipping corrupt metadata file at %s", meta)
        repos.sort(key=lambda r: r.created_at, reverse=True)
        return repos

    def save_analysis(self, analysis: RepositoryAnalysisResponse) -> None:
        """Persist static analysis output alongside repository metadata."""
        repo_root = self.repo_dir(analysis.repository_id)
        repo_root.mkdir(parents=True, exist_ok=True)
        self.analysis_path(analysis.repository_id).write_text(
            analysis.model_dump_json(indent=2),
            encoding="utf-8",
        )
        logger.info(
            "Saved repository analysis repo_id=%s modules=%d symbols=%d",
            analysis.repository_id,
            analysis.module_count,
            analysis.symbol_count,
        )

    def load_analysis(self, repo_id: UUID) -> RepositoryAnalysisResponse:
        """Load previously persisted repository analysis or raise ResourceNotFoundError."""
        self.load_repository(repo_id)
        path = self.analysis_path(repo_id)
        if not path.is_file():
            raise ResourceNotFoundError(
                f"Analysis for repository '{repo_id}' has not been run yet.",
                error_code="ANALYSIS_NOT_FOUND",
                details={"repository_id": str(repo_id)},
            )
        return RepositoryAnalysisResponse.model_validate_json(path.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------
    # Phase 3 isolated artifact persistence (never mutates workspace/)
    # ------------------------------------------------------------------

    def _artifact_path(self, repo_id: UUID, bucket: str, item_id: UUID) -> Path:
        repo_root = self.repo_dir(repo_id)
        target = (repo_root / bucket / f"{item_id}.json").resolve()
        if not target.is_relative_to(repo_root.resolve()):
            raise SecurityPolicyError("Artifact storage path escapes repository root.")
        return target

    def save_task(self, task: CodingTask) -> None:
        self.load_repository(task.repository_id)
        path = self._artifact_path(task.repository_id, "tasks", task.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(task.model_dump_json(indent=2), encoding="utf-8")

    def load_task(self, repo_id: UUID, task_id: UUID) -> CodingTask:
        self.load_repository(repo_id)
        path = self._artifact_path(repo_id, "tasks", task_id)
        if not path.is_file():
            raise ResourceNotFoundError(
                f"CodingTask '{task_id}' was not found for repository '{repo_id}'.",
                error_code="TASK_NOT_FOUND",
                details={"repository_id": str(repo_id), "task_id": str(task_id)},
            )
        return CodingTask.model_validate_json(path.read_text(encoding="utf-8"))

    def list_tasks(self, repo_id: UUID) -> list[CodingTask]:
        self.load_repository(repo_id)
        tasks_dir = self.repo_dir(repo_id) / "tasks"
        if not tasks_dir.is_dir():
            return []
        tasks: list[CodingTask] = []
        for entry in sorted(tasks_dir.glob("*.json")):
            tasks.append(CodingTask.model_validate_json(entry.read_text(encoding="utf-8")))
        tasks.sort(key=lambda t: t.created_at, reverse=True)
        return tasks

    def save_solution(self, solution: ReferenceSolution) -> None:
        self.load_repository(solution.repository_id)
        path = self._artifact_path(solution.repository_id, "solutions", solution.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(solution.model_dump_json(indent=2), encoding="utf-8")

    def load_solution(self, repo_id: UUID, solution_id: UUID) -> ReferenceSolution:
        self.load_repository(repo_id)
        path = self._artifact_path(repo_id, "solutions", solution_id)
        if not path.is_file():
            raise ResourceNotFoundError(
                f"ReferenceSolution '{solution_id}' was not found for repository '{repo_id}'.",
                error_code="SOLUTION_NOT_FOUND",
                details={"repository_id": str(repo_id), "solution_id": str(solution_id)},
            )
        return ReferenceSolution.model_validate_json(path.read_text(encoding="utf-8"))

    def list_solutions(self, repo_id: UUID) -> list[ReferenceSolution]:
        self.load_repository(repo_id)
        sol_dir = self.repo_dir(repo_id) / "solutions"
        if not sol_dir.is_dir():
            return []
        solutions = [
            ReferenceSolution.model_validate_json(entry.read_text(encoding="utf-8"))
            for entry in sorted(sol_dir.glob("*.json"))
        ]
        solutions.sort(key=lambda s: s.created_at, reverse=True)
        return solutions

    def save_test_suite(self, suite: TestSuite) -> None:
        self.load_repository(suite.repository_id)
        path = self._artifact_path(suite.repository_id, "test_suites", suite.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(suite.model_dump_json(indent=2), encoding="utf-8")

    def load_test_suite(self, repo_id: UUID, suite_id: UUID) -> TestSuite:
        self.load_repository(repo_id)
        path = self._artifact_path(repo_id, "test_suites", suite_id)
        if not path.is_file():
            raise ResourceNotFoundError(
                f"TestSuite '{suite_id}' was not found for repository '{repo_id}'.",
                error_code="TEST_SUITE_NOT_FOUND",
                details={"repository_id": str(repo_id), "test_suite_id": str(suite_id)},
            )
        return TestSuite.model_validate_json(path.read_text(encoding="utf-8"))

    def list_test_suites(self, repo_id: UUID) -> list[TestSuite]:
        self.load_repository(repo_id)
        suites_dir = self.repo_dir(repo_id) / "test_suites"
        if not suites_dir.is_dir():
            return []
        suites = [
            TestSuite.model_validate_json(entry.read_text(encoding="utf-8"))
            for entry in sorted(suites_dir.glob("*.json"))
        ]
        suites.sort(key=lambda s: s.created_at, reverse=True)
        return suites

    # ------------------------------------------------------------------
    # Phase 4 verification, regression, and report persistence
    # ------------------------------------------------------------------

    def find_repository_for_task(self, task_id: UUID) -> UUID:
        """Locate owning repository_id for a CodingTask UUID across stored repositories."""
        for repo in self.list_repositories():
            if self._artifact_path(repo.id, "tasks", task_id).is_file():
                return repo.id
        raise ResourceNotFoundError(
            f"CodingTask '{task_id}' was not found in any stored repository.",
            error_code="TASK_NOT_FOUND",
            details={"task_id": str(task_id)},
        )

    def save_validation_result(self, repo_id: UUID, result: ValidationResult) -> None:
        self.load_repository(repo_id)
        path = self._artifact_path(repo_id, "validations", result.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(result.model_dump_json(indent=2), encoding="utf-8")

    def load_validation_result(self, repo_id: UUID, validation_id: UUID) -> ValidationResult:
        self.load_repository(repo_id)
        path = self._artifact_path(repo_id, "validations", validation_id)
        if not path.is_file():
            raise ResourceNotFoundError(
                f"ValidationResult '{validation_id}' not found for repository '{repo_id}'.",
                error_code="VALIDATION_RESULT_NOT_FOUND",
                details={"repository_id": str(repo_id), "validation_id": str(validation_id)},
            )
        return ValidationResult.model_validate_json(path.read_text(encoding="utf-8"))

    def save_regression_report(self, report: RegressionReport) -> None:
        self.load_repository(report.repository_id)
        path = self._artifact_path(report.repository_id, "regressions", report.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    def load_regression_report(self, repo_id: UUID, report_id: UUID) -> RegressionReport:
        self.load_repository(repo_id)
        path = self._artifact_path(repo_id, "regressions", report_id)
        if not path.is_file():
            raise ResourceNotFoundError(
                f"RegressionReport '{report_id}' not found for repository '{repo_id}'.",
                error_code="REGRESSION_REPORT_NOT_FOUND",
                details={"repository_id": str(repo_id), "regression_report_id": str(report_id)},
            )
        return RegressionReport.model_validate_json(path.read_text(encoding="utf-8"))

    def save_benchmark_report(self, report: BenchmarkReport) -> None:
        self.load_repository(report.repository_id)
        path = self._artifact_path(report.repository_id, "reports", report.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    def load_benchmark_report(self, repo_id: UUID, report_id: UUID) -> BenchmarkReport:
        self.load_repository(repo_id)
        path = self._artifact_path(repo_id, "reports", report_id)
        if not path.is_file():
            raise ResourceNotFoundError(
                f"BenchmarkReport '{report_id}' not found for repository '{repo_id}'.",
                error_code="BENCHMARK_REPORT_NOT_FOUND",
                details={"repository_id": str(repo_id), "report_id": str(report_id)},
            )
        return BenchmarkReport.model_validate_json(path.read_text(encoding="utf-8"))

    def list_validation_results(self, repo_id: UUID) -> list[ValidationResult]:
        self.load_repository(repo_id)
        val_dir = self.repo_dir(repo_id) / "validations"
        if not val_dir.is_dir():
            return []
        items = [
            ValidationResult.model_validate_json(entry.read_text(encoding="utf-8"))
            for entry in sorted(val_dir.glob("*.json"))
        ]
        items.sort(key=lambda item: item.executed_at, reverse=True)
        return items

    def list_regression_reports(self, repo_id: UUID) -> list[RegressionReport]:
        self.load_repository(repo_id)
        reg_dir = self.repo_dir(repo_id) / "regressions"
        if not reg_dir.is_dir():
            return []
        items = [
            RegressionReport.model_validate_json(entry.read_text(encoding="utf-8"))
            for entry in sorted(reg_dir.glob("*.json"))
        ]
        items.sort(key=lambda item: item.executed_at, reverse=True)
        return items

    def list_benchmark_reports(self, repo_id: UUID) -> list[BenchmarkReport]:
        self.load_repository(repo_id)
        rep_dir = self.repo_dir(repo_id) / "reports"
        if not rep_dir.is_dir():
            return []
        items = [
            BenchmarkReport.model_validate_json(entry.read_text(encoding="utf-8"))
            for entry in sorted(rep_dir.glob("*.json"))
        ]
        items.sort(key=lambda item: item.generated_at, reverse=True)
        return items

    # ------------------------------------------------------------------
    # Harbor v0.25.x package and validation report persistence
    # ------------------------------------------------------------------

    def harbor_root_dir(self, repo_id: UUID) -> Path:
        root = (self.repo_dir(repo_id) / "harbor_packages").resolve()
        if not root.is_relative_to(self.repo_dir(repo_id).resolve()):
            raise SecurityPolicyError("Harbor package root escapes repository root.")
        return root

    def save_harbor_package(self, package: HarborTaskPackage) -> None:
        self.load_repository(package.repository_id)
        path = self._artifact_path(package.repository_id, "harbor_manifests", package.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(package.model_dump_json(indent=2), encoding="utf-8")

    def load_harbor_package(self, repo_id: UUID, package_id: UUID) -> HarborTaskPackage:
        self.load_repository(repo_id)
        path = self._artifact_path(repo_id, "harbor_manifests", package_id)
        if not path.is_file():
            raise ResourceNotFoundError(
                f"HarborTaskPackage '{package_id}' was not found for repository '{repo_id}'.",
                error_code="HARBOR_PACKAGE_NOT_FOUND",
                details={"repository_id": str(repo_id), "package_id": str(package_id)},
            )
        return HarborTaskPackage.model_validate_json(path.read_text(encoding="utf-8"))

    def find_harbor_package(self, package_id: UUID) -> HarborTaskPackage:
        for repo in self.list_repositories():
            if self._artifact_path(repo.id, "harbor_manifests", package_id).is_file():
                return self.load_harbor_package(repo.id, package_id)
        raise ResourceNotFoundError(
            f"HarborTaskPackage '{package_id}' was not found in any repository.",
            error_code="HARBOR_PACKAGE_NOT_FOUND",
            details={"package_id": str(package_id)},
        )

    def list_harbor_packages(self, repo_id: UUID) -> list[HarborTaskPackage]:
        self.load_repository(repo_id)
        manifest_dir = self.repo_dir(repo_id) / "harbor_manifests"
        if not manifest_dir.is_dir():
            return []
        items = [
            HarborTaskPackage.model_validate_json(entry.read_text(encoding="utf-8"))
            for entry in sorted(manifest_dir.glob("*.json"))
        ]
        items.sort(key=lambda item: item.created_at, reverse=True)
        return items

    def save_harbor_validation(self, report: HarborValidationReport) -> None:
        self.load_repository(report.repository_id)
        path = self._artifact_path(report.repository_id, "harbor_validations", report.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    def list_harbor_validations(self, repo_id: UUID) -> list[HarborValidationReport]:
        self.load_repository(repo_id)
        val_dir = self.repo_dir(repo_id) / "harbor_validations"
        if not val_dir.is_dir():
            return []
        items = [
            HarborValidationReport.model_validate_json(entry.read_text(encoding="utf-8"))
            for entry in sorted(val_dir.glob("*.json"))
        ]
        items.sort(key=lambda item: item.executed_at, reverse=True)
        return items
