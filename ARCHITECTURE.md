# System Architecture — BYTEFORGE RepoTask Forge AI

## Overview

RepoTask Forge AI is organized as a modular monorepo with strict boundaries between intake, static analysis, LLM synthesis, isolated container verification, and presentation.

```text
repotask-forge-ai/
├── backend/app/
│   ├── api/v1/        # FastAPI REST endpoints (system, repositories, tasks, solutions, tests, validation, regression, reports)
│   ├── core/          # AppConfig, structured logging, ForgeError taxonomy, security guards
│   ├── models/        # Strict Pydantic v2 domain & API schemas
│   └── services/      # 9 pipeline services + LLM providers + Docker sandbox + isolated local storage
├── frontend/src/
│   ├── services/      # Centralized typed apiClient.ts
│   ├── types/         # TypeScript contracts mirroring Pydantic models
│   ├── components/    # Responsive Layout shell & reusable accessible UI primitives
│   └── views/         # Dashboard, Repositories, Tasks, Solutions, Test Suites, Validation, Regression, Reports, Settings
└── tests/             # Pytest unit, API, and integration suites
```

---

## 9-Stage Modular Pipeline

1. **Repository Ingestion (`repository_ingestion.py`):** Validates `.zip` magic bytes, sizes, file counts, checksums, and safely extracts regular files into `.repotask_storage/repositories/<uuid>/workspace/`.
2. **Structure Analysis (`structure_analysis.py`):** Builds a depth-bounded `FileTreeNode`, classifies languages/extensions, detects READMEs, configs, build systems, and test frameworks, and excludes binary, secret, and oversized files.
3. **Code Understanding (`code_understanding.py`):** Parses Python AST (`ast.parse`) and JS/TS static declarations/imports without executing any uploaded code.
4. **AI Task Generation (`task_generation.py` + `task_quality.py`):** Builds secret-free bounded context (`context_builder.py`), invokes configured `LLMProviderProtocol`, deduplicates tasks, verifies repository path grounding, and computes a 5-dimension `TaskQualityScore`.
5. **Reference Solution Generation (`solution_generation.py`):** Produces `ReferenceSolution` patches stored separately under `solutions/` without modifying `workspace/`.
6. **Feature Test Generation (`test_generation.py`):** Generates positive, negative, and edge-case `TestSuite`s, validates syntax statically (`ast.parse`), and keeps `execution_status="pending"` / `is_independently_verified=False`.
7. **Independent Task Validation (`task_validation.py`):** Stages temporary execution copies, runs generated tests before and after patching inside `DockerContainerExecutor` (`--network=none`), and records `ValidationResult`.
8. **Regression Testing (`regression_testing.py`):** Executes existing repository tests on baseline vs. patched temporary copies, separating `newly_failing_tests` from `pre_existing_failures`.
9. **Benchmark & Reporting (`benchmark_reporting.py`):** Compiles structured JSON and Markdown `BenchmarkReport`s strictly from observed run records.

---

## API Endpoint Summary

- `GET /api/v1/health`, `GET /api/v1/capabilities`
- `GET /api/v1/repositories/approved`, `POST /api/v1/repositories/git`, `POST /api/v1/repositories/upload`, `GET /api/v1/repositories`, `GET /api/v1/repositories/{repo_id}`, `POST /api/v1/repositories/{repo_id}/analyze`, `GET /api/v1/repositories/{repo_id}/analysis`
- `POST /api/v1/tasks/generate`, `GET /api/v1/tasks/{repo_id}`, `GET /api/v1/tasks/{repo_id}/{task_id}`
- `POST /api/v1/solutions/generate`, `GET /api/v1/solutions/{repo_id}`, `GET /api/v1/solutions/{repo_id}/{solution_id}`
- `POST /api/v1/tests/generate`, `GET /api/v1/tests/{repo_id}`, `GET /api/v1/tests/{repo_id}/{suite_id}`
- `GET /api/v1/harbor/environment`, `POST /api/v1/harbor/packages`, `POST /api/v1/harbor/packages/batch`, `GET /api/v1/harbor/package/{package_id}/download`, `GET /api/v1/harbor/packages/{repo_id}/download`, `POST /api/v1/harbor/validate`, `GET /api/v1/harbor/report/{repo_id}`
- `POST /api/v1/validation/run`, `GET /api/v1/validation/{repo_id}`, `GET /api/v1/validation/{repo_id}/{validation_id}`
- `POST /api/v1/regression/run`, `GET /api/v1/regression/{repo_id}`, `GET /api/v1/regression/{repo_id}/{report_id}`
- `POST /api/v1/reports/generate`, `GET /api/v1/reports/{repo_id}`, `GET /api/v1/reports/{repo_id}/{report_id}`

Detailed payload examples are in [docs/api-specification.md](docs/api-specification.md) and [docs/architecture.md](docs/architecture.md).
