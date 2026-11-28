import { useState } from "react";
import { ApiClientError, apiClient } from "../services/apiClient";
import type {
  CodingTask,
  ExecutionStatus,
  HealthResponse,
  ReferenceSolution,
  Repository,
  TestSuite,
  ValidationResult,
} from "../types/api";
import {
  EmptyState,
  ErrorBanner,
  ExecutionUnavailableBanner,
  LoadingState,
  SectionHeader,
  StatusBadge,
  type BadgeTone,
} from "../components/ui";

interface ValidationViewProps {
  health: HealthResponse | null;
  selectedRepo: Repository | null;
  tasks: CodingTask[];
  solutions: ReferenceSolution[];
  testSuites: TestSuite[];
  validations: ValidationResult[];
  loading: boolean;
  onValidationCreated: (result: ValidationResult) => void;
}

function statusTone(status: ExecutionStatus): BadgeTone {
  if (status === "passed") return "emerald";
  if (status === "failed") return "rose";
  if (status === "timed_out" || status === "errored") return "amber";
  return "neutral";
}

export function ValidationView({
  health,
  selectedRepo,
  tasks,
  solutions,
  testSuites,
  validations,
  loading,
  onValidationCreated,
}: ValidationViewProps) {
  const [taskId, setTaskId] = useState("");
  const [solutionId, setSolutionId] = useState("");
  const [suiteId, setSuiteId] = useState("");
  const [timeoutSeconds, setTimeoutSeconds] = useState(120);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<ApiClientError | string | null>(null);

  const effectiveTaskId = tasks.some((t) => t.id === taskId) ? taskId : (tasks[0]?.id ?? "");
  const taskSolutions = solutions.filter((s) => s.task_id === effectiveTaskId);
  const taskSuites = testSuites.filter((ts) => ts.task_id === effectiveTaskId);
  const effectiveSolId = taskSolutions.some((s) => s.id === solutionId)
    ? solutionId
    : (taskSolutions[0]?.id ?? "");
  const effectiveSuiteId = taskSuites.some((ts) => ts.id === suiteId)
    ? suiteId
    : (taskSuites[0]?.id ?? "");

  const handleRunValidation = async () => {
    if (!selectedRepo || !effectiveTaskId || !effectiveSolId || !effectiveSuiteId) return;
    setError(null);
    setRunning(true);
    try {
      const res = await apiClient.runValidation({
        repository_id: selectedRepo.id,
        task_id: effectiveTaskId,
        solution_id: effectiveSolId,
        test_suite_id: effectiveSuiteId,
        timeout_seconds: timeoutSeconds,
      });
      onValidationCreated(res);
    } catch (err) {
      setError(err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Validation run failed");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Independent Container Validation"
        subtitle="Verify fail-before-fix on the unmodified repository and pass-after-solution inside isolated --network=none containers."
      />

      <ExecutionUnavailableBanner
        dockerAvailable={Boolean(health?.docker_available)}
        backendConnected={health !== null}
      />

      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
        <div className="grid gap-4 md:grid-cols-4">
          <div>
            <label htmlFor="val-task-select" className="block text-xs font-medium text-slate-300">
              Task
            </label>
            <select
              id="val-task-select"
              value={effectiveTaskId}
              onChange={(e) => setTaskId(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 text-xs text-slate-100"
            >
              {tasks.length === 0 ? (
                <option value="">No tasks</option>
              ) : (
                tasks.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.title}
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label htmlFor="val-sol-select" className="block text-xs font-medium text-slate-300">
              Reference Solution
            </label>
            <select
              id="val-sol-select"
              value={effectiveSolId}
              onChange={(e) => setSolutionId(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 text-xs text-slate-100"
            >
              {taskSolutions.length === 0 ? (
                <option value="">No solutions for task</option>
              ) : (
                taskSolutions.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.summary.slice(0, 45)}
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label htmlFor="val-suite-select" className="block text-xs font-medium text-slate-300">
              Test Suite
            </label>
            <select
              id="val-suite-select"
              value={effectiveSuiteId}
              onChange={(e) => setSuiteId(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 text-xs text-slate-100"
            >
              {taskSuites.length === 0 ? (
                <option value="">No test suites for task</option>
              ) : (
                taskSuites.map((ts) => (
                  <option key={ts.id} value={ts.id}>
                    {ts.framework} ({ts.test_cases.length} cases)
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label htmlFor="val-timeout-input" className="block text-xs font-medium text-slate-300">
              Timeout (sec)
            </label>
            <input
              id="val-timeout-input"
              type="number"
              min={5}
              max={900}
              value={timeoutSeconds}
              onChange={(e) => setTimeoutSeconds(Math.max(5, Math.min(900, Number(e.target.value) || 120)))}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100"
            />
          </div>
        </div>

        <div className="mt-4 flex justify-end">
          <button
            type="button"
            disabled={!selectedRepo || !effectiveTaskId || !effectiveSolId || !effectiveSuiteId || running}
            onClick={() => void handleRunValidation()}
            className="rounded-lg bg-gradient-to-r from-blue-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white hover:from-blue-500 hover:to-violet-500 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {running ? "Running Container Validation..." : "Run Validation"}
          </button>
        </div>
      </section>

      {!selectedRepo ? (
        <EmptyState
          title="Select a repository first"
          description="Choose a repository with generated tasks, solutions, and test suites to inspect or run validations."
        />
      ) : loading ? (
        <LoadingState label="Loading validation history..." />
      ) : validations.length === 0 ? (
        <EmptyState
          title="No validation runs recorded"
          description="No container validations have been executed for this repository yet."
        />
      ) : (
        <div className="space-y-4">
          {validations.map((val) => (
            <article key={val.id} className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge tone={val.is_valid_task ? "emerald" : "rose"}>
                    {val.is_valid_task ? "TASK VERIFIED (FAIL-TO-PASS)" : "VALIDATION FAILED"}
                  </StatusBadge>
                  <StatusBadge tone="blue">Runtime: {val.runtime_used}</StatusBadge>
                  <StatusBadge tone="neutral">Image: {val.sandbox_image}</StatusBadge>
                  <StatusBadge tone={val.network_disabled ? "emerald" : "rose"}>
                    {val.network_disabled ? "Network Disabled" : "Network Enabled"}
                  </StatusBadge>
                </div>
                <time className="font-mono text-[11px] text-slate-500">
                  {new Date(val.executed_at).toLocaleString()}
                </time>
              </div>

              {val.failure_reason && (
                <p className="mt-3 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">
                  {val.failure_reason}
                </p>
              )}

              <div className="mt-4 grid gap-4 md:grid-cols-2">
                <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-200">Base Repository Run</span>
                    <StatusBadge tone={statusTone(val.base_execution_status)}>
                      {val.base_execution_status} (exit {val.base_exit_code ?? "?"})
                    </StatusBadge>
                  </div>
                  <p className="mt-2 font-mono text-[11px] text-slate-400">
                    Passed: {val.base_metrics.passed} · Failed: {val.base_metrics.failed} · Errors:{" "}
                    {val.base_metrics.errored} · Duration: {val.base_metrics.duration_seconds}s
                  </p>
                </div>

                <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-200">Patched Solution Run</span>
                    <StatusBadge tone={statusTone(val.solution_execution_status)}>
                      {val.solution_execution_status} (exit {val.solution_exit_code ?? "?"})
                    </StatusBadge>
                  </div>
                  <p className="mt-2 font-mono text-[11px] text-slate-400">
                    Passed: {val.solution_metrics.passed} · Failed: {val.solution_metrics.failed} · Errors:{" "}
                    {val.solution_metrics.errored} · Duration: {val.solution_metrics.duration_seconds}s
                  </p>
                </div>
              </div>

              {(val.solution_stdout || val.solution_stderr) && (
                <details className="mt-3 rounded-lg border border-slate-800 bg-[#070b14] p-3 text-xs">
                  <summary className="cursor-pointer font-medium text-slate-300">
                    Container Execution Logs (stdout / stderr)
                  </summary>
                  {val.solution_stdout && (
                    <pre className="mt-2 max-h-48 overflow-auto font-mono text-[11px] text-slate-300">
                      {val.solution_stdout}
                    </pre>
                  )}
                  {val.solution_stderr && (
                    <pre className="mt-2 max-h-48 overflow-auto font-mono text-[11px] text-rose-300">
                      {val.solution_stderr}
                    </pre>
                  )}
                </details>
              )}
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
