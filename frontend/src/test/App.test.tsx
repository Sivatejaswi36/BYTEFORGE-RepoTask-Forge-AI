import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiClientError, apiClient } from "../services/apiClient";
import type {
  CodingTask,
  HealthResponse,
  ReferenceSolution,
  Repository,
  TestSuite,
} from "../types/api";

const SAMPLE_REPO: Repository = {
  id: "11111111-1111-1111-1111-111111111111",
  name: "sample-py",
  source_type: "archive_upload",
  source_reference: "sample-py.zip",
  default_branch: "main",
  commit_sha: null,
  total_files: 3,
  total_bytes: 512,
  primary_language: "python",
  detected_frameworks: ["pytest"],
  files: [
    {
      path: "app.py",
      language: "python",
      size_bytes: 120,
      sha256: "a".repeat(64),
      line_count: 6,
      is_test_file: false,
      is_binary: false,
    },
  ],
  created_at: "2026-11-28T10:00:00Z",
};

const SAMPLE_TASK: CodingTask = {
  id: "22222222-2222-2222-2222-222222222222",
  repository_id: SAMPLE_REPO.id,
  title: "Handle zero division in app.py",
  problem_statement: "Prevent unhandled ZeroDivisionError in app.py divide helper.",
  rationale: "Avoids runtime crashes on invalid input.",
  category: "bugfix",
  difficulty: "easy",
  requirements: [
    {
      id: "REQ-1",
      title: "Raise ValueError on zero",
      description: "Raise ValueError when divisor equals 0.",
      acceptance_criteria: ["divide(4, 0) raises ValueError"],
      target_files: ["app.py"],
      is_mandatory: true,
    },
  ],
  affected_paths: ["app.py"],
  constraints: ["Preserve function signature."],
  base_commit_sha: null,
  estimated_minutes: 15,
  quality_score: {
    overall_score: 0.92,
    requirement_clarity: 0.95,
    acceptance_criteria_completeness: 0.9,
    repository_relevance: 1.0,
    testability: 0.9,
    difficulty_consistency: 0.85,
    passed_threshold: true,
    reasons: ["Grounded in app.py."],
  },
  created_at: "2026-11-28T10:01:00Z",
};

const SAMPLE_SOLUTION: ReferenceSolution = {
  id: "33333333-3333-3333-3333-333333333333",
  task_id: SAMPLE_TASK.id,
  repository_id: SAMPLE_REPO.id,
  summary: "Check b == 0 before dividing in app.py.",
  explanation: "Raises ValueError cleanly.",
  patches: [
    {
      path: "app.py",
      operation: "modify",
      unified_diff: "@@ -1,2 +1,4 @@\n+    if b == 0:\n+        raise ValueError('zero')",
      lines_added: 2,
      lines_removed: 0,
    },
  ],
  addressed_requirement_ids: ["REQ-1"],
  patch_sha256: "b".repeat(64),
  model_identifier: "openai:gpt-4o-mini",
  created_at: "2026-11-28T10:02:00Z",
};

const SAMPLE_SUITE: TestSuite = {
  id: "44444444-4444-4444-4444-444444444444",
  task_id: SAMPLE_TASK.id,
  repository_id: SAMPLE_REPO.id,
  solution_id: SAMPLE_SOLUTION.id,
  framework: "pytest",
  test_files: { "tests/test_app.py": "def test_zero():\n    assert True\n" },
  test_cases: [
    {
      name: "test_zero",
      file_path: "tests/test_app.py",
      target_requirement_id: "REQ-1",
      test_type: "negative",
      description: "Verifies zero divisor raises ValueError.",
    },
  ],
  syntax_validated: true,
  execution_status: "pending",
  is_independently_verified: false,
  model_identifier: "openai:gpt-4o-mini",
  created_at: "2026-11-28T10:03:00Z",
};

