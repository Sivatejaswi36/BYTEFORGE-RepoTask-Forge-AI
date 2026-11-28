# REST API Specification (v1)

Base prefix: `/api/v1`  
Interactive OpenAPI docs (when FastAPI is running): `/docs` and `/redoc`.

---

## Standard Error Envelope

All `4xx` and `5xx` domain and validation failures return `ErrorResponse`:

```json
{
  "error": {
    "code": "PHASE1_NOT_IMPLEMENTED",
    "message": "Service 'task_generation' operation 'generate_tasks' is defined as an architectural contract in Phase 1 and scheduled for Phase 3.",
    "details": {
      "service": "task_generation",
      "operation": "generate_tasks",
      "planned_phase": "Phase 3"
    }
  },
  "request_id": null,
  "timestamp": "2026-11-27T14:30:00Z"
}
```

---

## System Endpoints (Active in Phase 1)

### `GET /api/v1/health`
Returns operational status, current phase, sandbox enforcement status, and redacted configuration (`llm_api_key` masked).

**Response (`200 OK`):**
```json
{
  "status": "ok",
  "phase": "Phase 1 - Architecture & Foundation",
  "version": "0.1.0-phase1",
  "sandbox_enforced": true,
  "configuration": {
    "app_name": "RepoTask Forge AI",
    "max_upload_bytes": 52428800,
    "llm_api_key": "<not-configured>",
    "sandbox_network_disabled": true
  },
  "timestamp": "2026-11-27T14:30:00Z"
}
```

### `GET /api/v1/capabilities`
Returns an array of `ServiceCapability` descriptors for all 9 pipeline modules.

---

## Pipeline Endpoints (Phase 1 Contracts -> `501` until Execution Phase)

### 1. Repository Upload — `POST /api/v1/repositories/upload`
Validates repository name, source type (`archive_upload` or `git_https`), archive filename (rejects traversal & disallowed extensions), byte limits, and HTTPS scheme.

**Request (`RepositoryUploadRequest`):**
```json
{
  "name": "sample-service",
  "source_type": "archive_upload",
  "archive_filename": "sample-service.zip",
  "archive_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "archive_size_bytes": 1048576
}
```
**Responses:** `201 Created` (`RepositoryUploadResponse` in Phase 2), `400 SecurityPolicyError`, `422 RequestValidationError`, `501 PHASE1_NOT_IMPLEMENTED`.

---

### 2. Repository Analysis — `POST /api/v1/repositories/{repo_id}/analyze`
**Request (`RepositoryAnalyzeRequest`):**
```json
{
  "include_ast_symbols": true,
  "include_dependency_graph": true,
  "max_depth": 10
}
```
**Responses:** `200 OK` (`RepositoryAnalysisResponse` in Phase 2), `422`, `501`.

---

### 3. Task Generation — `POST /api/v1/tasks/generate` *(Phase 3 Active — requires configured LLM)*
Generates grounded `CodingTask`s from Phase 2 repository analysis and static AST context, attaches a transparent `TaskQualityScore`, deduplicates against existing tasks, and persists each task under repository storage.

**Request (`TaskGenerationRequest`):**
```json
{
  "repository_id": "11111111-1111-1111-1111-111111111111",
  "target_count": 3,
  "difficulty_filter": ["medium", "hard"],
  "category_filter": ["feature", "bugfix"],
  "focus_paths": ["src/auth/tokens.py"]
}
```
**Responses:** `201 Created` (`TaskGenerationResponse`), `404 REPOSITORY_NOT_FOUND`, `422`, `502 AI_MALFORMED_RESPONSE / AI_SCHEMA_VALIDATION_FAILED / AI_UNGROUNDED_TASK`, `503 AI_PROVIDER_NOT_CONFIGURED`, `504 AI_PROVIDER_TIMEOUT`.

Related retrieval endpoints:
- `GET /api/v1/tasks/{repo_id}` — List generated `CodingTask`s for a repository.
- `GET /api/v1/tasks/{repo_id}/{task_id}` — Retrieve a single `CodingTask`.

---

### 4. Solution Generation — `POST /api/v1/solutions/generate` *(Phase 3 Active — requires configured LLM)*
Generates a `ReferenceSolution` (`FilePatch[]` + architectural explanation + computed `patch_sha256`) and stores it separately without mutating the uploaded `workspace/`.

**Request (`SolutionGenerationRequest`):**
```json
{
  "task_id": "22222222-2222-2222-2222-222222222222",
  "repository_id": "11111111-1111-1111-1111-111111111111",
  "include_explanation": true,
  "max_files_touched": 15
}
```
**Responses:** `201 Created` (`SolutionGenerationResponse`), `400 PROTECTED_PATH_FORBIDDEN`, `404 REPOSITORY_NOT_FOUND / TASK_NOT_FOUND`, `422`, `502`, `503 AI_PROVIDER_NOT_CONFIGURED`, `504`.

Related retrieval endpoints:
- `GET /api/v1/solutions/{repo_id}` — List generated `ReferenceSolution`s.
- `GET /api/v1/solutions/{repo_id}/{solution_id}` — Retrieve a single `ReferenceSolution`.

---

### 5. Test Generation — `POST /api/v1/tests/generate` *(Phase 3 Active — requires configured LLM)*
Generates a requirement-linked `TestSuite` covering positive, negative, and edge-case tests, validates test syntax (`ast.parse` for Python) without executing code, and marks `execution_status: "pending"` / `is_independently_verified: false`.

