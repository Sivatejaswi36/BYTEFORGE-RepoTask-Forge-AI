import { useState } from "react";
import { ApiClientError, apiClient } from "../services/apiClient";
import type {
  CodingTask,
  HealthResponse,
  ReferenceSolution,
  RegressionReport,
  Repository,
} from "../types/api";
import {
  EmptyState,
  ErrorBanner,
  ExecutionUnavailableBanner,
  LoadingState,
  SectionHeader,
  StatusBadge,
} from "../components/ui";

interface RegressionViewProps {
  health: HealthResponse | null;
  selectedRepo: Repository | null;
  tasks: CodingTask[];
  solutions: ReferenceSolution[];
  regressions: RegressionReport[];
  loading: boolean;
  onRegressionCreated: (report: RegressionReport) => void;
}

export function RegressionView({
  health,
  selectedRepo,
  tasks,
  solutions,
  regressions,
  loading,
  onRegressionCreated,
}: RegressionViewProps) {
  const [taskId, setTaskId] = useState("");
  const [solutionId, setSolutionId] = useState("");
  const [timeoutSeconds, setTimeoutSeconds] = useState(180);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<ApiClientError | string | null>(null);

  const effectiveTaskId = tasks.some((t) => t.id === taskId) ? taskId : (tasks[0]?.id ?? "");
  const taskSolutions = solutions.filter((s) => s.task_id === effectiveTaskId);
  const effectiveSolId = taskSolutions.some((s) => s.id === solutionId)
    ? solutionId
    : (taskSolutions[0]?.id ?? "");

  const handleRunRegression = async () => {
    if (!selectedRepo || !effectiveTaskId || !effectiveSolId) return;
    setError(null);
    setRunning(true);
    try {
      const report = await apiClient.runRegression({
        repository_id: selectedRepo.id,
        task_id: effectiveTaskId,
        solution_id: effectiveSolId,
        timeout_seconds: timeoutSeconds,
      });
      onRegressionCreated(report);
    } catch (err) {
      setError(err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Regression check failed");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Regression Testing"
        subtitle="Compare existing repository test suites before and after applying proposed solutions in isolated containers."
      />

      <ExecutionUnavailableBanner
        dockerAvailable={Boolean(health?.docker_available)}
        backendConnected={health !== null}
      />

      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
        <div className="grid gap-4 md:grid-cols-3">
          <div>
            <label htmlFor="reg-task-select" className="block text-xs font-medium text-slate-300">
              Coding Task
            </label>
            <select
              id="reg-task-select"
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
            <label htmlFor="reg-sol-select" className="block text-xs font-medium text-slate-300">
              Reference Solution
            </label>
            <select
              id="reg-sol-select"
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
            <label htmlFor="reg-timeout-input" className="block text-xs font-medium text-slate-300">
              Timeout (sec)
            </label>
            <input
              id="reg-timeout-input"
              type="number"
              min={5}
              max={900}
              value={timeoutSeconds}
              onChange={(e) => setTimeoutSeconds(Math.max(5, Math.min(900, Number(e.target.value) || 180)))}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100"
            />
          </div>
        </div>

        <div className="mt-4 flex justify-end">
          <button
            type="button"
            disabled={!selectedRepo || !effectiveTaskId || !effectiveSolId || running}
            onClick={() => void handleRunRegression()}
            className="rounded-lg bg-gradient-to-r from-blue-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white hover:from-blue-500 hover:to-violet-500 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {running ? "Running Regression Suite..." : "Run Regression Check"}
          </button>
        </div>
      </section>

      {!selectedRepo ? (
        <EmptyState
          title="Select a repository first"
          description="Select an ingested repository to run or inspect baseline vs. post-patch regression checks."
        />
      ) : loading ? (
        <LoadingState label="Loading regression reports..." />
      ) : regressions.length === 0 ? (
        <EmptyState
          title="No regression checks recorded"
          description="Run a regression check once a repository, task, and reference solution are ready."
        />
      ) : (
        <div className="space-y-4">
          {regressions.map((reg) => (
            <article key={reg.id} className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge tone={reg.regression_detected ? "rose" : "emerald"}>
                    {reg.regression_detected ? "REGRESSION DETECTED" : "NO REGRESSIONS"}
                  </StatusBadge>
                  <StatusBadge tone="blue">Runtime: {reg.runtime_used}</StatusBadge>
                  <StatusBadge tone="neutral">
                    Baseline: {reg.baseline_status} → Post-Patch: {reg.post_patch_status}
                  </StatusBadge>
                </div>
                <time className="font-mono text-[11px] text-slate-500">
                  {new Date(reg.executed_at).toLocaleString()}
                </time>
              </div>

              <div className="mt-4 grid gap-4 md:grid-cols-2">
                <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3 text-xs">
                  <p className="font-semibold text-slate-200">Baseline Metrics</p>
                  <p className="mt-1 font-mono text-[11px] text-slate-400">
                    Total: {reg.baseline_metrics.total_tests} · Passed: {reg.baseline_metrics.passed} · Failed:{" "}
                    {reg.baseline_metrics.failed}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3 text-xs">
                  <p className="font-semibold text-slate-200">Post-Patch Metrics</p>
                  <p className="mt-1 font-mono text-[11px] text-slate-400">
                    Total: {reg.post_patch_metrics.total_tests} · Passed: {reg.post_patch_metrics.passed} · Failed:{" "}
                    {reg.post_patch_metrics.failed}
                  </p>
                </div>
              </div>

              <div className="mt-3 grid gap-3 md:grid-cols-3 text-xs">
                <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                  <p className="font-semibold text-rose-300">
                    Newly Failing ({reg.newly_failing_tests.length})
                  </p>
                  <ul className="mt-1 space-y-1 font-mono text-[11px] text-slate-300">
                    {reg.newly_failing_tests.length === 0 ? (
                      <li className="text-slate-500">None</li>
                    ) : (
                      reg.newly_failing_tests.map((t) => <li key={t}>{t}</li>)
                    )}
                  </ul>
                </div>

                <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                  <p className="font-semibold text-amber-300">
                    Pre-Existing Failures ({reg.pre_existing_failures.length})
                  </p>
                  <ul className="mt-1 space-y-1 font-mono text-[11px] text-slate-300">
                    {reg.pre_existing_failures.length === 0 ? (
                      <li className="text-slate-500">None</li>
                    ) : (
                      reg.pre_existing_failures.map((t) => <li key={t}>{t}</li>)
                    )}
                  </ul>
                </div>

                <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                  <p className="font-semibold text-emerald-300">
                    Newly Passing ({reg.newly_passing_tests.length})
                  </p>
                  <ul className="mt-1 space-y-1 font-mono text-[11px] text-slate-300">
                    {reg.newly_passing_tests.length === 0 ? (
                      <li className="text-slate-500">None</li>
                    ) : (
                      reg.newly_passing_tests.map((t) => <li key={t}>{t}</li>)
                    )}
                  </ul>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
