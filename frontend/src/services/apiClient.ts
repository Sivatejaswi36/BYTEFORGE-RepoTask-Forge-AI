import type {
  ApiErrorResponse,
  ApprovedRepositoriesInfo,
  BenchmarkReport,
  CodingTask,
  GitCloneRequest,
  HackathonReportResponse,
  HarborAgentMode,
  HarborEnvironmentStatus,
  HarborTaskPackage,
  HarborValidationReport,
  HealthResponse,
  ReferenceSolution,
  RegressionReport,
  RegressionRunRequest,
  ReportGenerationRequest,
  Repository,
  RepositoryAnalysisResponse,
  RepositoryUploadResponse,
  ServiceCapability,
  SolutionGenerationRequest,
  SolutionGenerationResponse,
  TaskGenerationRequest,
  TaskGenerationResponse,
  TaskValidationRequest,
  TestGenerationRequest,
  TestSuite,
  ValidationResult,
} from "../types/api";

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL;
  if (typeof configured === "string" && configured.trim().length > 0) {
    return configured.trim().replace(/\/+$/, "");
  }
  return "/api/v1";
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(
    message: string,
    options: { status: number; code?: string; details?: Record<string, unknown> }
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = options.status;
    this.code = options.code ?? `HTTP_${options.status}`;
    this.details = options.details ?? {};
  }
}

async function parseErrorResponse(response: Response): Promise<ApiClientError> {
  const fallbackMessage = `Request failed with HTTP ${response.status}`;
  try {
    const body = (await response.json()) as Partial<ApiErrorResponse>;
    if (body && body.error && typeof body.error.message === "string") {
      return new ApiClientError(body.error.message, {
        status: response.status,
        code: body.error.code,
        details: body.error.details ?? {},
      });
    }
  } catch {
    // Response body is non-JSON; fall back cleanly.
  }
  return new ApiClientError(fallbackMessage, { status: response.status });
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    throw new ApiClientError(
      err instanceof Error ? `Network error: ${err.message}` : "Backend API is unreachable",
      { status: 0, code: "BACKEND_UNREACHABLE" }
    );
  }

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  return (await response.json()) as T;
}

