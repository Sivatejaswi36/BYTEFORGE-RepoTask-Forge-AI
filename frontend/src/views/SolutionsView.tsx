import { useState } from "react";
import { ApiClientError, apiClient } from "../services/apiClient";
import type { CodingTask, HealthResponse, ReferenceSolution, Repository } from "../types/api";
import {
  EmptyState,
  ErrorBanner,
  LLMUnconfiguredBanner,
  LoadingState,
  SectionHeader,
  StatusBadge,
} from "../components/ui";

interface SolutionsViewProps {
  health: HealthResponse | null;
  selectedRepo: Repository | null;
  tasks: CodingTask[];
  solutions: ReferenceSolution[];
  loading: boolean;
  onSolutionGenerated: (solution: ReferenceSolution) => void;
}

export function SolutionsView({
  health,
  selectedRepo,
  tasks,
  solutions,
  loading,
  onSolutionGenerated,
}: SolutionsViewProps) {
  const [taskId, setTaskId] = useState<string>("");
  const [includeExplanation, setIncludeExplanation] = useState(true);
  const [maxFilesTouched, setMaxFilesTouched] = useState(15);
  const [selectedSolutionId, setSelectedSolutionId] = useState<string>("");
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<ApiClientError | string | null>(null);

  const effectiveTaskId = tasks.some((t) => t.id === taskId) ? taskId : (tasks[0]?.id ?? "");
  const activeSolution = solutions.find((s) => s.id === selectedSolutionId) ?? solutions[0] ?? null;

  const handleGenerate = async () => {
    if (!selectedRepo || !effectiveTaskId) return;
    setError(null);
    setGenerating(true);
    try {
      const resp = await apiClient.generateSolution({
        repository_id: selectedRepo.id,
        task_id: effectiveTaskId,
        include_explanation: includeExplanation,
        max_files_touched: maxFilesTouched,
      });
      onSolutionGenerated(resp.solution);
      setSelectedSolutionId(resp.solution.id);
    } catch (err) {
      setError(
        err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Solution generation failed"
      );
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Reference Solutions"
        subtitle="Generate proposed implementation diffs stored separately—original uploaded repositories are never modified."
      />

      <LLMUnconfiguredBanner health={health} />

      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
        <div className="grid gap-4 md:grid-cols-3">
          <div className="md:col-span-2">
            <label htmlFor="solution-task-select" className="block text-xs font-medium text-slate-300">
              Target Coding Task
            </label>
            <select
              id="solution-task-select"
              value={effectiveTaskId}
              onChange={(e) => setTaskId(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 text-xs text-slate-100"
            >
              {tasks.length === 0 ? (
                <option value="">No tasks available</option>
              ) : (
                tasks.map((task) => (
                  <option key={task.id} value={task.id}>
                    {task.title} ({task.difficulty})
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label htmlFor="max-files-input" className="block text-xs font-medium text-slate-300">
              Max Files Touched
            </label>
            <input
              id="max-files-input"
              type="number"
              min={1}
              max={100}
              value={maxFilesTouched}
              onChange={(e) => setMaxFilesTouched(Math.max(1, Math.min(100, Number(e.target.value) || 15)))}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100"
            />
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-4">
          <label className="inline-flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={includeExplanation}
              onChange={(e) => setIncludeExplanation(e.target.checked)}
              className="rounded border-slate-700 bg-[#070b14]"
            />
            Include architectural explanation
          </label>

          <button
            type="button"
            disabled={!selectedRepo || !effectiveTaskId || generating}
            onClick={() => void handleGenerate()}
            className="rounded-lg bg-gradient-to-r from-blue-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white hover:from-blue-500 hover:to-violet-500 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {generating ? "Generating Reference Solution..." : "Generate Solution"}
          </button>
        </div>
      </section>

      {!selectedRepo ? (
        <EmptyState
          title="Select a repository first"
          description="Select an ingested repository to inspect or generate proposed reference solutions."
        />
      ) : loading ? (
        <LoadingState label="Loading reference solutions..." />
      ) : solutions.length === 0 ? (
        <EmptyState
          title="No reference solutions generated yet"
          description="Generate a CodingTask first, then synthesize a proposed ReferenceSolution here."
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
          <section className="space-y-2.5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Proposed Solutions ({solutions.length})
            </h3>
            {solutions.map((sol) => {
              const active = activeSolution?.id === sol.id;
              return (
                <button
                  key={sol.id}
                  type="button"
                  onClick={() => setSelectedSolutionId(sol.id)}
                  className={`w-full rounded-xl border p-3.5 text-left transition ${
                    active
                      ? "border-blue-500/60 bg-blue-500/15"
                      : "border-slate-800 bg-[#0c1220] hover:border-slate-700"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <StatusBadge tone="amber">PROPOSED PATCH</StatusBadge>
                    <span className="font-mono text-[11px] text-slate-400">
                      {sol.patches.length} file(s)
                    </span>
                  </div>
                  <p className="mt-2 line-clamp-2 text-xs font-medium text-slate-100">{sol.summary}</p>
                  <p className="mt-1 font-mono text-[11px] text-slate-500">{sol.model_identifier}</p>
                </button>
              );
            })}
          </section>

          {activeSolution && (
            <article className="space-y-4 rounded-xl border border-slate-800 bg-[#0c1220] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge tone="amber">Proposed Change — Original Repo Untouched</StatusBadge>
                  <StatusBadge tone="blue">{activeSolution.model_identifier}</StatusBadge>
                </div>
                <code className="font-mono text-[11px] text-slate-500">
                  SHA-256: {activeSolution.patch_sha256.slice(0, 12)}...
                </code>
              </div>

              <div>
                <h3 className="text-sm font-semibold text-white">Summary</h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-300">{activeSolution.summary}</p>
                {activeSolution.explanation && (
                  <p className="mt-2 rounded-lg border border-slate-800 bg-[#070b14] p-3 text-xs leading-relaxed text-slate-300">
                    {activeSolution.explanation}
                  </p>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <span className="text-slate-400">Addressed Requirements:</span>
                {activeSolution.addressed_requirement_ids.map((reqId) => (
                  <StatusBadge key={reqId} tone="violet">
                    {reqId}
                  </StatusBadge>
                ))}
              </div>

              <div className="space-y-3">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Proposed File Changes ({activeSolution.patches.length})
                </h4>
                {activeSolution.patches.map((patch) => (
                  <div key={patch.path} className="overflow-hidden rounded-lg border border-slate-800 bg-[#070b14]">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-3 py-2">
                      <code className="font-mono text-xs text-blue-300">{patch.path}</code>
                      <div className="flex items-center gap-2 font-mono text-[11px]">
                        <StatusBadge tone="neutral">{patch.operation}</StatusBadge>
                        <span className="text-emerald-400">+{patch.lines_added}</span>
                        <span className="text-rose-400">-{patch.lines_removed}</span>
                      </div>
                    </div>
                    <pre className="max-h-72 overflow-auto p-3 font-mono text-[11px] leading-relaxed text-slate-200">
                      {patch.unified_diff}
                    </pre>
                  </div>
                ))}
              </div>
            </article>
          )}
        </div>
      )}
    </div>
  );
}