function mockConnectedBackend(overrides?: Partial<HealthResponse>) {
  vi.spyOn(apiClient, "getHealth").mockResolvedValue({
    status: "ok",
    phase: "Phase 5 - Full-Stack Platform Integration",
    version: "0.1.0-phase1",
    sandbox_enforced: true,
    docker_available: false,
    configuration: {
      llm_provider: "unconfigured",
      llm_model_configured: false,
      llm_api_key: "<not-configured>",
      sandbox_network_disabled: true,
      max_upload_bytes: 52428800,
    },
    timestamp: "2026-11-28T10:00:00Z",
    ...overrides,
  });
  vi.spyOn(apiClient, "listRepositories").mockResolvedValue([SAMPLE_REPO]);
  vi.spyOn(apiClient, "getRepositoryAnalysis").mockRejectedValue(
    new ApiClientError("Not analyzed", { status: 404, code: "ANALYSIS_NOT_FOUND" })
  );
  vi.spyOn(apiClient, "listTasks").mockResolvedValue([SAMPLE_TASK]);
  vi.spyOn(apiClient, "listSolutions").mockResolvedValue([SAMPLE_SOLUTION]);
  vi.spyOn(apiClient, "listTestSuites").mockResolvedValue([SAMPLE_SUITE]);
  vi.spyOn(apiClient, "listValidations").mockResolvedValue([]);
  vi.spyOn(apiClient, "listRegressions").mockResolvedValue([]);
  vi.spyOn(apiClient, "listReports").mockResolvedValue([]);
  vi.spyOn(apiClient, "getHarborEnvironment").mockResolvedValue({
    git_available: true,
    git_version: "git version 2.55.0",
    docker_available: false,
    docker_version: null,
    harbor_available: false,
    harbor_version: null,
    harbor_version_compatible: false,
    python_version: "3.10.0",
    harbor_python_compatible: false,
    can_run_harbor: false,
    blocking_reasons: ["Host Python is 3.10.0; Harbor v0.25.x requires Python >=3.12."],
  });
  vi.spyOn(apiClient, "listHarborPackages").mockResolvedValue([]);
  vi.spyOn(apiClient, "listHarborValidations").mockResolvedValue([]);
  vi.spyOn(apiClient, "getApprovedRepositories").mockResolvedValue({
    approved_repositories: [
      "https://github.com/pallets/click",
      "https://github.com/colinhacks/zod",
      "https://github.com/open-source-parsers/jsoncpp",
    ],
    default_click_repo_url: "https://github.com/pallets/click",
    default_click_base_commit: "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
  });
}

