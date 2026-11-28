# BYTEFORGE presents RepoTask Forge AI

**RepoTask Forge AI** is a modular, security-first engineering platform that ingests software repositories, performs static structure and AST analysis, synthesizes grounded coding tasks with quality rubrics, generates candidate reference solutions and requirement-linked test suites, and validates them inside isolated containers.

---

## Key Features

- **Safe Repository Ingestion:** Accepts `.zip` uploads via multipart, raw binary, or base64 JSON; enforces byte/file limits and rejects path traversal, symlinks, encrypted entries, and zip bombs.
- **Static Analysis & Code Understanding:** Builds a repository file tree, detects languages, READMEs, configs, and test directories, excludes binary/secret/oversized files, and parses Python AST & JS/TS symbols without executing repository code.
- **Provider-Independent AI Synthesis:** Supports `openai`, `openai_compatible`, `anthropic`, and `gemini` via environment configuration with timeouts, retries, and strict Pydantic validation. Fails explicitly (`503 AI_PROVIDER_NOT_CONFIGURED`) when unconfigured—never generates fake AI data.
- **Transparent Quality Scoring:** Evaluates generated tasks across requirement clarity, acceptance criteria completeness, repository relevance, testability, and difficulty consistency.
- **Container-Isolated Validation & Regression:** Designed for ephemeral `--network=none` Docker execution with non-root user, dropped capabilities, read-only rootfs, and CPU/memory/PID/timeout caps. Never falls back to host execution.
- **Professional Developer UI:** Responsive React + TypeScript + Tailwind dark console covering all 9 pipeline stages, honest `EXECUTION_UNAVAILABLE` / `LLM_UNCONFIGURED` states, and audit-ready JSON/Markdown reports.

---

## Technology Stack

- **Frontend:** React 18, TypeScript, Vite 6, Tailwind CSS 3, Vitest + Testing Library
- **Backend:** Python 3.10+, FastAPI, Pydantic v2, Uvicorn, HTTPX
- **Isolation & Testing:** Docker/OCI sandbox policy (`ContainerSandboxPolicy`), Pytest

---

## Quick Start (Windows PowerShell)

See [SETUP.md](SETUP.md) for complete setup details.

```powershell
# 1. Start Backend
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload

# 2. Start Frontend (in a second terminal)
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` in your browser. API docs are at `http://127.0.0.1:8000/docs`.

---

## Documentation Index

- [SETUP.md](SETUP.md) — Windows setup, environment variables, LLM & Docker configuration
- [ARCHITECTURE.md](ARCHITECTURE.md) — System architecture, module boundaries, data flow, API overview
- [SECURITY.md](SECURITY.md) — Threat model, untrusted code isolation, traversal/secret protections
- [DEMO_GUIDE.md](DEMO_GUIDE.md) — Step-by-step hackathon evaluator walkthrough (with `demo/sample-ledger-repo.zip`)
- [SCREENSHOT_CHECKLIST.md](SCREENSHOT_CHECKLIST.md) — Key application screens to capture
- [DEMO_VIDEO_SCRIPT.md](DEMO_VIDEO_SCRIPT.md) — 3–5 minute demo narration script
- [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md) — GitHub & hackathon readiness checklist
- [docs/](docs/architecture.md) — Detailed technical specifications and roadmap

---

## Known Limitations

- **Docker Required for Live Validation/Regression:** Untrusted code never executes on the host. If Docker is not installed or running, `/api/v1/validation/run` and `/api/v1/regression/run` return `503 SANDBOX_RUNTIME_UNAVAILABLE` and the UI displays `EXECUTION_UNAVAILABLE`.
- **LLM API Key Required for AI Synthesis:** `/api/v1/tasks/generate`, `/solutions/generate`, and `/tests/generate` require `LLM_PROVIDER`, `LLM_MODEL`, and `LLM_API_KEY`.
- **Supported Container Runtimes:** Python (`pytest`, `unittest`) is registered in `RuntimeRegistry`; other languages return `422 UNSUPPORTED_RUNTIME`.
- **Remote Git Cloning:** `git_https` ingestion remains deferred (`501 PHASE1_NOT_IMPLEMENTED`).
