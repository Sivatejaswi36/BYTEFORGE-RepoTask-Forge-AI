# Demo Video Script (~3.5 Minutes) — BYTEFORGE RepoTask Forge AI

## Scene 1 — Hook & Architecture (0:00 – 0:35)
- **Visual:** Show **Dashboard** (`http://127.0.0.1:5173`) with `BYTEFORGE presents RepoTask Forge AI` and `API Connected`.
- **Narration:** "Hi, we're BYTEFORGE presenting RepoTask Forge AI—an engineering platform that turns real software repositories into grounded coding tasks, candidate solutions, and verified test suites without ever executing untrusted code on the host."

## Scene 2 — Safe ZIP Ingestion & Static Analysis (0:35 – 1:25)
- **Visual:** Switch to **Repositories**. Drag and drop `demo/sample-ledger-repo.zip`. Click **Run Static Analysis**. Expand the file tree and point to language/test framework badges and AST symbol count.
- **Narration:** "We start by uploading a Python repository archive. Our ingestion pipeline enforces size caps, rejects path traversal and symlinks, and isolates files by repository UUID. Static analysis inspects the file tree, excludes secrets and binaries, and parses Python AST symbols without executing a single line of repository code."

## Scene 3 — AI Synthesis & Honest Configuration States (1:25 – 2:20)
- **Visual:** Walk through **Task Generator**, **Solutions**, and **Test Suites**. *(If running with a configured LLM key, generate a task for `ledger/calculator.py`, show the 5-dimension quality rubric, generate a proposed diff, and generate a test suite. If running offline/unconfigured, show the `LLM_UNCONFIGURED` guardrails and `503` response.)*
- **Narration:** "Our provider-independent LLM layer supports OpenAI-compatible, Anthropic, and Gemini models. Every generated task is scored across clarity, completeness, repository relevance, testability, and difficulty consistency. Proposed diffs are stored separately so the original repository stays untouched, and test syntax validation is strictly separated from actual execution."

## Scene 4 — Isolated Sandbox Verification & Reports (2:20 – 3:15)
- **Visual:** Open **Validation**, **Regression**, and **Reports**. Highlight `EXECUTION_UNAVAILABLE` when Docker is absent (or run Docker `--network=none` validation if available), then click **Generate Report** on **Reports** (`Markdown + JSON`).
- **Narration:** "Execution runs exclusively inside ephemeral, network-disabled, non-root Docker containers with CPU, memory, and PID limits. If Docker is unavailable, we refuse host fallback and surface `EXECUTION_UNAVAILABLE`. Finally, our reporting engine compiles an honest JSON and Markdown verification report strictly from observed runs."

## Scene 5 — Closing (3:15 – 3:30)
- **Visual:** Return to **Dashboard** showing live counts and 6-stage workflow tracker.
- **Narration:** "RepoTask Forge AI is modular, security-audited, and backed by 74 automated backend and frontend tests. Thank you for watching."
