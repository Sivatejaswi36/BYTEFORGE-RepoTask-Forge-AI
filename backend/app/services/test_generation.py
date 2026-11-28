"""Module 6: Automated Feature Test Generation service."""

from __future__ import annotations

import ast
from pydantic import Field

from app.core.config import AppConfig
from app.core.errors import AIProviderResponseError, SecurityPolicyError
from app.core.logging import get_logger
from app.models.common import ExecutionStatus, ForgeBaseModel, PhaseStatus, TestFramework
from app.models.repository import RepositoryAnalyzeRequest
from app.models.testing import TestCaseSpec, TestGenerationRequest, TestSuite
from app.services.context_builder import RepositoryContextBuilder
from app.services.file_classifier import is_secret_path
from app.services.interfaces import LLMProviderProtocol, PipelineService
from app.services.llm_provider import build_llm_provider, generate_validated_model
from app.services.storage import LocalRepositoryStorage
from app.services.structure_analysis import StructureAnalysisService

logger = get_logger("test_generation")


class _LLMTestSuitePayload(ForgeBaseModel):
    test_files: dict[str, str] = Field(..., min_length=1)
    test_cases: list[TestCaseSpec] = Field(..., min_length=1, max_length=200)


class TestGenerationService(PipelineService):
    """Generates requirement-linked TestSuites with static syntax validation (never executes code)."""

    module_id = "test_generation"
    display_name = "Feature Test Generation"
    stage_order = 6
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

    async def generate_tests(self, request: TestGenerationRequest) -> TestSuite:
        """Generate, statically validate, and persist a TestSuite without executing generated code."""
        provider = self._llm_provider or build_llm_provider(self.config)
        repository = self.storage.load_repository(request.repository_id)
        task = self.storage.load_task(request.repository_id, request.task_id)

        solution_summary = ""
        if request.solution_id is not None:
            solution = self.storage.load_solution(request.repository_id, request.solution_id)
            solution_summary = (
                f"\nTarget ReferenceSolution id={solution.id}: {solution.summary}; "
                f"patched_files={[p.path for p in solution.patches]}"
            )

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

        req_specs = [
            {
                "id": r.id,
                "title": r.title,
                "acceptance_criteria": r.acceptance_criteria,
                "target_files": r.target_files,
            }
            for r in task.requirements
        ]

        system_prompt = (
            "You are a senior QA engineer writing deterministic, isolated automated tests. "
            "Cover positive, negative, and edge-case behaviors derived from task acceptance criteria. "
            "Output syntactically valid test code matching the requested framework."
        )
        user_prompt = (
            f"Generate a {request.framework.value} test suite for CodingTask '{task.title}' (id={task.id}).\n"
            f"Include edge cases & negative tests: {request.include_edge_cases}\n"
            f"Requirements: {req_specs}\n"
            f"{solution_summary}\n\n"
            "Return JSON matching schema: {\"test_files\": {\"tests/test_feature.py\": \"<source>\"}, "
            "\"test_cases\": [{\"name\": str, \"file_path\": str, \"target_requirement_id\": \"REQ-...\", "
            "\"test_type\": \"positive|negative|edge_case\", \"description\": str}]}.\n\n"
            f"Repository Context:\n{repo_context}"
        )

        payload = await generate_validated_model(
            provider,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=_LLMTestSuitePayload,
        )

        self._validate_generated_test_structure(
            framework=request.framework,
            test_files=payload.test_files,
            test_cases=payload.test_cases,
            include_edge_cases=request.include_edge_cases,
            task_req_ids={r.id for r in task.requirements},
        )

        suite = TestSuite(
            task_id=task.id,
            repository_id=repository.id,
            solution_id=request.solution_id,
            framework=request.framework,
            test_files=payload.test_files,
            test_cases=payload.test_cases,
            syntax_validated=True,
            execution_status=ExecutionStatus.PENDING,
            is_independently_verified=False,
            model_identifier=provider.model_identifier,
        )
        self.storage.save_test_suite(suite)
        logger.info(
            "Generated TestSuite suite_id=%s task_id=%s files=%d cases=%d",
            suite.id,
            task.id,
            len(suite.test_files),
            len(suite.test_cases),
        )
        return suite

    def _validate_generated_test_structure(
        self,
        *,
        framework: TestFramework,
        test_files: dict[str, str],
        test_cases: list[TestCaseSpec],
        include_edge_cases: bool,
        task_req_ids: set[str],
    ) -> None:
        """Statically check test file paths, syntax, and coverage categories without executing code."""
        for rel_path, source in test_files.items():
            if is_secret_path(rel_path):
                raise SecurityPolicyError(
                    f"Generated test file targets protected secret path {rel_path!r}.",
                    error_code="PROTECTED_PATH_FORBIDDEN",
                )
            if framework in {TestFramework.PYTEST, TestFramework.UNITTEST} or rel_path.endswith(".py"):
                try:
                    tree = ast.parse(source, filename=rel_path)
                except (SyntaxError, ValueError, RecursionError) as exc:
                    raise AIProviderResponseError(
                        f"Generated test file {rel_path!r} failed Python syntax validation: {exc}",
                        error_code="GENERATED_TEST_SYNTAX_INVALID",
                        details={"file_path": rel_path, "error": str(exc)},
                    ) from exc
                has_test_fn = any(
                    isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                    and (node.name.startswith("test_") or node.name.startswith("Test"))
                    for node in tree.body
                )
                if not has_test_fn:
                    raise AIProviderResponseError(
                        f"Generated Python test file {rel_path!r} defines no test_* functions or Test* classes.",
                        error_code="GENERATED_TEST_STRUCTURE_INVALID",
                    )
            elif framework in {TestFramework.JEST, TestFramework.VITEST}:
                if not any(tok in source for tok in ("test(", "it(", "describe(")):
                    raise AIProviderResponseError(
                        f"Generated JS/TS test file {rel_path!r} contains no test/it/describe blocks.",
                        error_code="GENERATED_TEST_STRUCTURE_INVALID",
                    )

        for tc in test_cases:
            if tc.file_path not in test_files:
                raise AIProviderResponseError(
                    f"TestCaseSpec {tc.name!r} references missing test file {tc.file_path!r}.",
                    error_code="GENERATED_TEST_STRUCTURE_INVALID",
                )
            if tc.target_requirement_id not in task_req_ids:
                raise AIProviderResponseError(
                    f"TestCaseSpec {tc.name!r} references unknown requirement ID {tc.target_requirement_id!r}.",
                    error_code="AI_UNALIGNED_TEST_SUITE",
                )

        if include_edge_cases:
            types_present = {tc.test_type for tc in test_cases}
            if "positive" not in types_present or not ({"negative", "edge_case"} & types_present):
                raise AIProviderResponseError(
                    "Generated test suite must include positive plus negative/edge_case test cases when include_edge_cases=True.",
                    error_code="GENERATED_TEST_COVERAGE_INCOMPLETE",
                )
