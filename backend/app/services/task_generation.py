"""Module 4: AI Task Generation service grounded in Phase 2 repository analysis."""

from __future__ import annotations

from pydantic import Field

from app.core.config import AppConfig
from app.core.errors import AIProviderResponseError
from app.core.logging import get_logger
from app.core.security import sanitize_relative_path
from app.models.common import ForgeBaseModel, PhaseStatus, TaskCategory, TaskDifficulty
from app.models.repository import RepositoryAnalyzeRequest
from app.models.task import (
    CodingTask,
    TaskGenerationRequest,
    TaskGenerationResponse,
    TaskRequirement,
)
from app.services.context_builder import RepositoryContextBuilder
from app.services.interfaces import LLMProviderProtocol, PipelineService
from app.services.llm_provider import build_llm_provider, generate_validated_model
from app.services.storage import LocalRepositoryStorage
from app.services.structure_analysis import StructureAnalysisService
from app.services.task_quality import TaskQualityEvaluator

logger = get_logger("task_generation")


class _LLMTaskDraft(ForgeBaseModel):
    title: str = Field(..., min_length=5, max_length=200)
    problem_statement: str = Field(..., min_length=20, max_length=10_000)
    rationale: str = Field(..., min_length=10, max_length=3000)
    category: TaskCategory
    difficulty: TaskDifficulty
    requirements: list[TaskRequirement] = Field(..., min_length=1, max_length=30)
    affected_paths: list[str] = Field(..., min_length=1, max_length=100)
    constraints: list[str] = Field(default_factory=list, max_length=30)
    estimated_minutes: int = Field(default=30, ge=5, le=480)


class _LLMTaskBatchPayload(ForgeBaseModel):
    tasks: list[_LLMTaskDraft] = Field(..., min_length=1, max_length=20)


