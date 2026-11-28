# Setup Guide (Windows & Local Development)

## Prerequisites

- **Python:** 3.10+ for RepoTask Forge AI API (`python --version`). Note: **Harbor CLI v0.25.x requires Python ≥3.12** plus Docker Desktop to run `harbor run` (`nop`/`oracle`) live on a host.
- **Git:** `git --version` (for verified upstream `pallets/click` cloning)
- **Node.js & npm:** Node 20+ / 22+ (`node --version`, `npm --version`)
- **Docker Desktop (Optional for static/packaging phases, Required for live container validation/Harbor runs):** `docker --version`

---

## 1. Environment Configuration

Copy `.env.example` to `.env` at the repository root (never commit `.env` or real API keys):

```powershell
Copy-Item .env.example .env
```

### Core Environment Variables

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `STORAGE_ROOT` | `.repotask_storage` | Local isolated storage directory |
| `MAX_UPLOAD_BYTES` | `52428800` | Max ZIP upload & decompressed size (50 MiB) |
| `MAX_FILES_PER_REPO` | `5000` | Max files per archive |
| `MAX_SINGLE_FILE_BYTES` | `2097152` | Max single file size (2 MiB) |
| `LLM_PROVIDER` | `unconfigured` | `openai`, `openai_compatible`, `anthropic`, or `gemini` |
| `LLM_MODEL` | *(empty)* | Model name (e.g., `gpt-4o-mini`, `gemini-2.5-flash`) |
| `LLM_API_KEY` | *(empty)* | Secret API key from OpenAI (`https://platform.openai.com/api-keys`), Anthropic (`https://console.anthropic.com/settings/keys`), or Google AI Studio (`https://aistudio.google.com/apikey`) — never commit `.env` |
| `LLM_BASE_URL` | *(empty)* | Optional custom endpoint for `openai_compatible` |
| `LLM_TIMEOUT_SECONDS` | `45` | HTTP timeout for LLM calls (>= 1.0s) |
| `LLM_MAX_CONTEXT_CHARS` | `24000` | Max prompt context size sent to LLM |
| `SANDBOX_RUNTIME` | `docker` | Container CLI binary |
| `SANDBOX_IMAGE` | `repotask-sandbox:base` | Base Python container image |
| `SANDBOX_NETWORK_DISABLED` | `true` | Must remain `true` (`--network=none`) |
| `APPROVED_HACKATHON_REPOS` | `pallets/click,colinhacks/zod,open-source-parsers/jsoncpp` | Allowed HTTPS Git URLs |
| `DEFAULT_CLICK_REPO_URL` | `https://github.com/pallets/click` | Default Hackathon repository |
| `DEFAULT_CLICK_BASE_COMMIT` | `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` | Pinned Click baseline commit |
| `HARBOR_CLI_BIN` | `harbor` | Harbor v0.25.x CLI executable |

For frontend overrides, copy `frontend/.env.example` to `frontend/.env` and set `VITE_API_BASE_URL` (defaults to `/api/v1` via Vite proxy).

---

## 2. Backend Setup & Startup (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt

# Run backend server
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

Verify health in browser or PowerShell:
`http://127.0.0.1:8000/api/v1/health`

---

## 3. Frontend Setup & Startup

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

---

## 4. Running Tests & Production Build

```powershell
# Backend test suite (from repository root)
python -m pytest -v

# Frontend tests & production build (from frontend/)
cd frontend
npm run test
npm run build
```
