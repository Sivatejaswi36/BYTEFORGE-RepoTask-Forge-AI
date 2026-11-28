import { useState } from "react";
import { ApiClientError, apiClient } from "../services/apiClient";
import type {
  CodingTask,
  HealthResponse,
  ReferenceSolution,
  Repository,
  TestFramework,
  TestSuite,
} from "../types/api";
import {
  EmptyState,
  ErrorBanner,
  LLMUnconfiguredBanner,
  LoadingState,
  SectionHeader,
  StatusBadge,
} from "../components/ui";

interface TestSuitesViewProps {
  health: HealthResponse | null;
  selectedRepo: Repository | null;
  tasks: CodingTask[];
  solutions: ReferenceSolution[];
  testSuites: TestSuite[];
  loading: boolean;
  defaultFramework: TestFramework;
  onTestSuiteGenerated: (suite: TestSuite) => void;
}

const FRAMEWORKS: TestFramework[] = ["pytest", "unittest", "vitest", "jest", "go_test", "cargo_test"];

export function TestSuitesView({
  health,
  selectedRepo,
  tasks,
  solutions,
  testSuites,
  loading,
  defaultFramework,
  onTestSuiteGenerated,
}: TestSuitesViewProps) {
  const [taskId, setTaskId] = useState("");
  const [solutionId, setSolutionId] = useState("");
  const [framework, setFramework] = useState<TestFramework>(defaultFramework);
  const [includeEdgeCases, setIncludeEdgeCases] = useState(true);
  const [selectedSuiteId, setSelectedSuiteId] = useState("");
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<ApiClientError | string | null>(null);

  const effectiveTaskId = tasks.some((t) => t.id === taskId) ? taskId : (tasks[0]?.id ?? "");
  const taskSolutions = solutions.filter((s) => s.task_id === effectiveTaskId);
  const effectiveSolId = taskSolutions.some((s) => s.id === solutionId) ? solutionId : "";
  const activeSuite = testSuites.find((s) => s.id === selectedSuiteId) ?? testSuites[0] ?? null;

  const handleGenerate = async () => {
    if (!selectedRepo || !effectiveTaskId) return;
    setError(null);
    setGenerating(true);
    try {
      const suite = await apiClient.generateTests({
        repository_id: selectedRepo.id,
        task_id: effectiveTaskId,
        solution_id: effectiveSolId || null,
        framework,
        include_edge_cases: includeEdgeCases,
      });
      onTestSuiteGenerated(suite);
      setSelectedSuiteId(suite.id);
    } catch (err) {
      setError(
        err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Test generation failed"
      );
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Automated Test Suites"
        subtitle="Generate requirement-linked positive, negative, and edge-case tests. Static syntax check is strictly separated from container execution."
      />

      <LLMUnconfiguredBanner health={health} />

      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
        <div className="grid gap-4 md:grid-cols-3">
          <div>
            <label htmlFor="suite-task-select" className="block text-xs font-medium text-slate-300">
              Coding Task
            </label>
            <select
              id="suite-task-select"
              value={effectiveTaskId}
              onChange={(e) => setTaskId(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 text-xs text-slate-100"
            >
              {tasks.length === 0 ? (
                <option value="">No tasks available</option>
              ) : (
                tasks.map((task) => (
                  <option key={task.id} value={task.id}>
                    {task.title}
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label htmlFor="suite-sol-select" className="block text-xs font-medium text-slate-300">
              Associate Reference Solution (optional)
            </label>
            <select
              id="suite-sol-select"
              value={effectiveSolId}
              onChange={(e) => setSolutionId(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 text-xs text-slate-100"
            >
              <option value="">None</option>
              {taskSolutions.map((sol) => (
                <option key={sol.id} value={sol.id}>
                  {sol.summary.slice(0, 55)}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="suite-framework-select" className="block text-xs font-medium text-slate-300">
              Test Framework
            </label>
            <select
              id="suite-framework-select"
              value={framework}
              onChange={(e) => setFramework(e.target.value as TestFramework)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100"
            >
              {FRAMEWORKS.map((fw) => (
                <option key={fw} value={fw}>
                  {fw}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-4">
          <label className="inline-flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={includeEdgeCases}
              onChange={(e) => setIncludeEdgeCases(e.target.checked)}
              className="rounded border-slate-700 bg-[#070b14]"
            />
            Require positive, negative, and edge-case coverage
          </label>

          <button
            type="button"
            disabled={!selectedRepo || !effectiveTaskId || generating}
            onClick={() => void handleGenerate()}
            className="rounded-lg bg-gradient-to-r from-blue-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white hover:from-blue-500 hover:to-violet-500 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {generating ? "Generating Test Suite..." : "Generate Test Suite"}
          </button>
        </div>
      </section>

      {!selectedRepo ? (
        <EmptyState
          title="Select a repository first"
          description="Select an ingested repository to view or generate automated feature test suites."
        />
      ) : loading ? (
        <LoadingState label="Loading test suites..." />
      ) : testSuites.length === 0 ? (
        <EmptyState
          title="No test suites generated yet"
          description="Generate a CodingTask first, then synthesize a requirement-linked TestSuite here."
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
          <section className="space-y-2.5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Test Suites ({testSuites.length})
            </h3>
            {testSuites.map((suite) => {
              const active = activeSuite?.id === suite.id;
              return (
                <button
                  key={suite.id}
                  type="button"
                  onClick={() => setSelectedSuiteId(suite.id)}
                  className={`w-full rounded-xl border p-3.5 text-left transition ${
                    active
                      ? "border-blue-500/60 bg-blue-500/15"
                      : "border-slate-800 bg-[#0c1220] hover:border-slate-700"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <StatusBadge tone="violet">{suite.framework}</StatusBadge>
                    <StatusBadge tone={suite.is_independently_verified ? "emerald" : "amber"}>
                      {suite.is_independently_verified
                        ? "Independently Verified"
                        : `Execution: ${suite.execution_status}`}
                    </StatusBadge>
                  </div>
                  <p className="mt-2 font-mono text-xs text-slate-200">
                    {suite.test_cases.length} cases · {Object.keys(suite.test_files).length} file(s)
                  </p>
                </button>
              );
            })}
          </section>

          {activeSuite && (
            <article className="space-y-4 rounded-xl border border-slate-800 bg-[#0c1220] p-5">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge tone={activeSuite.syntax_validated ? "blue" : "amber"}>
                  Syntax: {activeSuite.syntax_validated ? "Static Check Passed" : "Not Validated"}
                </StatusBadge>
                <StatusBadge tone={activeSuite.is_independently_verified ? "emerald" : "amber"}>
                  Container Execution:{" "}
                  {activeSuite.is_independently_verified
                    ? "Independently Verified"
                    : activeSuite.execution_status.toUpperCase()}
                </StatusBadge>
              </div>

              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Generated Test Cases ({activeSuite.test_cases.length})
                </h4>
                <div className="mt-2 overflow-x-auto rounded-lg border border-slate-800">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#070b14] text-[11px] uppercase text-slate-400">
                      <tr>
                        <th className="px-3 py-2">Test Name</th>
                        <th className="px-3 py-2">Type</th>
                        <th className="px-3 py-2">Requirement</th>
                        <th className="px-3 py-2">Description</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {activeSuite.test_cases.map((tc) => (
                        <tr key={`${tc.file_path}-${tc.name}`}>
                          <td className="px-3 py-2 font-mono text-blue-300">{tc.name}</td>
                          <td className="px-3 py-2">
                            <StatusBadge
                              tone={
                                tc.test_type === "positive"
                                  ? "emerald"
                                  : tc.test_type === "negative"
                                    ? "rose"
                                    : "violet"
                              }
                            >
                              {tc.test_type}
                            </StatusBadge>
                          </td>
                          <td className="px-3 py-2 font-mono text-slate-300">{tc.target_requirement_id}</td>
                          <td className="px-3 py-2 text-slate-300">{tc.description}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="space-y-3">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Generated Test Files
                </h4>
                {Object.entries(activeSuite.test_files).map(([filePath, source]) => (
                  <div key={filePath} className="overflow-hidden rounded-lg border border-slate-800 bg-[#070b14]">
                    <div className="border-b border-slate-800 px-3 py-2 font-mono text-xs text-blue-300">
                      {filePath}
                    </div>
                    <pre className="max-h-72 overflow-auto p-3 font-mono text-[11px] leading-relaxed text-slate-200">
                      {source}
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
