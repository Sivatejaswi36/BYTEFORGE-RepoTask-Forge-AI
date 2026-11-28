# Development Roadmap — RepoTask Forge AI

## Phase 1: Architecture & Foundation (Current Phase)
- [x] Monorepo structure (`frontend/`, `backend/`, `tests/`, `docs/`).
- [x] Strict Pydantic v2 domain models (`Repository`, `RepositoryFile`, `CodingTask`, `TaskRequirement`, `ReferenceSolution`, `TestSuite`, `ValidationResult`, `RegressionReport`).
- [x] Modular service contracts for all 9 pipeline stages + container sandbox protocol.
- [x] Security primitives (path traversal prevention, upload limits, secret masking, container hardening policy).
- [x] FastAPI REST API contracts with structured error envelopes and honest `501` unimplemented responses.
- [x] React + TypeScript + Vite + Tailwind architectural shell connected to live `/health` and `/capabilities`.
- [x] Unit, API contract, and integration foundation test suite.

## Phase 2: Repository Ingestion & Static Analysis
- Safe archive extraction (zip-slip & symlink quarantine) and shallow HTTPS git cloning.
- Persistent storage layer (PostgreSQL / SQLite metadata + content-addressed artifact store).
- Multi-language structure analyzer (manifest detection for Python, JS/TS, Go, Rust).
- Tree-sitter / AST symbol indexing and module dependency graph builder.

## Phase 3: AI Synthesis Pipeline
- Configurable `LLMProviderProtocol` adapters with strict JSON-schema structured outputs and token budgets.
- Grounded `TaskGenerationService` backed by AST context and real repository files.
- `SolutionGenerationService` producing valid unified diffs constrained to repository paths.
- `TestGenerationService` producing requirement-linked feature tests without leaking solution implementation details.

## Phase 4: Isolated Container Validation & Regression Engine
- Docker/OCI `ContainerExecutorProtocol` runtime implementation (`--network=none`, non-root, read-only rootfs).
- Base language sandbox images with pre-installed test runners.
- Fail-before-fix / pass-after-solution orchestrator (`TaskValidationService`).
- Baseline vs post-patch regression comparator (`RegressionTestingService`).
- Verified `BenchmarkReportingService` exporting JSON and Markdown benchmark artifacts.

## Phase 5: Interactive Workbench UI & Observability
- Repository upload, interactive task/diff/test review workflows in the React UI.
- Real-time execution logs streamed from sandbox containers.
- Benchmark comparison views grounded exclusively in persisted `ValidationResult` and `RegressionReport` records.
