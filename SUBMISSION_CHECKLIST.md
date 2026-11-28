# GitHub & Hackathon Submission Checklist

## 1. Security & Secrets Hygiene
- [x] `.env.example` contains placeholder/non-secret defaults only (no real API keys, tokens, or passwords).
- [x] `.gitignore` excludes `.env`, `.env.local`, `.venv/`, `venv/`, `__pycache__/`, `.pytest_cache/`, `.repotask_storage/`, `frontend/node_modules/`, `frontend/dist/`, `frontend/.vite/`, and `*.tsbuildinfo`.
- [x] Frontend code contains zero LLM API keys and stores zero secrets in `localStorage`.
- [x] Untrusted repository execution on host is permanently blocked (`ContainerSandboxPolicy.allow_host_execution = False`).

## 2. Documentation & Demo Assets
- [x] [README.md](README.md) — Overview, features, stack, quick start, doc links, known limitations.
- [x] [SETUP.md](SETUP.md) — Windows setup, env vars, backend/frontend startup, test commands.
- [x] [ARCHITECTURE.md](ARCHITECTURE.md) — Monorepo structure, 9 pipeline modules, API summary.
- [x] [SECURITY.md](SECURITY.md) — Threat model, container hardening, traversal/secret controls.
- [x] [DEMO_GUIDE.md](DEMO_GUIDE.md) — 3–5 minute evaluator walkthrough.
- [x] [SCREENSHOT_CHECKLIST.md](SCREENSHOT_CHECKLIST.md) — Screen capture checklist.
- [x] [DEMO_VIDEO_SCRIPT.md](DEMO_VIDEO_SCRIPT.md) — Concise presentation script.
- [x] `demo/sample-ledger-repo/` and `demo/sample-ledger-repo.zip` — Harmless Python demo repository.

## 3. Quality & Build Verification
- [x] Backend test suite passes (`python -m pytest -v`).
- [x] Frontend test suite passes (`cd frontend && npm run test`).
- [x] Frontend production build succeeds (`cd frontend && npm run build`).

## 4. Manual Pre-Push Actions Required by Maintainer
- [ ] Initialize Git repository if not yet initialized (`git init`), review `git status`, create initial commit, and push to your GitHub remote after final inspection.
- [ ] Capture actual screenshots per [SCREENSHOT_CHECKLIST.md](SCREENSHOT_CHECKLIST.md) and record demo video per [DEMO_VIDEO_SCRIPT.md](DEMO_VIDEO_SCRIPT.md).
- [ ] (Optional for live AI/Docker demo) Populate `.env` locally with `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, and install/start Docker Desktop with `repotask-sandbox:base`.
