"""Shared service protocols, base class, and Phase 1 capability registry."""

from __future__ import annotations

from abc import ABC
from typing import Protocol, runtime_checkable

from app.core.config import AppConfig
from app.models.common import PhaseStatus, ServiceCapability


class PipelineService(ABC):
    """Base class for all modular services in RepoTask Forge AI."""

    module_id: str
    display_name: str
    stage_order: int
    phase_status: PhaseStatus

    def __init__(self, config: AppConfig) -> None:
        self.config = config


@runtime_checkable
class LLMProviderProtocol(Protocol):
    """Contract for structured LLM providers used in Phases 2-3 (no fake implementations)."""

    @property
    def model_identifier(self) -> str: ...

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
    ) -> dict[str, object]: ...


def get_capability_catalog() -> list[ServiceCapability]:
    """Return the authoritative capability status of all 9 pipeline modules."""
    return [
        ServiceCapability(
            module_id="repository_ingestion",
            name="1. Repository Ingestion",
            stage_order=1,
            status=PhaseStatus.IMPLEMENTED,
            endpoint="/api/v1/repositories/upload",
            description="ZIP archive intake with path traversal, symlink, zip-bomb, and size validation.",
        ),
        ServiceCapability(
            module_id="structure_analysis",
            name="2. Repository Structure Analysis",
            stage_order=2,
            status=PhaseStatus.IMPLEMENTED,
            endpoint="/api/v1/repositories/{repo_id}/analyze",
            description="Builds file tree, detects languages, READMEs, configs, test dirs, and excludes secrets/binaries.",
        ),
        ServiceCapability(
            module_id="code_understanding",
            name="3. Source Code Understanding",
            stage_order=3,
            status=PhaseStatus.IMPLEMENTED,
            endpoint="/api/v1/repositories/{repo_id}/analyze",
            description="Extracts static AST symbols, classes, functions, and imports without executing code.",
        ),
        ServiceCapability(
            module_id="task_generation",
            name="4. AI Task Generation",
            stage_order=4,
            status=PhaseStatus.IMPLEMENTED,
            endpoint="/api/v1/tasks/generate",
            description="Synthesizes grounded CodingTask specifications, quality scores, and TaskRequirements via LLM.",
        ),
        ServiceCapability(
            module_id="solution_generation",
            name="5. Reference Solution Generation",
            stage_order=5,
            status=PhaseStatus.IMPLEMENTED,
            endpoint="/api/v1/solutions/generate",
            description="Generates candidate ReferenceSolution patches stored separately without mutating workspace.",
        ),
        ServiceCapability(
            module_id="test_generation",
            name="6. Feature Test Generation",
            stage_order=6,
            status=PhaseStatus.IMPLEMENTED,
            endpoint="/api/v1/tests/generate",
            description="Generates syntax-validated TestSuites (positive, negative, edge cases) linked to tasks.",
        ),
        ServiceCapability(
            module_id="task_validation",
            name="7. Independent Task Validation",
            stage_order=7,
            status=PhaseStatus.IMPLEMENTED,
            endpoint="/api/v1/validation/run",
            description="Runs fail-before-fix and pass-after-solution checks in isolated Docker containers.",
        ),
        ServiceCapability(
            module_id="regression_testing",
            name="8. Regression Testing",
            stage_order=8,
            status=PhaseStatus.IMPLEMENTED,
            endpoint="/api/v1/regression/run",
            description="Executes baseline repository tests before and after patch in isolated containers.",
        ),
        ServiceCapability(
            module_id="benchmark_reporting",
            name="9. Benchmark & Reporting",
            stage_order=9,
            status=PhaseStatus.IMPLEMENTED,
            endpoint="/api/v1/reports/generate",
            description="Compiles verified BenchmarkReports strictly from observed validation and regression runs.",
        ),
    ]
