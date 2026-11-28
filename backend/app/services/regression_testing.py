"""Module 8: Isolated Container Regression Testing service."""

from __future__ import annotations

from app.core.config import AppConfig
from app.core.errors import SecurityPolicyError, ValidationFailedError
from app.core.logging import get_logger
from app.models.common import ExecutionStatus, PhaseStatus
from app.models.testing import RegressionReport, RegressionRunRequest
from app.services.container_sandbox import (
    ContainerExecutorProtocol,
    DockerContainerExecutor,
    SandboxCommandSpec,
)
from app.services.execution_helpers import IsolatedWorkspaceManager, parse_container_test_output
from app.services.interfaces import PipelineService
from app.services.runtime_registry import RuntimeRegistry
from app.services.storage import LocalRepositoryStorage

logger = get_logger("regression_testing")


class RegressionTestingService(PipelineService):
    """Runs existing repository test suites before and after patch in isolated containers."""

    module_id = "regression_testing"
    display_name = "Regression Testing"
    stage_order = 8
    phase_status = PhaseStatus.IMPLEMENTED

    def __init__(
        self,
        config: AppConfig,
        *,
        executor: ContainerExecutorProtocol | None = None,
    ) -> None:
        super().__init__(config)
        self.executor: ContainerExecutorProtocol = executor or DockerContainerExecutor(config.sandbox_policy)
        self.storage = LocalRepositoryStorage(config)
        self.workspace_manager = IsolatedWorkspaceManager()
        self.runtime_registry = RuntimeRegistry(default_python_image=config.sandbox_policy.image)

    async def run_regression(self, request: RegressionRunRequest) -> RegressionReport:
        """Compare existing repository tests before and after applying ReferenceSolution."""
        if not self.executor.policy.network_disabled or self.executor.policy.allow_host_execution:
            raise SecurityPolicyError(
                "Regression testing requires network-disabled isolated container execution.",
                error_code="SANDBOX_POLICY_VIOLATION",
            )

        repository = self.storage.load_repository(request.repository_id)
        task = self.storage.load_task(request.repository_id, request.task_id)
        solution = self.storage.load_solution(request.repository_id, request.solution_id)

        if solution.task_id != task.id:
            raise ValidationFailedError(
                "ReferenceSolution does not belong to the specified CodingTask.",
                error_code="ARTIFACT_TASK_MISMATCH",
            )

        runtime_spec, framework = self.runtime_registry.resolve(
            primary_language=repository.primary_language,
        )

        existing_test_paths = sorted(
            f.path for f in repository.files if f.is_test_file and not f.is_binary
        )
        if not existing_test_paths:
            raise ValidationFailedError(
                "Repository contains no existing test files to execute for regression testing.",
                error_code="NO_EXISTING_TESTS",
            )

        command = runtime_spec.build_test_command(
            framework=framework,
            test_paths=existing_test_paths,
        )

        source_ws = self.storage.workspace_dir(request.repository_id)
        timeout = min(request.timeout_seconds, self.executor.policy.timeout_seconds)

        # 1. Baseline run on unmodified repository copy
        with self.workspace_manager.stage_execution_copy(
            source_workspace=source_ws,
            patches=None,
        ) as base_ws:
            base_exec = await self.executor.execute(
                SandboxCommandSpec(
                    workspace_path=str(base_ws),
                    command=command,
                    timeout_seconds=timeout,
                    image_override=runtime_spec.default_image,
                )
            )
        base_metrics, base_cases = parse_container_test_output(base_exec)

        # 2. Post-patch run on temporary patched copy
        with self.workspace_manager.stage_execution_copy(
            source_workspace=source_ws,
            patches=solution.patches,
        ) as patched_ws:
            post_exec = await self.executor.execute(
                SandboxCommandSpec(
                    workspace_path=str(patched_ws),
                    command=command,
                    timeout_seconds=timeout,
                    image_override=runtime_spec.default_image,
                )
            )
        post_metrics, post_cases = parse_container_test_output(post_exec)

        base_status_map = {c.name: c.status for c in base_cases}
        post_status_map = {c.name: c.status for c in post_cases}
        failing_states = {ExecutionStatus.FAILED, ExecutionStatus.ERRORED, ExecutionStatus.TIMED_OUT}

        newly_failing: list[str] = []
        pre_existing_failures: list[str] = []
        newly_passing: list[str] = []

        for name, post_state in sorted(post_status_map.items()):
            base_state = base_status_map.get(name)
            if post_state in failing_states:
                if base_state in failing_states:
                    pre_existing_failures.append(name)
                else:
                    newly_failing.append(name)
            elif post_state == ExecutionStatus.PASSED and base_state in failing_states:
                newly_passing.append(name)

        # Also catch coarse regression if suite had no per-case lines parsed
        coarse_regression = (
            base_exec.status == ExecutionStatus.PASSED
            and post_exec.status != ExecutionStatus.PASSED
        )
        if coarse_regression and not newly_failing:
            newly_failing.append(f"<suite_exit_code:{post_exec.exit_code}>")

        regression_detected = bool(newly_failing) or (post_metrics.failed > base_metrics.failed and not pre_existing_failures)

        report = RegressionReport(
            repository_id=request.repository_id,
            task_id=task.id,
            solution_id=solution.id,
            runtime_used=runtime_spec.runtime_id,
            sandbox_image=post_exec.image_used,
            baseline_status=base_exec.status,
            baseline_exit_code=base_exec.exit_code,
            baseline_metrics=base_metrics,
            post_patch_status=post_exec.status,
            post_patch_exit_code=post_exec.exit_code,
            post_patch_metrics=post_metrics,
            newly_failing_tests=newly_failing,
            pre_existing_failures=pre_existing_failures,
            newly_passing_tests=newly_passing,
            regression_detected=regression_detected,
        )
        self.storage.save_regression_report(report)
        logger.info(
            "Regression check repo_id=%s task_id=%s detected=%s newly_failing=%d pre_existing=%d",
            request.repository_id,
            task.id,
            regression_detected,
            len(newly_failing),
            len(pre_existing_failures),
        )
        return report
