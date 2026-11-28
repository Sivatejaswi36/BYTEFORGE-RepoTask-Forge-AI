# Screenshot Capture Checklist — RepoTask Forge AI

Capture real screenshots from the running application (`http://127.0.0.1:5173`) prior to submission. Do not edit or fabricate metrics in screenshots.

1. **Dashboard** (`01-dashboard.png`)
   - Shows `BYTEFORGE presents RepoTask Forge AI`, `API Connected`, `EXECUTION_UNAVAILABLE` (or `READY` if Docker is running), 6-stage workflow tracker, and live repository/task counts.
2. **Repository Upload** (`02-repository-upload.png`)
   - Shows **Repositories** view after uploading `demo/sample-ledger-repo.zip` with upload success banner and repository card selected.
3. **Repository Analysis** (`03-repository-analysis.png`)
   - Shows expanded **Repository File Tree**, language/stack badges (`python`, `pip`, `pytest`), AST symbol count, and excluded files panel.
4. **Task Generation** (`04-task-generator.png`)
   - Shows **Task Generator** controls, `LLM_UNCONFIGURED` banner (or generated task cards + 5-dimension **Task Quality Rubric** when a real LLM key is configured).
5. **Solution View** (`05-solutions.png`)
   - Shows **Solutions** screen with `Proposed Change — Original Repo Untouched` badge, summary/explanation, and unified diff viewer (or `LLM_UNCONFIGURED` notice).
6. **Test-Suite View** (`06-test-suites.png`)
   - Shows **Test Suites** screen highlighting separate **Syntax: Static Check Passed** and **Container Execution: PENDING** (or `Independently Verified`) badges.
7. **Validation** (`07-validation.png`)
   - Shows **Validation** screen with `EXECUTION_UNAVAILABLE` notice (or base vs. patched execution results when Docker is available).
8. **Regression** (`08-regression.png`)
   - Shows **Regression** screen with `newly_failing_tests` vs. `pre_existing_failures` layout and Docker status.
9. **Reports** (`09-reports.png`)
   - Shows **Reports** screen with compiled `BenchmarkReport` (`INCOMPLETE` or `VERIFIED`), security configuration JSON, and Markdown export preview.
