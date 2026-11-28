import { useState } from "react";
import { ApiClientError, apiClient } from "../services/apiClient";
import type {
  BenchmarkReport,
  RegressionReport,
  Repository,
  ValidationResult,
} from "../types/api";
import { EmptyState, ErrorBanner, LoadingState, SectionHeader, StatusBadge } from "../components/ui";

interface ReportsViewProps {
  selectedRepo: Repository | null;
  validations: ValidationResult[];
  regressions: RegressionReport[];
  reports: BenchmarkReport[];
  loading: boolean;
  onReportGenerated: (report: BenchmarkReport) => void;
}

export function ReportsView({
  selectedRepo,
  validations,
  regressions,
  reports,
  loading,
  onReportGenerated,
}: ReportsViewProps) {
  const [selectedValidationIds, setSelectedValidationIds] = useState<string[]>([]);
  const [selectedRegressionIds, setSelectedRegressionIds] = useState<string[]>([]);
  const [format, setFormat] = useState<"json" | "markdown">("json");
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<ApiClientError | string | null>(null);

  const toggleId = (id: string, list: string[], setter: (next: string[]) => void) => {
    setter(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  };

  const handleGenerate = async () => {
    if (!selectedRepo) return;
    setError(null);
    setGenerating(true);
    try {
      const report = await apiClient.generateReport({
        repository_id: selectedRepo.id,
        validation_result_ids: selectedValidationIds,
        regression_report_ids: selectedRegressionIds,
        format,
      });
      onReportGenerated(report);
    } catch (err) {
      setError(err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Report generation failed");
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Verification & Hackathon Reports"
        subtitle="Compile audit-ready JSON or Markdown reports strictly from recorded validation, regression, and Harbor v0.25.x runs."
        actions={
          selectedRepo ? (
            <a
              href={apiClient.getHackathonReportMarkdownUrl(selectedRepo.id)}
              className="rounded-lg border border-violet-500/40 bg-violet-600/20 px-3.5 py-2 text-xs font-semibold text-violet-200 hover:bg-violet-600/30"
            >
              Download Hackathon Report (.md)
            </a>
          ) : undefined
        }
      />

      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <p className="text-xs font-medium text-slate-300">
              Validation Results to Include ({validations.length} available)
            </p>
            <div className="mt-2 max-h-36 space-y-1.5 overflow-auto rounded-lg border border-slate-800 bg-[#070b14] p-2.5 text-xs">
              {validations.length === 0 ? (
                <p className="text-slate-500">No validations yet (report will be marked incomplete).</p>
              ) : (
                validations.map((v) => (
                  <label key={v.id} className="flex items-center gap-2 text-slate-300">
                    <input
                      type="checkbox"
                      checked={selectedValidationIds.includes(v.id)}
                      onChange={() => toggleId(v.id, selectedValidationIds, setSelectedValidationIds)}
                    />
                    <span className="font-mono text-[11px]">
                      {v.id.slice(0, 8)} — {v.is_valid_task ? "valid" : "failed"}
                    </span>
                  </label>
                ))
              )}
            </div>
          </div>

          <div>
            <p className="text-xs font-medium text-slate-300">
              Regression Reports to Include ({regressions.length} available)
            </p>
            <div className="mt-2 max-h-36 space-y-1.5 overflow-auto rounded-lg border border-slate-800 bg-[#070b14] p-2.5 text-xs">
              {regressions.length === 0 ? (
                <p className="text-slate-500">No regressions yet.</p>
              ) : (
                regressions.map((r) => (
                  <label key={r.id} className="flex items-center gap-2 text-slate-300">
                    <input
                      type="checkbox"
                      checked={selectedRegressionIds.includes(r.id)}
                      onChange={() => toggleId(r.id, selectedRegressionIds, setSelectedRegressionIds)}
                    />
                    <span className="font-mono text-[11px]">
                      {r.id.slice(0, 8)} — {r.regression_detected ? "regression" : "clean"}
                    </span>
                  </label>
                ))
              )}
            </div>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-2 text-xs">
            <label htmlFor="report-format-select" className="text-slate-300">
              Output Format
            </label>
            <select
              id="report-format-select"
              value={format}
              onChange={(e) => setFormat(e.target.value as "json" | "markdown")}
              className="rounded-lg border border-slate-700 bg-[#070b14] px-3 py-1.5 font-mono text-xs text-slate-100"
            >
              <option value="json">JSON</option>
              <option value="markdown">Markdown + JSON</option>
            </select>
          </div>

          <button
            type="button"
            disabled={!selectedRepo || generating}
            onClick={() => void handleGenerate()}
            className="rounded-lg bg-gradient-to-r from-blue-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white hover:from-blue-500 hover:to-violet-500 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {generating ? "Generating Report..." : "Generate Report"}
          </button>
        </div>
      </section>

      {!selectedRepo ? (
        <EmptyState
          title="Select a repository first"
          description="Select an ingested repository to compile or review verification reports."
        />
      ) : loading ? (
        <LoadingState label="Loading reports..." />
      ) : reports.length === 0 ? (
        <EmptyState
          title="No reports generated yet"
          description="Select validation/regression records above and click Generate Report."
        />
      ) : (
        <div className="space-y-4">
          {reports.map((rep) => (
            <article key={rep.id} className="space-y-3 rounded-xl border border-slate-800 bg-[#0c1220] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge
                    tone={
                      rep.overall_status === "verified"
                        ? "emerald"
                        : rep.overall_status === "failed"
                          ? "rose"
                          : "amber"
                    }
                  >
                    STATUS: {rep.overall_status.toUpperCase()}
                  </StatusBadge>
                  <StatusBadge tone="blue">
                    Valid: {rep.valid_tasks_count}/{rep.total_tasks_evaluated} (
                    {(rep.pass_rate * 100).toFixed(1)}%)
                  </StatusBadge>
                  <StatusBadge tone={rep.regressions_detected_count > 0 ? "rose" : "neutral"}>
                    Regressions: {rep.regressions_detected_count}
                  </StatusBadge>
                </div>
                <time className="font-mono text-[11px] text-slate-500">
                  {new Date(rep.generated_at).toLocaleString()}
                </time>
              </div>

              {rep.status_reasons.length > 0 && (
                <ul className="space-y-1 rounded-lg border border-slate-800 bg-[#070b14] p-3 text-xs text-slate-300">
                  {rep.status_reasons.map((reason) => (
                    <li key={reason}>• {reason}</li>
                  ))}
                </ul>
              )}

              <div className="grid gap-3 md:grid-cols-2 text-xs">
                <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                  <p className="font-semibold text-slate-200">Execution Environment</p>
                  <pre className="mt-1.5 overflow-auto font-mono text-[11px] text-slate-400">
                    {JSON.stringify(rep.execution_environment, null, 2)}
                  </pre>
                </div>
                <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                  <p className="font-semibold text-slate-200">Security Configuration</p>
                  <pre className="mt-1.5 overflow-auto font-mono text-[11px] text-slate-400">
                    {JSON.stringify(rep.security_configuration, null, 2)}
                  </pre>
                </div>
              </div>

              {rep.markdown_report && (
                <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                  <p className="text-xs font-semibold text-slate-200">Markdown Export</p>
                  <pre className="mt-2 overflow-auto font-mono text-[11px] text-slate-300">
                    {rep.markdown_report}
                  </pre>
                </div>
              )}
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
