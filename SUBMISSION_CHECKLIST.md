# GitHub & Innodata Hackathon Submission Checklist

## 1. Track 1 & Baseline Integrity
- [x] Official approved upstream repository allowlist configured (`https://github.com/pallets/click` default, `colinhacks/zod`, `open-source-parsers/jsoncpp`).
- [x] Verified `pallets/click` baseline commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (`Release version 8.5.1`) cloned, checked out cleanly, and live-tested with `pytest>=8,<9` (`2350 passed, 108 skipped, 31000 deselected, 1 xfailed`).
- [x] Safe Git ingestion service verifies full 40-char `commit_sha`, avoids shell injection (`create_subprocess_exec`), blocks symlinks/path traversal, and statically indexes baseline `pytest` node IDs.
- [x] Hackathon Mode enforces 5 distinct `feature` tasks, rejects `bugfix` filters/outputs, and checks semantic/module diversity.

## 2. Harbor v0.25.x Packaging & Honest Validation
- [x] `HarborPackagerService` generates `instruction.md`, `task.toml` (`schema_version = "1.4"`, `base_commit`, `allow_internet = false`), `environment/Dockerfile`, `solution/solve.sh`, `solution/solution.patch`, `tests/test.sh`, `tests/fail_to_pass.json`, `tests/pass_to_pass.json`, and generated test files.
- [x] Structural validator checks TOML syntax, JSON test node arrays, `instruction.md` / `Dockerfile` secrecy leaks, and runs `git apply --check` dry-run verification against baseline workspace files.
- [x] Single-task and combined 5-task `.zip` export endpoints implemented and ZIP-extraction tested (`test_five_package_batch_patch_apply_and_combined_zip_extraction`).
- [x] `HarborRunnerService` honestly detects host readiness (`git`, `docker`, `harbor==0.25.*`, `Python >=3.12`) and reports structured `UNAVAILABLE` states without fabricating rewards.

## 3. Security & Secrets Hygiene
- [x] `.env.example` contains placeholder/non-secret defaults only; `.gitignore` excludes `.env`, `.repotask_storage/`, `.venv/`, `node_modules/`, and build artifacts.
- [x] Frontend stores zero secrets and never executes host code (`allow_host_execution = False`).
- [x] `backend/requirements.txt` includes `tomli` fallback for Python 3.10.

## 4. Documentation & Automated Verification
- [x] [README.md](README.md), [SETUP.md](SETUP.md), [ARCHITECTURE.md](ARCHITECTURE.md), [SECURITY.md](SECURITY.md), [DEMO_GUIDE.md](DEMO_GUIDE.md), [SCREENSHOT_CHECKLIST.md](SCREENSHOT_CHECKLIST.md), [DEMO_VIDEO_SCRIPT.md](DEMO_VIDEO_SCRIPT.md), [docs/harbor-linux-ci-guide.md](docs/harbor-linux-ci-guide.md), [docs/api-specification.md](docs/api-specification.md), and `.github/workflows/harbor-validate.yml` aligned.
- [x] [docs/BYTEFORGE_Solution_Deck.pdf](docs/BYTEFORGE_Solution_Deck.pdf) generated (< 5 MB) covering all 14 required solution-deck sections.
- [x] Backend test suite passes (`python -m pytest -v`).
- [x] Frontend Vitest suite (`npm run test`) and production build (`npm run build`) pass.

## 5. Remaining Manual Blockers Before Final Judging
- [ ] **Configure a real LLM provider in `.env`** (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`) to run live 5-task synthesis, solution generation, test generation, and save 5 live packages + combined ZIP on `pallets/click`.
- [ ] **Run live Harbor CLI v0.25.x validation (`nop` = `0.0`, `oracle` = `1.0`) in a Python >=3.12 + Docker Linux/WSL2/CI environment**, because this Windows host runs Python `3.10.0` without Docker or `harbor` installed.
- [ ] Commit and push verified changes to GitHub (`https://github.com/Sivatejaswi36/BYTEFORGE-RepoTask-Forge-AI`) after reviewing `git status`.
