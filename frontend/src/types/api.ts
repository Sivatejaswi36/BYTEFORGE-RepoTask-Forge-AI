/** Strict TypeScript domain & REST API contracts mirroring backend Pydantic schemas. */

export type PhaseStatus =
  | "implemented"
  | "phase1_foundation"
  | "planned_phase2"
  | "planned_phase3"
  | "planned_phase4";

export type TaskDifficulty = "easy" | "medium" | "hard" | "expert";
export type TaskCategory = "feature" | "bugfix" | "refactor" | "performance" | "security";
export type ExecutionStatus = "pending" | "running" | "passed" | "failed" | "timed_out" | "errored";
export type TestFramework = "pytest" | "unittest" | "vitest" | "jest" | "go_test" | "cargo_test";

export interface ServiceCapability {
  module_id: string;
  name: string;
  stage_order: number;
  status: PhaseStatus;
  endpoint: string | null;
  description: string;
}

export interface HealthConfiguration {
  app_name?: string;
  app_env?: string;
  app_version?: string;
  max_upload_bytes?: number;
  max_files_per_repo?: number;
  max_single_file_bytes?: number;
  llm_provider?: string;
  llm_model_configured?: boolean;
  llm_api_key?: string;
  llm_timeout_seconds?: number;
  llm_max_context_chars?: number;
  sandbox_network_disabled?: boolean;
  sandbox_timeout_seconds?: number;
  sandbox_allow_host_execution?: boolean;
  [key: string]: unknown;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  phase: string;
  version: string;
  sandbox_enforced: boolean;
  docker_available: boolean;
  git_available?: boolean;
  harbor_available?: boolean;
  harbor_version?: string | null;
  python_version?: string | null;
  harbor_python_compatible?: boolean;
  configuration: HealthConfiguration;
  timestamp: string;
}

export interface RepositoryFile {
  path: string;
  language: string;
  size_bytes: number;
  sha256: string;
  line_count: number;
  is_test_file: boolean;
  is_binary: boolean;
}

export interface Repository {
  id: string;
  name: string;
  source_type: "archive_upload" | "git_https";
  source_reference: string;
  default_branch: string;
  commit_sha: string | null;
  total_files: number;
  total_bytes: number;
  primary_language: string | null;
  detected_frameworks: string[];
  baseline_verified?: boolean;
  baseline_test_status?: string;
  baseline_test_count?: number;
  baseline_tests?: string[];
  hackathon_approved?: boolean;
  files: RepositoryFile[];
  created_at: string;
}

export interface ApprovedRepositoriesInfo {
  approved_repositories: string[];
  default_click_repo_url: string;
  default_click_base_commit: string;
}

export interface GitCloneRequest {
  name: string;
  source_type: "git_https";
  git_url: string;
  git_ref?: string;
  commit_sha?: string;
  hackathon_mode?: boolean;
  verify_baseline_tests?: boolean;
}

export interface RepositoryUploadResponse {
  repository: Repository;
  accepted_at: string;
}

export interface FileTreeNode {
  name: string;
  path: string;
  node_type: "directory" | "file";
  size_bytes: number;
  language: string | null;
  children: FileTreeNode[];
}

export interface ExcludedFileEntry {
  path: string;
  reason: "binary" | "secret" | "oversized";
}

export interface CodeSymbol {
  name: string;
  kind: "function" | "async_function" | "class" | "method";
  file_path: string;
  line_number: number;
  end_line: number | null;
  parent_name: string | null;
  parameters: string[];
}

export interface FileImport {
  file_path: string;
  module: string;
  names: string[];
  line_number: number;
}

export interface FileParseError {
  file_path: string;
  language: string;
  error_type: string;
  message: string;
}

export interface CodeUnderstandingSummary {
  analyzed_files: number;
  symbols: CodeSymbol[];
  imports: FileImport[];
  parse_errors: FileParseError[];
  unsupported_files: string[];
}

export interface RepositoryAnalysisResponse {
  repository_id: string;
  languages_bytes: Record<string, number>;
  languages_files: Record<string, number>;
  extensions_count: Record<string, number>;
  build_systems: string[];
  test_frameworks: string[];
  test_directories: string[];
  readme_files: string[];
  config_files: string[];
  entrypoints: string[];
  excluded_files: ExcludedFileEntry[];
  file_tree: FileTreeNode | null;
  total_lines: number;
  module_count: number;
  symbol_count: number;
  code_understanding: CodeUnderstandingSummary | null;
  analyzed_at: string;
}

