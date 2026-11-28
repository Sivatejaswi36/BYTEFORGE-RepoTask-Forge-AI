# Innodata Hackathon Demo Guide — BYTEFORGE RepoTask Forge AI

## 1. Pitch & Architecture Summary (30s)
- **Team / Project:** **BYTEFORGE presents RepoTask Forge AI**
- **Mission:** Convert approved real-world repositories (default: `https://github.com/pallets/click` pinned at `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`) into 5 distinct, feature-focused coding tasks packaged in **Harbor v0.25.x** format (`task.toml`, `instruction.md`, `environment/Dockerfile`, `solution/`, `tests/`) with zero unsafe host execution and honest environment diagnostics.

---

## 2. Concise End-to-End Walkthrough (3–4 Minutes)

### Step 1 — System Health & Honest Runtime Readiness
1. Open `http://127.0.0.1:5173` (**Dashboard**).
2. Point out the `API Connected` telemetry and the **7-Stage Workflow Tracker**.
3. Open **Harbor v0.25** to show live host inspection (`/api/v1/harbor/environment`): Python version (`3.10.0` vs. `>=3.12` needed by Harbor), Git CLI readiness, and Docker / Harbor CLI availability. When Harbor or Docker is unavailable, the UI displays **`UNAVAILABLE ON HOST`** with exact blocking reasons instead of faking results.

### Step 2 — Verified Git Clone or Safe ZIP Upload
1. Navigate to **Repositories**.
2. In **Innodata Hackathon — Clone Approved Upstream Repository**, select `https://github.com/pallets/click` with pinned base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` and click **Clone Verified Repository** (or drag-and-drop `demo/sample-ledger-repo.zip` for offline ZIP demos).
3. Click **Run Static Analysis** to view the repository file tree, detected frameworks (`pytest`), secret/binary exclusions, and static AST symbol extraction.

### Step 3 — Hackathon Mode 5-Task Feature Synthesis
1. Open **Task Generator** with **Enforce 5-Task Feature Compliance** checked (locks `target_count=5`, `category=feature`, rejects `bugfix` tasks and overlapping concepts).
2. With `.env` populated (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`), generate 5 distinct tasks, then generate their **Solutions** (isolated diffs + `git apply --check` readiness) and **Test Suites** (`fail_to_pass` pytest nodes).
3. Without an API key configured, show the honest `LLM_UNCONFIGURED` banner and explicit `503 AI_PROVIDER_NOT_CONFIGURED` error.

### Step 4 — Harbor v0.25.x Packaging, Inspection & ZIP Export
1. Open **Harbor v0.25**, select tasks (or click **Package All Completed Tasks**), and inspect generated files (`instruction.md` with zero solution/test leaks, TOML-validated `task.toml`, `environment/Dockerfile`, `solution/solve.sh` + `solution.patch`, `tests/test.sh`, `fail_to_pass.json`, `pass_to_pass.json`).
2. Click **Download All Packages (.zip)** to export the combined multi-task Harbor bundle.

### Step 5 — Harbor `nop`/`oracle` Validation & Hackathon Report
1. Click **Run nop + oracle** on a Harbor package: in an environment with Python ≥3.12, Docker, and `harbor==0.25.*`, this executes `harbor run` (`nop` expecting `0.0`, `oracle` expecting `1.0`); without them, it records `UNAVAILABLE` cleanly.
2. Open **Reports** and click **Download Hackathon Report (.md)** to export the audit-ready Markdown/JSON summary.

---

## 3. Manual Screen Recording Instructions (Windows 10 / 11)
Since no automated screen recording exists in this session, record your ~3-minute walkthrough locally before submitting:

1. Start both servers (`uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000` and `cd frontend && npm run dev`) and open `http://127.0.0.1:5173`.
2. **Option A — Built-in Windows Game Bar:** Press `Win + G`, select Capture -> Start Recording (`Win + Alt + R`), enable mic audio, narrate per [DEMO_VIDEO_SCRIPT.md](DEMO_VIDEO_SCRIPT.md), press `Win + Alt + R` to stop (`Videos\Captures`).
3. **Option B — Microsoft Clipchamp / OBS Studio:** Select Window/Display capture at `1920x1080`, export as `.mp4` (< 5 min), upload as Unlisted YouTube / Google Drive link, and paste into the hackathon portal.
