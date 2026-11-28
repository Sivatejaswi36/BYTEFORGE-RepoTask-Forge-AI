"""Module 5: Reference Solution Generation service."""

from __future__ import annotations

import hashlib

from pydantic import Field

from app.core.config import AppConfig
from app.core.errors import AIProviderResponseError, SecurityPolicyError, ValidationFailedError
from app.core.logging import get_logger
from app.models.common import ForgeBaseModel, PhaseStatus
from app.models.repository import RepositoryAnalyzeRequest
from app.models.solution import (
    FilePatch,
    ReferenceSolution,
    SolutionGenerationRequest,
    SolutionGenerationResponse,
)
from app.services.context_builder import RepositoryContextBuilder
from app.services.file_classifier import is_secret_path
from app.services.interfaces import LLMProviderProtocol, PipelineService
from app.services.llm_provider import build_llm_provider, generate_validated_model
from app.services.storage import LocalRepositoryStorage
from app.services.structure_analysis import StructureAnalysisService

logger = get_logger("solution_generation")


class _LLMSolutionPayload(ForgeBaseModel):
    summary: str = Field(..., min_length=10, max_length=3000)
    explanation: str = Field(..., min_length=10, max_length=6000)
    patches: list[FilePatch] = Field(..., min_length=1, max_length=200)
    addressed_requirement_ids: list[str] = Field(..., min_length=1, max_length=30)


class SolutionGenerationService(PipelineService):
    """Synthesizes candidate ReferenceSolution patches without modifying the original workspace."""

    module_id = "solution_generation"
    display_name = "Reference Solution Generation"
    stage_order = 5
    phase_status = PhaseStatus.IMPLEMENTED

    def __init__(
        self,
        config: AppConfig,
        *,
        llm_provider: LLMProviderProtocol | None = None,
    ) -> None:
        super().__init__(config)
        self._llm_provider = llm_provider
        self.storage = LocalRepositoryStorage(config)
        self.structure_analysis = StructureAnalysisService(config)
        self.context_builder = RepositoryContextBuilder(config)

    async def generate_solution(
        self,
        request: SolutionGenerationRequest,
    ) -> SolutionGenerationResponse:
        """Generate and separately store a ReferenceSolution for an existing CodingTask."""
        provider = self._llm_provider or build_llm_provider(self.config)
        repository = self.storage.load_repository(request.repository_id)
        task = self.storage.load_task(request.repository_id, request.task_id)

        try:
            analysis = self.storage.load_analysis(request.repository_id)
        except Exception:
            analysis = await self.structure_analysis.analyze_structure(
                request.repository_id,
                RepositoryAnalyzeRequest(include_ast_symbols=True, include_dependency_graph=True),
            )

        repo_context = self.context_builder.build_prompt_context(
            repository=repository,
            analysis=analysis,
            workspace_root=self.storage.workspace_dir(request.repository_id),
            priority_paths=task.affected_paths,
        )

        req_summary = [
            {
                "id": r.id,
                "title": r.title,
                "description": r.description,
                "acceptance_criteria": r.acceptance_criteria,
                "target_files": r.target_files,
            }
            for r in task.requirements
        ]

        system_prompt = (
            "You are a senior software engineer implementing a clean, minimal reference solution. "
            "Respect the repository's existing architecture and conventions. Output structured unified diffs "
            "for each changed file. Never target secret files or paths outside the repository."
        )
        user_prompt = (
            f"Coding Task: {task.title}\n"
            f"Problem Statement: {task.problem_statement}\n"
            f"Affected Paths: {task.affected_paths}\n"
            f"Constraints: {task.constraints}\n"
            f"Requirements: {req_summary}\n"
            f"Max files touched: {request.max_files_touched}\n\n"
            "Return JSON matching schema: {\"summary\": str, \"explanation\": str, "
            "\"addressed_requirement_ids\": [\"REQ-...\"], "
            "\"patches\": [{\"path\": str, \"operation\": \"create|modify|delete\", "
            "\"unified_diff\": str, \"lines_added\": int, \"lines_removed\": int}]}.\n\n"
            f"Repository Context:\n{repo_context}"
        )

        payload = await generate_validated_model(
            provider,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=_LLMSolutionPayload,
        )

        if len(payload.patches) > request.max_files_touched:
            raise ValidationFailedError(
                f"Generated solution touches {len(payload.patches)} files, exceeding max_files_touched={request.max_files_touched}.",
                error_code="SOLUTION_EXCEEDS_FILE_LIMIT",
            )

        for patch in payload.patches:
            if is_secret_path(patch.path):
                raise SecurityPolicyError(
                    f"Generated solution attempts to modify protected secret path {patch.path!r}.",
                    error_code="PROTECTED_PATH_FORBIDDEN",
                )

        task_req_ids = {r.id for r in task.requirements}
        if not set(payload.addressed_requirement_ids).intersection(task_req_ids):
            raise AIProviderResponseError(
                "Generated solution does not address any requirement ID defined on the task.",
                error_code="AI_UNALIGNED_SOLUTION",
            )

        canonical_diff = "\n".join(
            f"{p.path}:{p.operation.value}:{p.unified_diff}"
            for p in sorted(payload.patches, key=lambda item: item.path)
        )
        patch_sha256 = hashlib.sha256(canonical_diff.encode("utf-8")).hexdigest()

        solution = ReferenceSolution(
            task_id=task.id,
            repository_id=repository.id,
            summary=payload.summary,
            explanation=payload.explanation if request.include_explanation else "",
            patches=payload.patches,
            addressed_requirement_ids=payload.addressed_requirement_ids,
            patch_sha256=patch_sha256,
            model_identifier=provider.model_identifier,
        )
        self.storage.save_solution(solution)
        logger.info(
            "Generated reference solution solution_id=%s task_id=%s patches=%d",
            solution.id,
            task.id,
            len(solution.patches),
        )
        return SolutionGenerationResponse(solution=solution)
