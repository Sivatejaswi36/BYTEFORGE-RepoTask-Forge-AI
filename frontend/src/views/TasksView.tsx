import { useState } from "react";
import { ApiClientError, apiClient } from "../services/apiClient";
import type {
  CodingTask,
  HealthResponse,
  Repository,
  TaskCategory,
  TaskDifficulty,
} from "../types/api";
import {
  EmptyState,
  ErrorBanner,
  LLMUnconfiguredBanner,
  LoadingState,
  SectionHeader,
  StatusBadge,
} from "../components/ui";

interface TasksViewProps {
  health: HealthResponse | null;
  selectedRepo: Repository | null;
  tasks: CodingTask[];
  loading: boolean;
  defaultTargetCount: number;
  onTasksGenerated: (created: CodingTask[]) => void;
}

const DIFFICULTIES: TaskDifficulty[] = ["easy", "medium", "hard", "expert"];
const CATEGORIES: TaskCategory[] = ["feature", "bugfix", "refactor", "performance", "security"];

export function TasksView({
  health,
  selectedRepo,
  tasks,
  loading,
  defaultTargetCount,
  onTasksGenerated,
}: TasksViewProps) {
  const [targetCount, setTargetCount] = useState<number>(defaultTargetCount);
  const [hackathonMode, setHackathonMode] = useState<boolean>(true);
  const [difficultyFilter, setDifficultyFilter] = useState<TaskDifficulty[]>([]);
  const [categoryFilter, setCategoryFilter] = useState<TaskCategory[]>([]);
  const [focusPathsText, setFocusPathsText] = useState<string>("");
  const [selectedTaskId, setSelectedTaskId] = useState<string>("");
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<ApiClientError | string | null>(null);

  const activeTask = tasks.find((t) => t.id === selectedTaskId) ?? tasks[0] ?? null;

  const toggleDifficulty = (value: TaskDifficulty) => {
    setDifficultyFilter((prev) =>
      prev.includes(value) ? prev.filter((item) => item !== value) : [...prev, value]
    );
  };

  const toggleCategory = (value: TaskCategory) => {
    setCategoryFilter((prev) =>
      prev.includes(value) ? prev.filter((item) => item !== value) : [...prev, value]
    );
  };

  const handleGenerate = async () => {
    if (!selectedRepo) return;
    setError(null);
    setGenerating(true);
    try {
      const focusPaths = focusPathsText
        .split(",")
        .map((p) => p.trim())
        .filter(Boolean);
      const response = await apiClient.generateTasks({
        repository_id: selectedRepo.id,
        target_count: hackathonMode ? 5 : targetCount,
        difficulty_filter: difficultyFilter,
        category_filter: hackathonMode ? ["feature"] : categoryFilter,
        focus_paths: focusPaths,
        hackathon_mode: hackathonMode,
      });
      onTasksGenerated(response.tasks);
      if (response.tasks[0]) {
        setSelectedTaskId(response.tasks[0].id);
      }
    } catch (err) {
      setError(err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Task generation failed");
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="AI Task Generator"
        subtitle="Synthesize repository-grounded coding tasks with rubric quality evaluation."
      />

      <LLMUnconfiguredBanner health={health} />

      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      {/* Generation Controls */}
      <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-violet-500/30 bg-violet-500/10 px-3.5 py-2.5 text-xs">
          <div>
            <span className="font-semibold text-violet-200">Innodata Hackathon Mode: </span>
            <span className="text-slate-300">
              Enforces exactly 5 substantively distinct feature tasks and rejects bugfix-only outputs.
            </span>
          </div>
          <label className="flex items-center gap-2 font-medium text-violet-100">
            <input
              type="checkbox"
              checked={hackathonMode}
              onChange={(e) => {
                const enabled = e.target.checked;
                setHackathonMode(enabled);
                if (enabled) {
                  setTargetCount(5);
                  setCategoryFilter(["feature"]);
                }
              }}
            />
            Enforce 5-Task Feature Compliance
          </label>
        </div>

        <div className="grid gap-4 md:grid-cols-3">
          <div>
            <label htmlFor="task-count-input" className="block text-xs font-medium text-slate-300">
              Target Task Count ({hackathonMode ? "locked to 5" : "1–20"})
            </label>
            <input
              id="task-count-input"
              type="number"
              min={1}
              max={20}
              disabled={hackathonMode}
              value={hackathonMode ? 5 : targetCount}
              onChange={(e) => setTargetCount(Math.max(1, Math.min(20, Number(e.target.value) || 1)))}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100 disabled:opacity-60"
            />
          </div>

          <div className="md:col-span-2">
            <label htmlFor="focus-paths-input" className="block text-xs font-medium text-slate-300">
              Focus File Paths (comma-separated, optional)
            </label>
            <input
              id="focus-paths-input"
              type="text"
              value={focusPathsText}
              onChange={(e) => setFocusPathsText(e.target.value)}
              placeholder="e.g. src/auth/tokens.py, src/api/routes.py"
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100 placeholder:text-slate-500"
            />
          </div>
        </div>

        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <div>
            <p className="text-xs font-medium text-slate-300">Difficulty Filter</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {DIFFICULTIES.map((diff) => (
                <button
                  key={diff}
                  type="button"
                  onClick={() => toggleDifficulty(diff)}
                  aria-pressed={difficultyFilter.includes(diff)}
                  className={`rounded-md border px-2.5 py-1 text-xs capitalize transition ${
                    difficultyFilter.includes(diff)
                      ? "border-blue-500 bg-blue-500/20 text-blue-200"
                      : "border-slate-700 bg-[#070b14] text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {diff}
                </button>
              ))}
            </div>
          </div>

          <div>
            <p className="text-xs font-medium text-slate-300">Category Filter</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {CATEGORIES.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => toggleCategory(cat)}
                  aria-pressed={categoryFilter.includes(cat)}
                  className={`rounded-md border px-2.5 py-1 text-xs capitalize transition ${
                    categoryFilter.includes(cat)
                      ? "border-violet-500 bg-violet-500/20 text-violet-200"
                      : "border-slate-700 bg-[#070b14] text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="mt-4 flex justify-end">
          <button
            type="button"
            disabled={!selectedRepo || generating}
            onClick={() => void handleGenerate()}
            className="rounded-lg bg-gradient-to-r from-blue-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white hover:from-blue-500 hover:to-violet-500 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {generating ? "Generating Coding Tasks..." : "Generate Tasks"}
          </button>
        </div>
      </section>

      {!selectedRepo ? (
        <EmptyState
          title="Select a repository first"
          description="Choose an ingested repository from the top navigation bar to generate or inspect coding tasks."
        />
      ) : loading ? (
        <LoadingState label="Loading generated coding tasks..." />
      ) : tasks.length === 0 ? (
        <EmptyState
          title="No coding tasks generated for this repository"
          description="Use the controls above with a configured LLM provider to generate grounded coding tasks."
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
          <section className="space-y-2.5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Generated Tasks ({tasks.length})
            </h3>
            {tasks.map((task) => {
              const active = activeTask?.id === task.id;
              return (
                <button
                  key={task.id}
                  type="button"
                  onClick={() => setSelectedTaskId(task.id)}
                  className={`w-full rounded-xl border p-3.5 text-left transition ${
                    active
                      ? "border-blue-500/60 bg-blue-500/15"
                      : "border-slate-800 bg-[#0c1220] hover:border-slate-700"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <StatusBadge tone="violet">{task.difficulty}</StatusBadge>
                    <StatusBadge tone="blue">{task.category}</StatusBadge>
                    {task.quality_score && (
                      <StatusBadge tone={task.quality_score.passed_threshold ? "emerald" : "amber"}>
                        Quality {(task.quality_score.overall_score * 100).toFixed(0)}%
                      </StatusBadge>
                    )}
                  </div>
                  <h4 className="mt-2 text-xs font-semibold text-slate-100">{task.title}</h4>
                  <p className="mt-1 font-mono text-[11px] text-slate-400">
                    {task.requirements.length} reqs · {task.affected_paths.length} files
                  </p>
                </button>
              );
            })}
          </section>

          {activeTask && (
            <article className="space-y-5 rounded-xl border border-slate-800 bg-[#0c1220] p-5">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge tone="violet">{activeTask.difficulty}</StatusBadge>
                  <StatusBadge tone="blue">{activeTask.category}</StatusBadge>
                  <StatusBadge tone="neutral">Est. {activeTask.estimated_minutes} min</StatusBadge>
                </div>
                <h3 className="mt-2 text-base font-semibold text-white">{activeTask.title}</h3>
                <p className="mt-2 text-xs leading-relaxed text-slate-300">
                  {activeTask.problem_statement}
                </p>
                {activeTask.rationale && (
                  <p className="mt-2 rounded-lg border border-slate-800 bg-[#070b14] p-3 text-xs text-slate-300">
                    <strong className="text-slate-100">Why this matters:</strong> {activeTask.rationale}
                  </p>
                )}
              </div>

              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Affected Files
                </h4>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {activeTask.affected_paths.map((p) => (
                    <code
                      key={p}
                      className="rounded border border-slate-800 bg-[#070b14] px-2 py-1 font-mono text-[11px] text-blue-300"
                    >
                      {p}
                    </code>
                  ))}
                </div>
              </div>

              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Requirements & Acceptance Criteria
                </h4>
                <div className="mt-2 space-y-3">
                  {activeTask.requirements.map((req) => (
                    <div
                      key={req.id}
                      className="rounded-lg border border-slate-800 bg-[#070b14]/80 p-3.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-xs font-semibold text-violet-300">
                          {req.id} — {req.title}
                        </span>
                        {req.is_mandatory && <StatusBadge tone="blue">Mandatory</StatusBadge>}
                      </div>
                      <p className="mt-1 text-xs text-slate-300">{req.description}</p>
                      <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-slate-400">
                        {req.acceptance_criteria.map((crit) => (
                          <li key={crit}>{crit}</li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              </div>

              {activeTask.constraints.length > 0 && (
                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Constraints
                  </h4>
                  <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-slate-300">
                    {activeTask.constraints.map((c) => (
                      <li key={c}>{c}</li>
                    ))}
                  </ul>
                </div>
              )}

              {activeTask.quality_score && (
                <div className="rounded-lg border border-slate-800 bg-[#070b14] p-4">
                  <div className="flex items-center justify-between">
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                      Transparent Task Quality Rubric
                    </h4>
                    <StatusBadge tone={activeTask.quality_score.passed_threshold ? "emerald" : "amber"}>
                      Score: {(activeTask.quality_score.overall_score * 100).toFixed(1)}%
                    </StatusBadge>
                  </div>
                  <div className="mt-3 grid gap-2 font-mono text-[11px] sm:grid-cols-5">
                    <div>Clarity: {(activeTask.quality_score.requirement_clarity * 100).toFixed(0)}%</div>
                    <div>
                      Criteria: {(activeTask.quality_score.acceptance_criteria_completeness * 100).toFixed(0)}%
                    </div>
                    <div>
                      Relevance: {(activeTask.quality_score.repository_relevance * 100).toFixed(0)}%
                    </div>
                    <div>Testability: {(activeTask.quality_score.testability * 100).toFixed(0)}%</div>
                    <div>
                      Difficulty: {(activeTask.quality_score.difficulty_consistency * 100).toFixed(0)}%
                    </div>
                  </div>
                  <ul className="mt-3 space-y-1 text-xs text-slate-400">
                    {activeTask.quality_score.reasons.map((r) => (
                      <li key={r}>• {r}</li>
                    ))}
                  </ul>
                </div>
              )}
            </article>
          )}
        </div>
      )}
    </div>
  );
}