export interface TaskRequirement {
  id: string;
  title: string;
  description: string;
  acceptance_criteria: string[];
  target_files: string[];
  is_mandatory: boolean;
}

export interface TaskQualityScore {
  overall_score: number;
  requirement_clarity: number;
  acceptance_criteria_completeness: number;
  repository_relevance: number;
  testability: number;
  difficulty_consistency: number;
  passed_threshold: boolean;
  reasons: string[];
}

export interface CodingTask {
  id: string;
  repository_id: string;
  title: string;
  problem_statement: string;
  rationale: string;
  category: TaskCategory;
  difficulty: TaskDifficulty;
  requirements: TaskRequirement[];
  affected_paths: string[];
  constraints: string[];
  base_commit_sha: string | null;
  estimated_minutes: number;
  quality_score: TaskQualityScore | null;
  created_at: string;
}

export interface TaskGenerationRequest {
  repository_id: string;
  target_count: number;
  difficulty_filter: TaskDifficulty[];
  category_filter: TaskCategory[];
  focus_paths: string[];
  hackathon_mode?: boolean;
}

export interface TaskGenerationResponse {
  repository_id: string;
  tasks: CodingTask[];
  model_identifier: string;
  generated_at: string;
}

export interface FilePatch {
  path: string;
  operation: "create" | "modify" | "delete";
  unified_diff: string;
  lines_added: number;
  lines_removed: number;
}

export interface ReferenceSolution {
  id: string;
  task_id: string;
  repository_id: string;
  summary: string;
  explanation: string;
  patches: FilePatch[];
  addressed_requirement_ids: string[];
  patch_sha256: string;
  model_identifier: string;
  created_at: string;
}

export interface SolutionGenerationRequest {
  task_id: string;
  repository_id: string;
  include_explanation: boolean;
  max_files_touched: number;
}

export interface SolutionGenerationResponse {
  solution: ReferenceSolution;
  generated_at: string;
}

export interface TestCaseSpec {
  name: string;
  file_path: string;
  target_requirement_id: string;
  test_type: "positive" | "negative" | "edge_case";
  description: string;
}

export interface TestSuite {
  id: string;
  task_id: string;
  repository_id: string;
  solution_id: string | null;
  framework: TestFramework;
  test_files: Record<string, string>;
  test_cases: TestCaseSpec[];
  syntax_validated: boolean;
  execution_status: ExecutionStatus;
  is_independently_verified: boolean;
  model_identifier: string | null;
  created_at: string;
}

export interface TestGenerationRequest {
  task_id: string;
  repository_id: string;
  solution_id?: string | null;
  framework: TestFramework;
  include_edge_cases: boolean;
}

export interface TestExecutionMetrics {
  total_tests: number;
  passed: number;
  failed: number;
  skipped: number;
  errored: number;
  duration_seconds: number;
}

export interface TestCaseResult {
  name: string;
  status: ExecutionStatus;
  duration_seconds: number;
  failure_message: string | null;
}

export interface ValidationResult {
  id: string;
  repository_id: string | null;
  task_id: string;
  solution_id: string;
  test_suite_id: string;
  runtime_used: string;
  sandbox_image: string;
  network_disabled: boolean;
  base_execution_status: ExecutionStatus;
  base_exit_code: number | null;
  base_metrics: TestExecutionMetrics;
  base_stdout: string;
  base_stderr: string;
  solution_execution_status: ExecutionStatus;
  solution_exit_code: number | null;
  solution_metrics: TestExecutionMetrics;
  solution_stdout: string;
  solution_stderr: string;
  case_results: TestCaseResult[];
  is_valid_task: boolean;
  failure_reason: string | null;
  executed_at: string;
}

export interface TaskValidationRequest {
  repository_id?: string;
  task_id: string;
  solution_id: string;
  test_suite_id: string;
  timeout_seconds: number;
}

