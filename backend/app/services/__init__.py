"""Modular pipeline services for RepoTask Forge AI."""

from app.services.benchmark_reporting import BenchmarkReportingService
from app.services.code_understanding import CodeUnderstandingService
from app.services.container_sandbox import (
    ContainerExecutionResult,
    ContainerExecutorProtocol,
    DockerContainerExecutor,
    SandboxCommandSpec,
)
from app.services.context_builder import RepositoryContextBuilder
from app.services.interfaces import LLMProviderProtocol, PipelineService, get_capability_catalog
from app.services.llm_provider import build_llm_provider
from app.services.regression_testing import RegressionTestingService
from app.services.repository_ingestion import RepositoryIngestionService
from app.services.runtime_registry import RuntimeRegistry, RuntimeSpec
from app.services.solution_generation import SolutionGenerationService
from app.services.storage import LocalRepositoryStorage
from app.services.structure_analysis import StructureAnalysisService
from app.services.task_generation import TaskGenerationService
from app.services.task_quality import TaskQualityEvaluator
from app.services.task_validation import TaskValidationService
from app.services.test_generation import TestGenerationService

__all__ = [
    "BenchmarkReportingService",
    "CodeUnderstandingService",
    "ContainerExecutionResult",
    "ContainerExecutorProtocol",
    "DockerContainerExecutor",
    "LLMProviderProtocol",
    "LocalRepositoryStorage",
    "PipelineService",
    "RegressionTestingService",
    "RepositoryContextBuilder",
    "RepositoryIngestionService",
    "RuntimeRegistry",
    "RuntimeSpec",
    "SandboxCommandSpec",
    "SolutionGenerationService",
    "StructureAnalysisService",
    "TaskGenerationService",
    "TaskQualityEvaluator",
    "TaskValidationService",
    "TestGenerationService",
    "build_llm_provider",
    "get_capability_catalog",
]
