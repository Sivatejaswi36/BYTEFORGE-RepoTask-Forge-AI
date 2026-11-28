# RepoTask Forge AI — System Architecture

## 1. Architectural Vision

**RepoTask Forge AI** is an automated Coding Task Factory designed to turn real software repositories into verified, reproducible engineering benchmarks. Rather than relying on ungrounded prompts or synthetic toy snippets, the platform grounds every generated coding task, reference solution, and feature test in static repository analysis and validates every artifact inside isolated containers.

---

## 2. System Architecture Diagram

```mermaid
flowchart TB
    User["Engineer / Benchmark Operator"] --> UI["React + TypeScript + Vite + Tailwind UI"]
    UI -->|HTTPS JSON| API["FastAPI REST Gateway (/api/v1)"]

    subgraph Core["Backend Core & Security Layer"]
        Config["AppConfig (Env + Secret Masking)"]
        Sec["Security Guards (Path Traversal & Upload Caps)"]
        Err["ForgeError Taxonomy (400 / 404 / 422 / 501)"]
    end

    API --> Core

    subgraph Analysis["Static Analysis Pipeline (Modules 1-3)"]
        M1["1. Repository Ingestion"]
        M2["2. Structure Analysis"]
        M3["3. Code Understanding (AST & Deps)"]
    end

    subgraph Synthesis["AI Synthesis Pipeline (Modules 4-6)"]
        M4["4. AI Task Generation"]
        M5["5. Reference Solution Generation"]
        M6["6. Feature Test Generation"]
        LLM["LLMProviderProtocol (External Model API)"]
    end

    subgraph Verification["Isolated Verification & Reporting (Modules 7-9)"]
        M7["7. Independent Task Validation"]
        M8["8. Regression Testing"]
        M9["9. Benchmark & Reporting"]
        Sandbox["ContainerSandboxPolicy (Docker --network=none)"]
    end

    API --> Analysis
    Analysis --> Synthesis
    Synthesis --> LLM
    Synthesis --> Verification
    M7 --> Sandbox
    M8 --> Sandbox
```

---

## 3. Data Flow Diagram

```mermaid
sequenceDiagram
    autonumber
    participant Client as Client / UI
    participant API as FastAPI Gateway
    participant Ing as 1. Ingestion & Security
    participant Static as 2-3. Structure & AST
    participant AI as 4-6. AI Generators
    participant Box as 7-8. Isolated Container Sandbox
    participant Rep as 9. Benchmark Reporting

    Client->>API: POST /api/v1/repositories/upload
    API->>Ing: Validate archive, size caps, relative paths
    Ing-->>API: Repository snapshot (UUID, RepositoryFile[])
    API->>Static: POST /api/v1/repositories/{id}/analyze
    Static-->>API: Languages, build systems, AST symbol graph
    API->>AI: POST /api/v1/tasks/generate
    AI-->>API: CodingTask + TaskRequirement[]
    API->>AI: POST /api/v1/solutions/generate
    AI-->>API: ReferenceSolution (FilePatch[])
    API->>AI: POST /api/v1/tests/generate
    AI-->>API: TestSuite (requirement-linked tests)
    API->>Box: POST /api/v1/validation/run
    Note over Box: Run feature tests on base repo (must FAIL)<br/>Apply ReferenceSolution, re-run (must PASS)
    Box-->>API: ValidationResult (is_valid_task)
    API->>Box: POST /api/v1/regression/run
    Note over Box: Run baseline repo tests before & after patch
    Box-->>API: RegressionReport (newly_failing_tests)
    API->>Rep: POST /api/v1/reports/generate
    Rep-->>Client: BenchmarkReport (verified metrics only)
```

---

## 4. Modular Backend Responsibilities

| Stage | Module | Primary Input | Primary Output | Phase Status |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `repository_ingestion.py` | `RepositoryUploadRequest` | `Repository` | Phase 1 Security Guards / Phase 2 Storage |
| 2 | `structure_analysis.py` | `Repository` | `RepositoryAnalysisResponse` | Phase 2 |
| 3 | `code_understanding.py` | `Repository` | `CodeContextSummary` | Phase 2 |
| 4 | `task_generation.py` | `TaskGenerationRequest` | `CodingTask[]` | Phase 3 |
| 5 | `solution_generation.py` | `SolutionGenerationRequest` | `ReferenceSolution` | Phase 3 |
| 6 | `test_generation.py` | `TestGenerationRequest` | `TestSuite` | Phase 3 |
| 7 | `task_validation.py` | `TaskValidationRequest` | `ValidationResult` | Phase 4 |
| 8 | `regression_testing.py` | `RegressionRunRequest` | `RegressionReport` | Phase 4 |
| 9 | `benchmark_reporting.py` | `ReportGenerationRequest` | `BenchmarkReport` | Phase 4 |

---

## 5. Key Architectural Invariants

1. **Strict Phase Honesty:** Unimplemented pipeline stages raise `NotImplementedServiceError` (`HTTP 501`) rather than fabricating AI outputs or metrics.
2. **Fail-Before-Fix Validation:** `ValidationResult` enforces that `is_valid_task=True` is only structurally valid when `base_execution_status == FAILED`, `solution_execution_status == PASSED`, and `network_disabled == True`.
3. **Zero Host Execution:** Untrusted repository code is strictly prohibited from executing on the host OS (`ContainerSandboxPolicy.allow_host_execution` cannot be `True`).
4. **Schema Consistency:** Every domain entity is validated by Pydantic v2 (`extra="forbid"`) on the backend and mirrored by strict TypeScript interfaces on the frontend.
