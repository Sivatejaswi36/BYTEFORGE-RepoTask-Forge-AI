# Testing Strategy — RepoTask Forge AI

## 1. Quality Philosophy

RepoTask Forge AI treats **verifiability and anti-fabrication** as first-class engineering requirements:
- No mocked AI outputs disguised as real task generation.
- No hardcoded pass rates or synthetic `ValidationResult` metrics.
- Every pipeline contract must fail loudly and deterministically when misused or unimplemented.

---

## 2. Test Pyramid

### Layer 1: Unit Tests (`tests/unit/`)
- **Domain Model Validation (`test_models.py`):**
  - Verifies valid construction and strict rejection of malformed inputs across all 8 core schemas (`Repository`, `RepositoryFile`, `CodingTask`, `TaskRequirement`, `ReferenceSolution`, `TestSuite`, `ValidationResult`, `RegressionReport`).
  - Tests cross-field invariants: `ValidationResult` rejecting `is_valid_task=True` if `base_execution_status != FAILED` or `network_disabled=False`; `TestExecutionMetrics` count summation; duplicate file/patch/requirement ID rejection; `BenchmarkReport` deterministic aggregation.
- **Security Controls (`test_security.py`):**
  - Tests path traversal vectors (`../etc/passwd`, `..\\windows\\system32`, `/etc/shadow`, `C:\\secret.txt`, `src/\x00evil.py`, `//server/share`).
  - Tests upload byte limits, file count caps, single-file size caps, disallowed archive extensions, secret masking, and `ContainerSandboxPolicy` invariants.

### Layer 2: API Contract Tests (`tests/api/`)
- **FastAPI `TestClient` (`test_api_contracts.py`):**
  - Verifies `/api/v1/health` (200, masked secrets, `sandbox_enforced=True`) and `/api/v1/capabilities` (9 modules in order).
  - Verifies schema validation (`422`), security policy rejections (`400` on oversized uploads / traversal filenames), and honest `501 PHASE1_NOT_IMPLEMENTED` responses across all Phase 2–4 pipeline endpoints.

### Layer 3: Integration Tests (`tests/integration/`)
- **Platform Consistency (`test_structure_and_pipeline_contracts.py`):**
  - Verifies OpenAPI specification registers all expected routes and schemas.
  - Verifies every service module in `app.services` matches the capability catalog and respects `AppConfig`.

### Layer 4: Future Phase Sandbox & E2E Tests (Phases 2–4)
- **Phase 2:** Real archive ingestion (zip-slip fixtures, symlinks, AST parsing on sample Python/TS repos).
- **Phase 4:** Containerized end-to-end tests running real Docker `--network=none` sandboxes against fixture repositories with known bugs and regression suites.
