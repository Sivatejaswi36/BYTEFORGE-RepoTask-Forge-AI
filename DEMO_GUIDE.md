# Hackathon Demo Guide (3–5 Minute Walkthrough) — BYTEFORGE RepoTask Forge AI

## 1. Pitch Framing (30 Seconds)

- **Team / Brand:** **BYTEFORGE presents RepoTask Forge AI**
- **Problem Statement:** AI coding benchmarks and engineering onboarding tasks are often toy problems detached from real repositories—or worse, unverified LLM outputs with hallucinated file paths, broken tests, or unsafe host execution.
- **Proposed Solution:** RepoTask Forge AI is a modular, security-first Coding Task Factory. It ingests real repository archives safely, builds static AST/structure understanding without executing untrusted code, synthesizes grounded coding tasks with transparent quality rubrics, generates proposed solutions and requirement-linked test suites, and verifies them inside isolated `--network=none` Docker containers.
- **Main Features & Stack:**
  - **Backend:** Python 3.10+, FastAPI, Pydantic v2, HTTPX (OpenAI-compatible / Anthropic / Gemini adapters), Docker/OCI `ContainerSandboxPolicy`.
  - **Frontend:** React 18, TypeScript, Vite 6, Tailwind CSS 3 (`#070b14` dark developer platform UI).
  - **Demo Asset:** `demo/sample-ledger-repo.zip` (harmless Python calculator repository).

---

## 2. Live 3–5 Minute Walkthrough

### Step 1 — Dashboard & Honest System Readiness (30s)
- **Screen to Open:** **Dashboard** (`http://127.0.0.1:5173`)
- **Action to Perform:** Observe the top navigation bar and **Repository Analysis & Task Factory Workflow** tracker.
- **What the Evaluator Should Observe:**
  - `API Connected` badge in emerald (live `GET /api/v1/health`).
  - Real counts (`0` repositories/tasks initially—never fabricated numbers).
  - If Docker is absent on the demo laptop, an explicit `EXECUTION_UNAVAILABLE` badge & banner explaining host execution is permanently disabled.
- **What to Say:**
  > "This is BYTEFORGE's RepoTask Forge AI. Notice right away the platform reports live backend health and honest execution readiness—if Docker isn't running, we surface `EXECUTION_UNAVAILABLE` rather than falling back to unsafe host execution or faking metrics."

### Step 2 — Safe ZIP Repository Upload (45s)
- **Screen to Open:** **Repositories** (sidebar -> **Repositories**)
- **Action to Perform:** Drag and drop `demo/sample-ledger-repo.zip` (or use **Choose .zip File**). Optionally test uploading a `.txt` file first to show client/server rejection.
- **What the Evaluator Should Observe:**
  - Upload progress bar reaches `100%`, then displays `sample-ledger-repo` (`5` files, primary language `python`).
  - Uploaded files are quarantined inside `.repotask_storage/repositories/<uuid>/workspace/`.
- **What to Say:**
  > "Ingestion validates `.zip` magic bytes, byte limits, and blocks path traversal, symlinks, encrypted entries, and zip bombs before storing files isolated by repository UUID."

### Step 3 — Static Structure & AST Analysis (45s)
- **Screen to Open:** **Repositories** (selected repository panel)
- **Action to Perform:** Click **Run Static Analysis** (`POST /api/v1/repositories/{id}/analyze`).
- **What the Evaluator Should Observe:**
  - Collapsible **Repository File Tree** (`README.md`, `requirements.txt`, `ledger/calculator.py`, `tests/test_calculator.py`).
  - Detected stack badges: `python`, `pip`, `pytest`.
  - Extracted AST symbol count (`4` functions across `calculator.py` and `test_calculator.py`—parsed via `ast.parse` without executing repository code).
- **What to Say:**
  > "Our static analyzer builds the file tree, detects `pytest` and `pip`, excludes any `.env`/secrets or binary files, and extracts AST symbols and imports with zero code execution."

### Step 4 — AI Task Generation, Solutions & Test Suites (60s)
- **Screens to Open:** **Task Generator** -> **Solutions** -> **Test Suites**
- **Action to Perform:**
  - *If `LLM_API_KEY` is configured in `.env`:* Click **Generate Tasks** on **Task Generator**, inspect a task's requirements, acceptance criteria, and 5-dimension **Task Quality Rubric**; then generate a proposed diff on **Solutions** (marked **Proposed Change — Original Repo Untouched**) and a suite on **Test Suites** (showing **Syntax: Static Check Passed** vs. **Container Execution: PENDING**).
  - *If `LLM_API_KEY` is NOT configured:* Navigate through **Task Generator**, **Solutions**, and **Test Suites**, and click **Generate Tasks**.
- **What the Evaluator Should Observe:**
  - With no API key: every AI synthesis screen displays the `LLM_UNCONFIGURED` notice and clicking Generate surfaces `503 AI_PROVIDER_NOT_CONFIGURED` cleanly.
  - With a live API key: grounded tasks referencing `ledger/calculator.py`, read-only proposed unified diffs, and syntax-validated positive/negative/edge-case tests.
- **What to Say:**
  > "Our LLM layer supports OpenAI-compatible, Anthropic, and Gemini models via environment config. We never fake AI responses when keys are absent, and generated patches never mutate the uploaded repository."

### Step 5 — Validation, Regression & Audit Report (45s)
- **Screens to Open:** **Validation** -> **Regression** -> **Reports**
- **Action to Perform:**
  - On **Validation** and **Regression**, point out the `EXECUTION_UNAVAILABLE` banner (if Docker is absent) or run fail-before-fix validation & baseline-vs-patched regression (if Docker is running with `repotask-sandbox:base`).
  - On **Reports**, choose `Markdown + JSON` and click **Generate Report** (`POST /api/v1/reports/generate`).
- **What the Evaluator Should Observe:**
  - An audit-ready `BenchmarkReport` with repository summary, execution environment, security configuration (`network_disabled: true`, `host_execution_blocked: true`), and honest `INCOMPLETE` (or `VERIFIED`/`FAILED` when Docker ran) status with clear reasons.
- **What to Say:**
  > "Validation and regression checks execute strictly in `--network=none` non-root containers. Our reporting engine never fabricates pass percentages—if validation hasn't run, the report explicitly records `INCOMPLETE` with the exact reason."

---

## 3. Known Limitations to Mention Upfront

- Docker is required for live container validation and regression runs (not pre-installed on this development machine).
- Live AI synthesis requires setting `LLM_PROVIDER`, `LLM_MODEL`, and `LLM_API_KEY`.
- Container execution currently supports Python (`pytest` / `unittest`); other languages return `422 UNSUPPORTED_RUNTIME`.
- Remote `git_https` repository cloning is deferred (`501`).
