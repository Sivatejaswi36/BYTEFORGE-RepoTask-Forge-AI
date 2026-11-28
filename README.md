# BYTEFORGE presents RepoTask Forge AI

**RepoTask Forge AI** is a modular, security-first engineering platform that ingests software repositories, performs static structure and AST analysis, synthesizes grounded coding tasks with quality rubrics, generates candidate reference solutions and requirement-linked test suites, and validates them inside isolated containers.

---

## Key Features

- **Safe Repository Ingestion (ZIP & Verified Git Clone):** Accepts `.zip` uploads AND clones approved upstream HTTPS Git repositories (`pallets/click` default at pinned commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, `colinhacks/zod`, `open-source-parsers/jsoncpp`) into isolated storage with baseline test node indexing.
- **Static Analysis & Code Understanding:** Builds a repository file tree, detects languages, READMEs, configs, and test directories, excludes binary/secret/oversized files, and parses Python AST & JS/TS symbols without executing repository code.
- **Provider-Independent AI Synthesis & Hackathon Mode:** Supports `openai`, `openai_compatible`, `anthropic`, and `gemini` via environment configuration with timeouts, retries, and strict Pydantic validation. Includes Track 1 Hackathon Mode enforcing 5 distinct feature tasks and rejecting bugfix-only tasks. Fails explicitly (`503 AI_PROVIDER_NOT_CONFIGURED`) when unconfigured—never generates fake AI data.
- **Harbor v0.25.x Packager & Validator:** Generates complete validated Harbor task packages (`instruction.md`, `task.toml`, `environment/Dockerfile`, `solution/solve.sh`, `solution/solution.patch`, `tests/test.sh`, `fail_to_pass.json`, `pass_to_pass.json`), exports single/batch ZIPs, and runs `harbor run` (`nop` / `oracle`) or reports honest host unavailability (`Python >=3.12` / `Docker` / `harbor==0.25.*`).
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

- **Docker & Python >=3.12 Required for Live Container / Harbor Execution:** Untrusted code never executes on the host. When Docker or Harbor v0.25.x (`requires_python >= 3.12`) is unavailable on the host, container validation returns `503 SANDBOX_RUNTIME_UNAVAILABLE` and Harbor agent validation (`nop`/`oracle`) returns structured `UNAVAILABLE` diagnostics without fabricating rewards.
- **LLM API Key Required for AI Synthesis:** `/api/v1/tasks/generate`, `/solutions/generate`, and `/tests/generate` require `LLM_PROVIDER`, `LLM_MODEL`, and `LLM_API_KEY`.
- **Supported Container Runtimes:** Python (`pytest`, `unittest`) is registered in `RuntimeRegistry`; other languages return `422 UNSUPPORTED_RUNTIME`.
- **Git Allowlist Enforcement:** `git_https` ingestion permits only approved Hackathon upstream repositories configured in `APPROVED_HACKATHON_REPOS`.