describe("RepoTask Forge AI App", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders BYTEFORGE branding, backend telemetry, and EXECUTION_UNAVAILABLE when Docker is absent", async () => {
    mockConnectedBackend({ docker_available: false });
    render(<App />);

    expect((await screen.findAllByText("RepoTask Forge AI")).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/BYTEFORGE presents/i).length).toBeGreaterThan(0);
    expect(await screen.findByText("API Connected")).toBeInTheDocument();
    expect(screen.getAllByText("EXECUTION_UNAVAILABLE").length).toBeGreaterThan(0);
    expect(screen.getByText("0 / 0")).toBeInTheDocument();
  });

  it("shows explicit offline state when backend is unreachable", async () => {
    vi.spyOn(apiClient, "getHealth").mockRejectedValue(
      new ApiClientError("Backend API is unreachable", { status: 0, code: "BACKEND_UNREACHABLE" })
    );
    vi.spyOn(apiClient, "listRepositories").mockRejectedValue(
      new ApiClientError("Backend API is unreachable", { status: 0, code: "BACKEND_UNREACHABLE" })
    );

    render(<App />);

    expect(await screen.findByText("API Offline")).toBeInTheDocument();
    expect(screen.getByText("BACKEND_UNREACHABLE")).toBeInTheDocument();
  });

  it("validates non-zip uploads client-side and supports mobile drawer + section navigation", async () => {
    mockConnectedBackend();
    const user = userEvent.setup({ applyAccept: false });
    render(<App />);

    await screen.findByText("API Connected");

    // Open mobile menu and navigate to Repositories
    await user.click(screen.getByRole("button", { name: /open navigation menu/i }));
    await user.click(screen.getAllByRole("button", { name: "Repositories" })[0]);

    expect(await screen.findByText("Repositories & Static Analysis")).toBeInTheDocument();

    const fileInput = screen.getByLabelText("Upload ZIP repository file");
    const badFile = new File(["hello"], "notes.txt", { type: "text/plain" });
    await user.upload(fileInput, badFile);
    expect(await screen.findByRole("alert")).toHaveTextContent("Unsupported file 'notes.txt'");
  });

  it("warns when LLM is unconfigured and surfaces 503 error on task generation", async () => {
    mockConnectedBackend();
    vi.spyOn(apiClient, "generateTasks").mockRejectedValue(
      new ApiClientError("No LLM provider is configured.", {
        status: 503,
        code: "AI_PROVIDER_NOT_CONFIGURED",
      })
    );

    const user = userEvent.setup();
    render(<App />);
    await screen.findByText("API Connected");

    await user.click(screen.getByRole("button", { name: "Task Generator" }));
    expect(await screen.findByText("LLM_UNCONFIGURED")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Generate Tasks" }));
    expect(await screen.findByText("AI_PROVIDER_NOT_CONFIGURED")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Solutions" }));
    expect(await screen.findByText("LLM_UNCONFIGURED")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Test Suites" }));
    expect(await screen.findByText("LLM_UNCONFIGURED")).toBeInTheDocument();
  });

  it("displays proposed solutions separately and distinguishes test syntax from container verification", async () => {
    mockConnectedBackend();
    const user = userEvent.setup();
    render(<App />);
    await screen.findByText("API Connected");

    await user.click(screen.getByRole("button", { name: "Solutions" }));
    expect(await screen.findByText("Proposed Change — Original Repo Untouched")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Test Suites" }));
    expect(await screen.findByText("Syntax: Static Check Passed")).toBeInTheDocument();
    expect(screen.getByText(/Container Execution:\s*PENDING/i)).toBeInTheDocument();
  });

  it("surfaces SANDBOX_RUNTIME_UNAVAILABLE and UNSUPPORTED_RUNTIME errors transparently", async () => {
    mockConnectedBackend({ docker_available: false });
    vi.spyOn(apiClient, "runValidation").mockRejectedValue(
      new ApiClientError("Container runtime 'docker' is not installed.", {
        status: 503,
        code: "SANDBOX_RUNTIME_UNAVAILABLE",
      })
    );
    vi.spyOn(apiClient, "runRegression").mockRejectedValue(
      new ApiClientError("Language 'go' is not supported.", {
        status: 422,
        code: "UNSUPPORTED_RUNTIME",
      })
    );

    const user = userEvent.setup();
    render(<App />);
    await screen.findByText("API Connected");

    await user.click(screen.getByRole("button", { name: "Validation" }));
    await screen.findByRole("option", { name: /Handle zero division/i });
    await user.click(screen.getByRole("button", { name: "Run Validation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("SANDBOX_RUNTIME_UNAVAILABLE");

    await user.click(screen.getByRole("button", { name: "Regression" }));
    await screen.findByRole("option", { name: /Handle zero division/i });
    await user.click(screen.getByRole("button", { name: "Run Regression Check" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("UNSUPPORTED_RUNTIME");
  });

  it("rejects oversized ZIP uploads client-side and resets view selections on repo switch", async () => {
    const secondRepo: Repository = {
      ...SAMPLE_REPO,
      id: "99999999-9999-9999-9999-999999999999",
      name: "second-repo",
    };
    const secondTask: CodingTask = {
      ...SAMPLE_TASK,
      id: "88888888-8888-8888-8888-888888888888",
      repository_id: secondRepo.id,
      title: "Second repo task",
    };

    mockConnectedBackend({ configuration: { max_upload_bytes: 10, llm_provider: "unconfigured", llm_model_configured: false, llm_api_key: "<not-configured>", sandbox_network_disabled: true } });
    vi.spyOn(apiClient, "listRepositories").mockResolvedValue([SAMPLE_REPO, secondRepo]);
    vi.spyOn(apiClient, "listTasks").mockImplementation(async (repoId) =>
      repoId === secondRepo.id ? [secondTask] : [SAMPLE_TASK]
    );
    vi.spyOn(apiClient, "listSolutions").mockImplementation(async (repoId) =>
      repoId === secondRepo.id ? [] : [SAMPLE_SOLUTION]
    );

    const user = userEvent.setup({ applyAccept: false });
    render(<App />);
    await screen.findByText("API Connected");
    expect(screen.getByText("Repository Analysis & Task Factory Workflow")).toBeInTheDocument();

    // Check oversized ZIP rejection on Repositories view
    await user.click(screen.getByRole("button", { name: "Repositories" }));
    const fileInput = screen.getByLabelText("Upload ZIP repository file");
    const bigZip = new File(["0123456789abcdef"], "huge.zip", { type: "application/zip" });
    await user.upload(fileInput, bigZip);
    expect(await screen.findByRole("alert")).toHaveTextContent("exceeds configured upload limit");

    // Switch to Solutions on Repo 1, then switch global repository to Repo 2
    await user.click(screen.getByRole("button", { name: "Solutions" }));
    await screen.findByRole("option", { name: /Handle zero division/i });

    await user.selectOptions(screen.getByLabelText("Repository"), secondRepo.id);
    await screen.findByRole("option", { name: /Second repo task/i });
    expect(screen.queryByRole("option", { name: /Handle zero division/i })).not.toBeInTheDocument();
  });

  it("displays honest Harbor v0.25.x host unavailability diagnostics on Harbor view", async () => {
    mockConnectedBackend();
    const user = userEvent.setup();
    render(<App />);
    await screen.findByText("API Connected");

    await user.click(screen.getByRole("button", { name: "Harbor v0.25" }));
    expect(await screen.findByText("Harbor v0.25.x Task Packager & Validator")).toBeInTheDocument();
    expect(screen.getByText("UNAVAILABLE ON HOST")).toBeInTheDocument();
    expect(screen.getByText(/requires Python >=3\.12/i)).toBeInTheDocument();
  });
});