export interface RegressionReport {
  id: string;
  repository_id: string;
  task_id: string;
  solution_id: string;
  runtime_used: string;
  sandbox_image: string;
  baseline_status: ExecutionStatus;
  baseline_exit_code: number | null;
  baseline_metrics: TestExecutionMetrics;
  post_patch_status: ExecutionStatus;
  post_patch_exit_code: number | null;
  post_patch_metrics: TestExecutionMetrics;
  newly_failing_tests: string[];
  pre_existing_failures: string[];
  newly_passing_tests: string[];
  regression_detected: boolean;
  executed_at: string;
}

export interface RegressionRunRequest {
  repository_id: string;
  task_id: string;
  solution_id: string;
  timeout_seconds: number;
}

export interface BenchmarkReport {
  id: string;
  repository_id: string;
  overall_status: "verified" | "failed" | "incomplete" | "unsupported_runtime";
  status_reasons: string[];
  total_tasks_evaluated: number;
  valid_tasks_count: number;
  regressions_detected_count: number;
  pass_rate: number;
  repository_summary: Record<string, unknown>;
  task_details: Array<Record<string, unknown>>;
  solution_summaries: Array<Record<string, unknown>>;
  validation_results: ValidationResult[];
  regression_reports: RegressionReport[];
  execution_environment: Record<string, unknown>;
  security_configuration: Record<string, unknown>;
  validation_result_ids: string[];
  regression_report_ids: string[];
  markdown_report: string | null;
  generated_at: string;
}

export interface ReportGenerationRequest {
  repository_id: string;
  task_id?: string | null;
  solution_id?: string | null;
  validation_result_ids: string[];
  regression_report_ids: string[];
  format: "json" | "markdown";
}

export interface ApiErrorResponse {
  error: {
    code: string;
    message: string;
    details: Record<string, unknown>;
  };
  request_id: string | null;
  timestamp: string;
}

// Harbor v0.25.x Types
export type HarborAgentMode = "nop" | "oracle";
export type HarborValidationStatus = "passed" | "failed" | "unavailable" | "errored";

export interface HarborPackageValidationResult {
  is_valid: boolean;
  errors: string[];
  warnings: string[];
  checked_files: string[];
  toml_parsed: boolean;
  schema_version: string | null;
  base_commit: string | null;
}

export interface HarborTaskPackage {
  id: string;
  repository_id: string;
  task_id: string;
  solution_id: string;
  test_suite_id: string;
  task_slug: string;
  package_dir: string;
  repo_slug: string;
  base_commit: string;
  fail_to_pass: string[];
  pass_to_pass: string[];
  files: Record<string, string>;
  validation: HarborPackageValidationResult;
  created_at: string;
}

export interface HarborEnvironmentStatus {
  git_available: boolean;
  git_version: string | null;
  docker_available: boolean;
  docker_version: string | null;
  harbor_available: boolean;
  harbor_version: string | null;
  harbor_version_compatible: boolean;
  python_version: string;
  harbor_python_compatible: boolean;
  can_run_harbor: boolean;
  blocking_reasons: string[];
}

export interface HarborAgentModeResult {
  mode: HarborAgentMode;
  command: string[];
  status: HarborValidationStatus;
  expected_reward: number;
  observed_reward: number | null;
  reward_matched: boolean;
  exit_code: number | null;
  stdout: string;
  stderr: string;
  output_dir: string | null;
  error_reason: string | null;
  duration_seconds: number;
}

export interface HarborValidationReport {
  id: string;
  package_id: string;
  task_id: string;
  repository_id: string;
  environment: HarborEnvironmentStatus;
  results: HarborAgentModeResult[];
  overall_status: HarborValidationStatus;
  summary: string;
  executed_at: string;
}

export interface HackathonReportResponse {
  repository_id: string;
  repository_name: string;
  repo_url: string;
  base_commit: string | null;
  baseline_verified: boolean;
  baseline_test_count: number;
  task_count: number;
  feature_only_compliant: boolean;
  distinct_task_count: number;
  package_count: number;
  valid_package_count: number;
  harbor_environment: HarborEnvironmentStatus;
  tasks: Array<Record<string, unknown>>;
  packages: Array<Record<string, unknown>>;
  harbor_validations: HarborValidationReport[];
  markdown_report: string;
  generated_at: string;
}
