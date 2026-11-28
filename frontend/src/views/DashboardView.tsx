import type {
  BenchmarkReport,
  CodingTask,
  HealthResponse,
  ReferenceSolution,
  RegressionReport,
  Repository,
  RepositoryAnalysisResponse,
  TestSuite,
  ValidationResult,
} from "../types/api";
import type { NavSection } from "../components/Layout";
import {
  EmptyState,
  ExecutionUnavailableBanner,
  MetricCard,
  SectionHeader,
  StatusBadge,
} from "../components/ui";

interface DashboardViewProps {
  health: HealthResponse | null;
  repositories: Repository[];
  selectedRepo: Repository | null;
  analysis: RepositoryAnalysisResponse | null;
  tasks: CodingTask[];
  solutions: ReferenceSolution[];
  testSuites: TestSuite[];
  validations: ValidationResult[];
  regressions: RegressionReport[];
  reports: BenchmarkReport[];
  analyzing: boolean;
  onAnalyzeSelected: () => void;
  onNavigate: (section: NavSection) => void;
}

interface ActivityEntry {
  id: string;
  kind: string;
  label: string;
  timestamp: string;
}

export function DashboardView({
  health,
  repositories,
  selectedRepo,
  analysis,
  tasks,
  solutions,
  testSuites,
  validations,
  regressions,
  reports,
  analyzing,
  onAnalyzeSelected,
  onNavigate,
}: DashboardViewProps) {
  const validTasksCount = validations.filter((v) => v.is_valid_task).length;
  const failedValidationsCount = validations.filter((v) => !v.is_valid_task).length;
  const llmConfigured =
    Boolean(health?.configuration?.llm_provider) &&
    health?.configuration?.llm_provider !== "unconfigured" &&
    Boolean(health?.configuration?.llm_model_configured);

  const activities: ActivityEntry[] = [
    ...repositories.map((r) => ({
      id: `repo-${r.id}`,
      kind: "Repository",
      label: `Ingested ${r.name} (${r.total_files} files)`,
      timestamp: r.created_at,
    })),
    ...tasks.map((t) => ({
      id: `task-${t.id}`,
      kind: "Task",
      label: `Generated task: ${t.title}`,
      timestamp: t.created_at,
    })),
    ...testSuites.map((s) => ({
      id: `suite-${s.id}`,
      kind: "Test Suite",
      label: `Generated ${s.framework} suite (${s.test_cases.length} cases, ${s.execution_status})`,
      timestamp: s.created_at,
    })),
    ...validations.map((v) => ({
      id: `val-${v.id}`,
      kind: "Validation",
      label: `Validation ${v.is_valid_task ? "verified" : "failed"} (${v.solution_execution_status})`,
      timestamp: v.executed_at,
    })),
    ...regressions.map((reg) => ({
      id: `reg-${reg.id}`,
      kind: "Regression",
      label: reg.regression_detected
        ? `Regression detected (${reg.newly_failing_tests.length} newly failing)`
        : "Regression check passed with 0 newly failing tests",
      timestamp: reg.executed_at,
    })),
    ...reports.map((rep) => ({
      id: `rep-${rep.id}`,
      kind: "Report",
      label: `Compiled verification report (${rep.overall_status})`,
      timestamp: rep.generated_at,
    })),
  ]
    .sort((a, b) => b.timestamp.localeCompare(a.timestamp))
    .slice(0, 10);

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Platform Dashboard"
        subtitle="Live operational overview sourced directly from FastAPI persistence."
        actions={
          <>
            <button
              type="button"
              onClick={() => onNavigate("repositories")}
              className="rounded-lg border border-blue-500/40 bg-blue-600/20 px-3.5 py-2 text-xs font-semibold text-blue-200 hover:bg-blue-600/30"
            >
              Upload Repository
            </button>
            <button
              type="button"
              disabled={!selectedRepo || analyzing}
              onClick={onAnalyzeSelected}
              className="rounded-lg border border-violet-500/40 bg-violet-600/20 px-3.5 py-2 text-xs font-semibold text-violet-200 hover:bg-violet-600/30 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {analyzing ? "Analyzing..." : "Analyze Selected Repo"}
            </button>
          </>
        }
      />

      <ExecutionUnavailableBanner
        dockerAvailable={Boolean(health?.docker_available)}
        backendConnected={health !== null}
      />

      {/* End-to-End Evaluation Workflow */}
      <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-100">Repository Analysis & Task Factory Workflow</h3>
            <p className="mt-0.5 text-xs text-slate-400">
              {selectedRepo
                ? `Tracking live pipeline state for '${selectedRepo.name}'.`
                : "Upload a ZIP archive to begin the end-to-end engineering workflow."}
            </p>
          </div>
          <span className="font-mono text-[11px] text-slate-400">
            7 Stages · Zero Host Execution
          </span>
        </div>
        <div className="mt-4 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-7">
          {[
            {
              step: "1. ZIP / Click Git",
              done: repositories.length > 0,
              detail: repositories.length > 0 ? `${repositories.length} repo(s)` : "Pending",
              target: "repositories" as NavSection,
            },
            {
              step: "2. Static Analysis",
              done: analysis !== null,
              detail: analysis ? `${analysis.symbol_count} symbols` : "Pending",
              target: "repositories" as NavSection,
            },
            {
              step: "3. Task Synthesis",
              done: tasks.length > 0,
              detail: tasks.length > 0 ? `${tasks.length} task(s)` : llmConfigured ? "Ready" : "Needs LLM",
              target: "tasks" as NavSection,
            },
            {
              step: "4. Solutions & Tests",
              done: solutions.length > 0 && testSuites.length > 0,
              detail: `${solutions.length} sol · ${testSuites.length} suites`,
              target: "solutions" as NavSection,
            },
            {
              step: "5. Harbor v0.25",
              done: solutions.length > 0 && testSuites.length > 0,
              detail: "Package & ZIP",
              target: "harbor" as NavSection,
            },
            {
              step: "6. Sandbox Runs",
              done: validations.length > 0 || regressions.length > 0,
              detail: health?.docker_available
                ? `${validations.length} val · ${regressions.length} reg`
                : "Docker needed",
              target: "validation" as NavSection,
            },
            {
              step: "7. Final Report",
              done: reports.length > 0,
              detail: reports.length > 0 ? `${reports.length} report(s)` : "Pending",
              target: "reports" as NavSection,
            },
          ].map((stage) => (
            <button
              key={stage.step}
              type="button"
              onClick={() => onNavigate(stage.target)}
              className={`rounded-lg border p-3 text-left transition ${
                stage.done
                  ? "border-emerald-500/40 bg-emerald-500/10 hover:border-emerald-400/60"
                  : "border-slate-800 bg-[#070b14] hover:border-slate-700"
              }`}
            >
              <p className="text-xs font-semibold text-slate-100">{stage.step}</p>
              <p className="mt-1 font-mono text-[11px] text-slate-400">{stage.detail}</p>
            </button>
          ))}
        </div>
      </section>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Ingested Repositories"
          value={repositories.length}
          hint={selectedRepo ? `Active: ${selectedRepo.name}` : "No repository selected"}
          accent="blue"
        />
        <MetricCard
          label="Generated Tasks (Active Repo)"
          value={tasks.length}
          hint={llmConfigured ? `LLM: ${String(health?.configuration?.llm_provider)}` : "LLM not configured"}
          accent="violet"
        />
        <MetricCard
          label="Validations (Active Repo)"
          value={`${validTasksCount} / ${validations.length}`}
          hint={
            validations.length === 0
              ? "No validation runs executed"
              : `${failedValidationsCount} failed or incomplete`
          }
          accent={validTasksCount > 0 ? "emerald" : "amber"}
        />
        <MetricCard
          label="Execution Runtime"
          value={health ? (health.docker_available ? "READY" : "UNAVAILABLE") : "OFFLINE"}
          hint="Host execution permanently disabled"
          accent={health?.docker_available ? "emerald" : "rose"}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5 lg:col-span-2">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-100">Recent Platform Activity</h3>
            <span className="font-mono text-[11px] text-slate-500">
              {activities.length} {activities.length === 1 ? "event" : "events"}
            </span>
          </div>
          {activities.length === 0 ? (
            <div className="mt-4">
              <EmptyState
                title="No activity recorded yet"
                description="Upload a repository ZIP archive to inspect its structure, generate coding tasks, and run validations."
                action={
                  <button
                    type="button"
                    onClick={() => onNavigate("repositories")}
                    className="rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-500"
                  >
                    Go to Repositories
                  </button>
                }
              />
            </div>
          ) : (
            <ul className="mt-4 divide-y divide-slate-800/80">
              {activities.map((entry) => (
                <li key={entry.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-xs">
                  <div className="flex items-center gap-2.5">
                    <StatusBadge tone="blue">{entry.kind}</StatusBadge>
                    <span className="text-slate-200">{entry.label}</span>
                  </div>
                  <time className="font-mono text-[11px] text-slate-500">
                    {new Date(entry.timestamp).toLocaleString()}
                  </time>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
          <h3 className="text-sm font-semibold text-slate-100">Readiness & Security</h3>
          <dl className="mt-4 space-y-3 text-xs">
            <div className="flex items-center justify-between border-b border-slate-800/70 pb-2">
              <dt className="text-slate-400">API Phase</dt>
              <dd className="font-mono text-slate-200">{health?.phase ?? "Offline"}</dd>
            </div>
            <div className="flex items-center justify-between border-b border-slate-800/70 pb-2">
              <dt className="text-slate-400">LLM Provider</dt>
              <dd>
                <StatusBadge tone={llmConfigured ? "emerald" : "amber"}>
                  {String(health?.configuration?.llm_provider ?? "unknown")}
                </StatusBadge>
              </dd>
            </div>
            <div className="flex items-center justify-between border-b border-slate-800/70 pb-2">
              <dt className="text-slate-400">Container Network</dt>
              <dd className="font-mono text-emerald-300">
                {health?.configuration?.sandbox_network_disabled ? "--network=none" : "Check Settings"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-slate-400">Test Suites (Active Repo)</dt>
              <dd className="font-mono text-slate-200">{testSuites.length}</dd>
            </div>
          </dl>
        </section>
      </div>
    </div>
  );
}