**Request (`TestGenerationRequest`):**
```json
{
  "task_id": "22222222-2222-2222-2222-222222222222",
  "repository_id": "11111111-1111-1111-1111-111111111111",
  "solution_id": "33333333-3333-3333-3333-333333333333",
  "framework": "pytest",
  "include_edge_cases": true
}
```
**Responses:** `201 Created` (`TestSuite`), `400 PROTECTED_PATH_FORBIDDEN`, `404`, `422`, `502 GENERATED_TEST_SYNTAX_INVALID / GENERATED_TEST_COVERAGE_INCOMPLETE`, `503 AI_PROVIDER_NOT_CONFIGURED`, `504`.

Related retrieval endpoint:
- `GET /api/v1/tests/{repo_id}/{suite_id}` — Retrieve a generated `TestSuite`.

---

### 6. Task Validation — `POST /api/v1/validation/run` *(Phase 4 Active — requires Docker/OCI runtime)*
Executes the generated `TestSuite` inside ephemeral `--network=none` containers against:
1. An unmodified temporary copy of the repository (expected `FAILED`).
2. A temporary copy patched with `ReferenceSolution.patches` (expected `PASSED`).
Marks `TestSuite.is_independently_verified = true` only when executed and verified.

**Request (`TaskValidationRequest`):**
```json
{
  "repository_id": "11111111-1111-1111-1111-111111111111",
  "task_id": "22222222-2222-2222-2222-222222222222",
  "solution_id": "33333333-3333-3333-3333-333333333333",
  "test_suite_id": "44444444-4444-4444-4444-444444444444",
  "timeout_seconds": 120
}
```
**Responses:** `200 OK` (`ValidationResult`), `400`, `404`, `422 UNSUPPORTED_RUNTIME / PATCH_APPLY_FAILED`, `500 CONTAINER_CREATION_FAILED`, `503 SANDBOX_RUNTIME_UNAVAILABLE`.

Retrieval endpoint: `GET /api/v1/validation/{repo_id}/{validation_id}`

---

### 7. Regression Testing — `POST /api/v1/regression/run` *(Phase 4 Active — requires Docker/OCI runtime)*
Runs existing repository tests on an unmodified temporary workspace and on a patched temporary workspace, reporting `newly_failing_tests` separately from `pre_existing_failures`.

**Request (`RegressionRunRequest`):**
```json
{
  "repository_id": "11111111-1111-1111-1111-111111111111",
  "task_id": "22222222-2222-2222-2222-222222222222",
  "solution_id": "33333333-3333-3333-3333-333333333333",
  "timeout_seconds": 180
}
```
**Responses:** `200 OK` (`RegressionReport`), `400`, `404`, `422 NO_EXISTING_TESTS / UNSUPPORTED_RUNTIME`, `500`, `503 SANDBOX_RUNTIME_UNAVAILABLE`.

Retrieval endpoint: `GET /api/v1/regression/{repo_id}/{report_id}`

---

### 8. Report Generation — `POST /api/v1/reports/generate` *(Phase 4 Active)*
Compiles a structured `json` or `markdown` verification report containing repository summary, task details, solution summary, validation results, regression reports, execution environment, security configuration, overall status (`verified`, `failed`, or `incomplete`), and status reasons—strictly from observed persisted records.

**Request (`ReportGenerationRequest`):**
```json
{
  "repository_id": "11111111-1111-1111-1111-111111111111",
  "validation_result_ids": ["55555555-5555-5555-5555-555555555555"],
  "regression_report_ids": ["66666666-6666-6666-6666-666666666666"],
  "format": "json"
}
```
**Responses:** `201 Created` (`BenchmarkReport`), `404`, `422`.

Retrieval endpoint: `GET /api/v1/reports/{repo_id}/{report_id}`

---

### 9. Approved Git Ingestion & Harbor v0.25.x Endpoints *(Innodata Hackathon Track 1)*

- `GET /api/v1/repositories/approved`: Lists approved Hackathon repositories (`https://github.com/pallets/click` default, `colinhacks/zod`, `open-source-parsers/jsoncpp`) and verified `default_click_base_commit` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`).
- `POST /api/v1/repositories/git`: Clones an allowlisted HTTPS Git repository into isolated temporary storage, checks out the pinned 40-char `commit_sha`, indexes files, and statically collects `pytest` node IDs (`pass_to_pass`). Rejects unapproved URLs (`400 UNAPPROVED_HACKATHON_REPOSITORY`).
- `GET /api/v1/harbor/environment`: Inspects live host readiness (`python_version`, `harbor_python_compatible` requiring `>=3.12`, `git_available`, `docker_available`, `harbor_available`, `blocking_reasons`).
- `POST /api/v1/harbor/packages` & `POST /api/v1/harbor/packages/batch`: Generates and validates Harbor v0.25.x task directories (`instruction.md`, `task.toml`, `environment/Dockerfile`, `solution/solve.sh`, `solution/solution.patch`, `tests/test.sh`, `tests/fail_to_pass.json`, `tests/pass_to_pass.json`).
- `GET /api/v1/harbor/package/{package_id}/download` & `GET /api/v1/harbor/packages/{repo_id}/download`: Downloads single or batch Harbor v0.25.x `.zip` bundles.
- `POST /api/v1/harbor/validate`: Executes `harbor run -p <task_dir> -a nop|oracle -k 1 -o <out_dir> --no-delete -y` (`0.0` expected for `nop`, `1.0` for `oracle`), or returns explicit `UNAVAILABLE` diagnostics when Python `<3.12`, Docker, or Harbor CLI is absent.
- `GET /api/v1/harbor/report/{repo_id}` & `/markdown`: Returns JSON and downloadable Markdown Hackathon compliance reports.
