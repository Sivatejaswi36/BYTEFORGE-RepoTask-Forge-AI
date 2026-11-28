# GitHub & Innodata Hackathon Submission Checklist — BYTEFORGE

## 1. Completed Items
- [x] Official approved upstream repository allowlist configured (`https://github.com/pallets/click` default, `colinhacks/zod`, `open-source-parsers/jsoncpp`).
- [x] Verified `pallets/click` baseline commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (`Release version 8.5.1`) cloned, checked out cleanly, and live-tested with `pytest>=8,<9` (`2350 passed, 108 skipped, 31000 deselected, 1 xfailed`).
- [x] Safe Git ingestion service verifies full 40-char `commit_sha`, avoids shell injection (`create_subprocess_exec`), blocks symlinks/path traversal, and statically indexes baseline `pytest` node IDs.
- [x] Hackathon Mode enforces 5 distinct `feature` tasks, rejects `bugfix` filters/outputs, and checks semantic/module diversity.
- [x] `HarborPackagerService` generates `instruction.md`, `task.toml` (`schema_version = "1.4"`, `base_commit`, `allow_internet = false`), `environment/Dockerfile`, `solution/solve.sh`, `solution/solution.patch`, `tests/test.sh`, `tests/fail_to_pass.json`, `tests/pass_to_pass.json`, and generated test files.
- [x] Structural validator checks TOML syntax, JSON test node arrays, `instruction.md` / `Dockerfile` secrecy leaks, and runs `git apply --check` dry-run verification against baseline workspace files.
- [x] Single-task and combined 5-task `.zip` export endpoints implemented and ZIP-extraction tested (`test_five_package_batch_patch_apply_and_combined_zip_extraction`).
- [x] `HarborRunnerService` honestly detects host readiness (`git`, `docker`, `harbor==0.25.*`, `Python >=3.12`) and reports structured `UNAVAILABLE` states without fabricating rewards.
- [x] `.env.example` contains placeholder/non-secret defaults only; `.gitignore` excludes `.env`, `.repotask_storage/`, `.venv/`, `node_modules/`, and build artifacts; `backend/requirements.txt` includes `tomli` fallback for Python 3.10.
- [x] [docs/BYTEFORGE_Solution_Deck.pdf](docs/BYTEFORGE_Solution_Deck.pdf) generated (`< 5 MB`) covering all 14 required solution-deck sections.
- [x] All docs aligned ([README.md](README.md), [SETUP.md](SETUP.md), [ARCHITECTURE.md](ARCHITECTURE.md), [SECURITY.md](SECURITY.md), [DEMO_GUIDE.md](DEMO_GUIDE.md), [SCREENSHOT_CHECKLIST.md](SCREENSHOT_CHECKLIST.md), [DEMO_VIDEO_SCRIPT.md](DEMO_VIDEO_SCRIPT.md), [docs/harbor-linux-ci-guide.md](docs/harbor-linux-ci-guide.md), [docs/api-specification.md](docs/api-specification.md), `.github/workflows/harbor-validate.yml`).
- [x] Backend suite (`python -m pytest -v` -> 75 passed), Frontend suite (`npm run test` -> 11 passed), and Vite production build (`npm run build`) pass.
- [x] Pushed cleanly to `origin/main` on GitHub (`https://github.com/Sivatejaswi36/BYTEFORGE-RepoTask-Forge-AI`).

---

## 2. Pending Items (Blocked by Credentials / Host Environment / Manual Steps)
- [ ] Configure a real `LLM_API_KEY` locally in `.env` and generate the 5 live `pallets/click` feature tasks, reference solutions, feature test suites, and combined Harbor `.zip`.
- [ ] Run live Harbor CLI validation (`nop` = `0.0`, `oracle` = `1.0`) in a Python ≥3.12 + Docker Linux/WSL2/CI environment.
- [ ] Capture application screenshots per [SCREENSHOT_CHECKLIST.md](SCREENSHOT_CHECKLIST.md).
- [ ] Record ~3-minute demo video and obtain shareable URL.
- [ ] Submit the Innodata AI Hackathon Track 1 portal form manually.

---

## 3. Exact Manual Actions & Commands to Run

### A. Configure LLM & Generate 5 Live Click Harbor Packages (Windows PowerShell)
```powershell
Copy-Item .env.example .env
# Edit .env locally (never commit .env!) and set:
#   LLM_PROVIDER=openai   # or anthropic / gemini / openai_compatible
#   LLM_MODEL=gpt-4o-mini # or claude-3-5-sonnet-latest / gemini-2.5-flash
#   LLM_API_KEY=<your-secret-key>

uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
# In a second terminal:
cd frontend
npm run dev
```
1. Open `http://127.0.0.1:5173`, confirm `API Connected`, and verify `GET http://127.0.0.1:8000/api/v1/llm/health` shows `connected: true`.
2. In **Repositories**, click **Clone Verified Repository** for `https://github.com/pallets/click` @ `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, then **Run Static Analysis**.
3. In **Task Generator**, keep **Enforce 5-Task Feature Compliance** checked and click **Generate Tasks**; generate a **Solution** and **Test Suite** for each of the 5 tasks.
4. In **Harbor v0.25**, click **Package All Completed Tasks**, inspect all 5 packages, and click **Download All Packages (.zip)**.

### B. Live Harbor `nop` & `oracle` Validation (Ubuntu / WSL2 / CI)
```bash
python3.12 -m venv ~/.harbor-venv
source ~/.harbor-venv/bin/activate
pip install "harbor>=0.25.0,<0.26.0"
unzip click-harbor-packages.zip -d ./harbor-tasks

for d in ./harbor-tasks/*; do
  [ -f "$d/task.toml" ] || continue
  harbor run -p "$d" -a nop    -k 1 -o "./harbor-logs/$(basename "$d")-nop"    --no-delete -y
  harbor run -p "$d" -a oracle -k 1 -o "./harbor-logs/$(basename "$d")-oracle" --no-delete -y
done
```
Or trigger the **BYTEFORGE CI & Harbor Validation** workflow in GitHub Actions (`Actions -> BYTEFORGE CI & Harbor Validation -> Run workflow`).

---

## 4. Demo Recording Steps (Windows 10 / 11)
1. Start backend + frontend (`http://127.0.0.1:5173`).
2. Follow [DEMO_VIDEO_SCRIPT.md](DEMO_VIDEO_SCRIPT.md) and [DEMO_GUIDE.md](DEMO_GUIDE.md).
3. Press `Win + G` (Xbox Game Bar) -> `Win + Alt + R` to record (`1920x1080`, ~3 minutes), or use **OBS Studio** / **Clipchamp**.
4. Save `.mp4`, upload as Unlisted YouTube or public-view Google Drive link, and copy the video URL.

---

## 5. Portal Submission Steps
1. Open the Innodata AI Hackathon Track 1 submission portal.
2. Enter Project Name: `BYTEFORGE – RepoTask Forge AI`.
3. Paste GitHub URL: `https://github.com/Sivatejaswi36/BYTEFORGE-RepoTask-Forge-AI`.
4. Paste your recorded **Demo Video URL** and **Prototype Brief / Technology Stack**.
5. Upload [docs/BYTEFORGE_Solution_Deck.pdf](docs/BYTEFORGE_Solution_Deck.pdf) (`24 KB`) and your exported 5-task Harbor ZIP / validation logs.
6. Review all fields carefully and click Submit.