class TaskGenerationService(PipelineService):
    """Synthesizes grounded CodingTask specifications from repository analysis and code context."""

    module_id = "task_generation"
    display_name = "AI Task Generation"
    stage_order = 4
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
        self.quality_evaluator = TaskQualityEvaluator()

    async def generate_tasks(self, request: TaskGenerationRequest) -> TaskGenerationResponse:
        """Generate grounded, deduplicated, quality-scored CodingTasks via the configured LLM."""
        provider = self._llm_provider or build_llm_provider(self.config)
        repository = self.storage.load_repository(request.repository_id)

        try:
            analysis = self.storage.load_analysis(request.repository_id)
        except Exception:
            analysis = await self.structure_analysis.analyze_structure(
                request.repository_id,
                RepositoryAnalyzeRequest(include_ast_symbols=True, include_dependency_graph=True),
            )

        existing_tasks = self.storage.list_tasks(request.repository_id)
        existing_titles = {t.title.strip().lower() for t in existing_tasks}

        repo_context = self.context_builder.build_prompt_context(
            repository=repository,
            analysis=analysis,
            workspace_root=self.storage.workspace_dir(request.repository_id),
            priority_paths=request.focus_paths,
        )

        hackathon_instructions = ""
        if request.hackathon_mode:
            hackathon_instructions = (
                "\nHACKATHON TRACK 1 MANDATORY RULES:\n"
                "- Generate EXACTLY 5 substantively distinct feature tasks (category MUST be \"feature\").\n"
                "- NEVER generate bugfix tasks or cosmetic doc/formatting/trivial refactor tasks.\n"
                "- Each of the 5 tasks MUST target a distinct capability/module area with zero duplicate intent.\n"
                "- Every task must propose a net-new feature or behavioral enhancement not already present in the repo.\n"
                "- Every task must be verifiable via isolated pytest tests (fail on baseline, pass after solution).\n"
            )

        system_prompt = (
            "You are a senior software architect creating realistic, repository-grounded engineering tasks. "
            "Every task MUST reference real file paths and symbols from the provided repository context. "
            "Include clear requirements (REQ-1, REQ-2, ...), testable acceptance criteria, constraints, "
            "and a rationale explaining why the improvement matters. Never invent unrelated files or duplicate existing tasks."
        )
        user_prompt = (
            f"Generate {request.target_count} distinct coding task(s) for this repository.\n"
            f"Hackathon Mode (strict 5 feature tasks): {request.hackathon_mode}\n"
            f"{hackathon_instructions}"
            f"Allowed difficulties (if non-empty): {[d.value for d in request.difficulty_filter]}\n"
            f"Allowed categories (if non-empty): {[c.value for c in request.category_filter]}\n"
            f"Focus paths (if non-empty): {request.focus_paths}\n"
            f"Existing task titles to avoid duplicating: {sorted(existing_titles)}\n\n"
            "Return JSON matching schema: {\"tasks\": [{\"title\", \"problem_statement\", \"rationale\", "
            "\"category\", \"difficulty\", \"requirements\": [{\"id\": \"REQ-1\", \"title\", \"description\", "
            "\"acceptance_criteria\": [...], \"target_files\": [...]}], \"affected_paths\": [...], "
            "\"constraints\": [...], \"estimated_minutes\": int}]}.\n\n"
            f"Repository Context:\n{repo_context}"
        )

        payload = await generate_validated_model(
            provider,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=_LLMTaskBatchPayload,
        )

        repo_file_set = {f.path for f in repository.files if not f.is_binary}
        generated: list[CodingTask] = []
        seen_titles = set(existing_titles)
        accepted_token_sets: list[set[str]] = []
        accepted_primary_paths: list[frozenset[str]] = []

        for draft in payload.tasks:
            norm_title = draft.title.strip().lower()
            if norm_title in seen_titles:
                logger.info("Skipping duplicate generated task title=%r", draft.title)
                continue

            if request.hackathon_mode and draft.category == TaskCategory.BUGFIX:
                logger.info("Rejecting bugfix task in hackathon_mode title=%r", draft.title)
                continue

            clean_affected = [sanitize_relative_path(p) for p in draft.affected_paths]
            grounded_paths = [p for p in clean_affected if p in repo_file_set]
            if not grounded_paths:
                raise AIProviderResponseError(
                    f"Generated task {draft.title!r} is unrelated to repository files ({clean_affected}).",
                    error_code="AI_UNGROUNDED_TASK",
                    details={"affected_paths": clean_affected},
                )

            if request.difficulty_filter and draft.difficulty not in request.difficulty_filter:
                continue
            if request.category_filter and draft.category not in request.category_filter:
                continue

            if request.hackathon_mode:
                tokens = {
                    tok
                    for tok in f"{draft.title} {draft.problem_statement}".lower().split()
                    if len(tok) > 3
                }
                is_too_similar = any(
                    len(tokens & prev) / max(1, len(tokens | prev)) >= 0.65
                    for prev in accepted_token_sets
                )
                affected_key = frozenset(clean_affected)
                if is_too_similar or (
                    len(repo_file_set) >= 5 and affected_key in accepted_primary_paths
                ):
                    logger.info(
                        "Skipping overlapping task in hackathon_mode title=%r paths=%s",
                        draft.title,
                        clean_affected,
                    )
                    continue
                accepted_token_sets.append(tokens)
                accepted_primary_paths.append(affected_key)

            task = CodingTask(
                repository_id=repository.id,
                title=draft.title,
                problem_statement=draft.problem_statement,
                rationale=draft.rationale,
                category=draft.category,
                difficulty=draft.difficulty,
                requirements=draft.requirements,
                affected_paths=clean_affected,
                constraints=draft.constraints,
                base_commit_sha=repository.commit_sha,
                estimated_minutes=draft.estimated_minutes,
            )
            task.quality_score = self.quality_evaluator.evaluate(
                task=task,
                repository=repository,
                analysis=analysis,
            )
            seen_titles.add(norm_title)
            generated.append(task)
            if len(generated) >= request.target_count:
                break

        if request.hackathon_mode and len(generated) != 5:
            raise AIProviderResponseError(
                (
                    f"Hackathon mode requires 5 distinct non-bugfix tasks, "
                    f"but only {len(generated)} valid task(s) passed verification."
                ),
                error_code="HACKATHON_TASK_COUNT_NOT_MET",
                details={"valid_count": len(generated), "required_count": 5},
            )

        if not generated:
            raise AIProviderResponseError(
                "Model produced no unique tasks matching the repository and request filters.",
                error_code="AI_NO_VALID_TASKS_PRODUCED",
            )

        for task in generated:
            self.storage.save_task(task)

        logger.info(
            "Generated %d coding task(s) for repo_id=%s via model=%s",
            len(generated),
            repository.id,
            provider.model_identifier,
        )
        return TaskGenerationResponse(
            repository_id=repository.id,
            tasks=generated,
            model_identifier=provider.model_identifier,
        )