export const apiClient = {
  // System
  getHealth(): Promise<HealthResponse> {
    return requestJson<HealthResponse>("/health");
  },

  getCapabilities(): Promise<ServiceCapability[]> {
    return requestJson<ServiceCapability[]>("/capabilities");
  },

  // Repositories
  getApprovedRepositories(): Promise<ApprovedRepositoriesInfo> {
    return requestJson<ApprovedRepositoriesInfo>("/repositories/approved");
  },

  cloneGitRepository(payload: GitCloneRequest): Promise<RepositoryUploadResponse> {
    return requestJson<RepositoryUploadResponse>("/repositories/git", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listRepositories(): Promise<Repository[]> {
    return requestJson<Repository[]>("/repositories");
  },

  getRepository(repoId: string): Promise<Repository> {
    return requestJson<Repository>(`/repositories/${repoId}`);
  },

  uploadRepositoryZip(
    file: File,
    options?: { name?: string; onProgress?: (pct: number) => void }
  ): Promise<RepositoryUploadResponse> {
    const url = `${getApiBaseUrl()}/repositories/upload`;
    const formData = new FormData();
    if (options?.name && options.name.trim()) {
      formData.append("name", options.name.trim());
    }
    formData.append("file", file);

    return new Promise<RepositoryUploadResponse>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", url);
      xhr.setRequestHeader("Accept", "application/json");

      if (xhr.upload && options?.onProgress) {
        xhr.upload.onprogress = (event) => {
          if (event.lengthComputable && event.total > 0) {
            options.onProgress?.(Math.min(100, Math.round((event.loaded / event.total) * 100)));
          }
        };
      }

      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText) as RepositoryUploadResponse);
          } catch {
            reject(new ApiClientError("Invalid JSON response from upload endpoint", { status: xhr.status }));
          }
          return;
        }
        try {
          const parsed = JSON.parse(xhr.responseText) as Partial<ApiErrorResponse>;
          if (parsed?.error?.message) {
            reject(
              new ApiClientError(parsed.error.message, {
                status: xhr.status,
                code: parsed.error.code,
                details: parsed.error.details ?? {},
              })
            );
            return;
          }
        } catch {
          // ignore
        }
        reject(new ApiClientError(`Upload failed with HTTP ${xhr.status}`, { status: xhr.status }));
      };

      xhr.onerror = () => {
        reject(
          new ApiClientError("Network error while uploading repository archive", {
            status: 0,
            code: "BACKEND_UNREACHABLE",
          })
        );
      };

      xhr.send(formData);
    });
  },

  analyzeRepository(
    repoId: string,
    payload: { include_ast_symbols: boolean; include_dependency_graph: boolean; max_depth: number } = {
      include_ast_symbols: true,
      include_dependency_graph: true,
      max_depth: 10,
    }
  ): Promise<RepositoryAnalysisResponse> {
    return requestJson<RepositoryAnalysisResponse>(`/repositories/${repoId}/analyze`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getRepositoryAnalysis(repoId: string): Promise<RepositoryAnalysisResponse> {
    return requestJson<RepositoryAnalysisResponse>(`/repositories/${repoId}/analysis`);
  },

  // Tasks
  listTasks(repoId: string): Promise<CodingTask[]> {
    return requestJson<CodingTask[]>(`/tasks/${repoId}`);
  },

  generateTasks(payload: TaskGenerationRequest): Promise<TaskGenerationResponse> {
    return requestJson<TaskGenerationResponse>("/tasks/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  // Solutions
  listSolutions(repoId: string): Promise<ReferenceSolution[]> {
    return requestJson<ReferenceSolution[]>(`/solutions/${repoId}`);
  },

  generateSolution(payload: SolutionGenerationRequest): Promise<SolutionGenerationResponse> {
    return requestJson<SolutionGenerationResponse>("/solutions/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  // Test Suites
  listTestSuites(repoId: string): Promise<TestSuite[]> {
    return requestJson<TestSuite[]>(`/tests/${repoId}`);
  },

  generateTests(payload: TestGenerationRequest): Promise<TestSuite> {
    return requestJson<TestSuite>("/tests/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  // Validation
  listValidations(repoId: string): Promise<ValidationResult[]> {
    return requestJson<ValidationResult[]>(`/validation/${repoId}`);
  },

  runValidation(payload: TaskValidationRequest): Promise<ValidationResult> {
    return requestJson<ValidationResult>("/validation/run", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  // Regression
  listRegressions(repoId: string): Promise<RegressionReport[]> {
    return requestJson<RegressionReport[]>(`/regression/${repoId}`);
  },

  runRegression(payload: RegressionRunRequest): Promise<RegressionReport> {
    return requestJson<RegressionReport>("/regression/run", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  // Reports
  listReports(repoId: string): Promise<BenchmarkReport[]> {
    return requestJson<BenchmarkReport[]>(`/reports/${repoId}`);
  },

  generateReport(payload: ReportGenerationRequest): Promise<BenchmarkReport> {
    return requestJson<BenchmarkReport>("/reports/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  // Harbor v0.25.x Packaging & Agent Validation
  getHarborEnvironment(): Promise<HarborEnvironmentStatus> {
    return requestJson<HarborEnvironmentStatus>("/harbor/environment");
  },

  listHarborPackages(repoId: string): Promise<HarborTaskPackage[]> {
    return requestJson<HarborTaskPackage[]>(`/harbor/packages/${repoId}`);
  },

  createHarborPackage(payload: {
    repository_id: string;
    task_id: string;
    solution_id: string;
    test_suite_id: string;
    license_name?: string;
  }): Promise<HarborTaskPackage> {
    return requestJson<HarborTaskPackage>("/harbor/packages", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  createHarborPackagesBatch(payload: {
    repository_id: string;
    task_ids?: string[];
    license_name?: string;
  }): Promise<HarborTaskPackage[]> {
    return requestJson<HarborTaskPackage[]>("/harbor/packages/batch", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getHarborPackageDownloadUrl(packageId: string): string {
    return `${getApiBaseUrl()}/harbor/package/${packageId}/download`;
  },

  getHarborBatchDownloadUrl(repoId: string): string {
    return `${getApiBaseUrl()}/harbor/packages/${repoId}/download`;
  },

  listHarborValidations(repoId: string): Promise<HarborValidationReport[]> {
    return requestJson<HarborValidationReport[]>(`/harbor/validations/${repoId}`);
  },

  validateHarborPackage(payload: {
    package_id: string;
    modes?: HarborAgentMode[];
    timeout_seconds?: number;
  }): Promise<HarborValidationReport> {
    return requestJson<HarborValidationReport>("/harbor/validate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getHackathonReport(repoId: string): Promise<HackathonReportResponse> {
    return requestJson<HackathonReportResponse>(`/harbor/report/${repoId}`);
  },

  getHackathonReportMarkdownUrl(repoId: string): string {
    return `${getApiBaseUrl()}/harbor/report/${repoId}/markdown`;
  },
};
