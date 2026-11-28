"""Module 7: Independent Task Validation service."""

from __future__ import annotations

from app.core.config import AppConfig
from app.core.errors import SecurityPolicyError, ValidationFailedError
from app.core.logging import get_logger
from app.models.common import ExecutionStatus, PhaseStatus
from app.models.testing import TaskValidationRequest, ValidationResult
from app.services.container_sandbox import (
    ContainerExecutorProtocol,
    DockerContainerExecutor,
    SandboxCommandSpec,
)
from app.services.execution_helpers import IsolatedWorkspaceManager, parse_container_test_output
from app.services.interfaces import PipelineService
from app.services.runtime_registry import RuntimeRegistry
from app.services.storage import LocalRepositoryStorage

logger = get_logger("task_validation")


class TaskValidationService(PipelineService):
    """Validates fail-before-fix and pass-after-solution strictly inside isolated containers."""

    module_id = "task_validation"
    display_name = "Independent Task Validation"
    stage_order = 7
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

    async def validate_task(self, request: TaskValidationRequest) -> ValidationResult:
        """Run fail-before-fix and pass-after-solution checks in ephemeral containers."""
        if not self.executor.policy.network_disabled or self.executor.policy.allow_host_execution:
            raise SecurityPolicyError(
                "Task validation requires network-disabled isolated container execution.",
                error_code="SANDBOX_POLICY_VIOLATION",
            )

        repo_id = request.repository_id or self.storage.find_repository_for_task(request.task_id)
        repository = self.storage.load_repository(repo_id)
        task = self.storage.load_task(repo_id, request.task_id)
        solution = self.storage.load_solution(repo_id, request.solution_id)
        test_suite = self.storage.load_test_suite(repo_id, request.test_suite_id)

        if solution.task_id != task.id or test_suite.task_id != task.id:
            raise ValidationFailedError(
                "Solution and TestSuite must belong to the target CodingTask.",
                error_code="ARTIFACT_TASK_MISMATCH",
            )

        runtime_spec, framework = self.runtime_registry.resolve(
            primary_language=repository.primary_language,
            framework=test_suite.framework,
        )
        command = runtime_spec.build_test_command(
            framework=framework,
            test_paths=sorted(test_suite.test_files.keys()),
        )

        source_ws = self.storage.workspace_dir(repo_id)
        timeout = min(request.timeout_seconds, self.executor.policy.timeout_seconds)

        # 1. Execute generated feature tests against unmodified base repository copy
        with self.workspace_manager.stage_execution_copy(
            source_workspace=source_ws,
            patches=None,
            extra_files=test_suite.test_files,
        ) as base_ws:
            base_exec = await self.executor.execute(
                SandboxCommandSpec(
                    workspace_path=str(base_ws),
                    command=command,
                    timeout_seconds=timeout,
                    image_override=runtime_spec.default_image,
                )
            )
        base_metrics, _ = parse_container_test_output(base_exec)

        # 2. Execute generated feature tests against patched repository copy
        with self.workspace_manager.stage_execution_copy(
            source_workspace=source_ws,
            patches=solution.patches,
            extra_files=test_suite.test_files,
        ) as patched_ws:
            sol_exec = await self.executor.execute(
                SandboxCommandSpec(
                    workspace_path=str(patched_ws),
                    command=command,
                    timeout_seconds=timeout,
                    image_override=runtime_spec.default_image,
                )
            )
        sol_metrics, sol_cases = parse_container_test_output(sol_exec)

        is_valid = (
            base_exec.status == ExecutionStatus.FAILED
            and sol_exec.status == ExecutionStatus.PASSED
            and sol_metrics.failed == 0
            and sol_metrics.errored == 0
        )

        failure_reason: str | None = None
        if not is_valid:
            if sol_exec.status == ExecutionStatus.TIMED_OUT or base_exec.status == ExecutionStatus.TIMED_OUT:
                failure_reason = "Container execution timed out during task validation."
            elif base_exec.status == ExecutionStatus.PASSED:
                failure_reason = "Feature tests already passed on base repository before applying solution."
            elif base_exec.status != ExecutionStatus.FAILED:
                failure_reason = (
                    f"Base repository run ended with status {base_exec.status.value} "
                    f"(exit_code={base_exec.exit_code}) instead of FAILED."
                )
            else:
                failure_reason = (
                    f"Patched repository run ended with status {sol_exec.status.value} "
                    f"(exit_code={sol_exec.exit_code}, failed={sol_metrics.failed}, errored={sol_metrics.errored})."
                )

        result = ValidationResult(
            repository_id=repo_id,
            task_id=task.id,
            solution_id=solution.id,
            test_suite_id=test_suite.id,
            runtime_used=runtime_spec.runtime_id,
            sandbox_image=sol_exec.image_used,
            network_disabled=self.executor.policy.network_disabled,
            base_execution_status=base_exec.status,
            base_exit_code=base_exec.exit_code,
            base_metrics=base_metrics,
            base_stdout=base_exec.stdout[:50_000],
            base_stderr=base_exec.stderr[:50_000],
            solution_execution_status=sol_exec.status,
            solution_exit_code=sol_exec.exit_code,
            solution_metrics=sol_metrics,
            solution_stdout=sol_exec.stdout[:50_000],
            solution_stderr=sol_exec.stderr[:50_000],
            case_results=sol_cases,
            is_valid_task=is_valid,
            failure_reason=failure_reason,
        )
        self.storage.save_validation_result(repo_id, result)

        # Update stored TestSuite strictly based on actual execution outcome
        updated_suite = test_suite.model_copy(
            update={
                "execution_status": sol_exec.status,
                "is_independently_verified": is_valid,
            }
        )
        self.storage.save_test_suite(updated_suite)

        logger.info(
            "Validation completed repo_id=%s task_id=%s is_valid=%s base=%s sol=%s",
            repo_id,
            task.id,
            is_valid,
            base_exec.status.value,
            sol_exec.status.value,
        )
        return result
