import { useState } from "react";
import { ApiClientError, apiClient } from "../services/apiClient";
import type {
  CodingTask,
  HarborAgentMode,
  HarborEnvironmentStatus,
  HarborTaskPackage,
  HarborValidationReport,
  ReferenceSolution,
  Repository,
  TestSuite,
} from "../types/api";
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
  SectionHeader,
  StatusBadge,
  type BadgeTone,
} from "../components/ui";

interface HarborViewProps {
  selectedRepo: Repository | null;
  tasks: CodingTask[];
  solutions: ReferenceSolution[];
  testSuites: TestSuite[];
  packages: HarborTaskPackage[];
  harborEnv: HarborEnvironmentStatus | null;
  harborValidations: HarborValidationReport[];
  loading: boolean;
  onPackageCreated: (pkg: HarborTaskPackage) => void;
  onPackagesBatchCreated: (pkgs: HarborTaskPackage[]) => void;
  onValidationRecorded: (report: HarborValidationReport) => void;
}

function harborTone(status: string): BadgeTone {
  if (status === "passed") return "emerald";
  if (status === "failed") return "rose";
  if (status === "unavailable") return "amber";
  return "neutral";
}

export function HarborView({
  selectedRepo,
  tasks,
  solutions,
  testSuites,
  packages,
  harborEnv,
  harborValidations,
  loading,
  onPackageCreated,
  onPackagesBatchCreated,
  onValidationRecorded,
}: HarborViewProps) {
  const [selectedTaskId, setSelectedTaskId] = useState("");
  const [selectedPackageId, setSelectedPackageId] = useState("");
  const [selectedFile, setSelectedFile] = useState("instruction.md");
  const [licenseName, setLicenseName] = useState("BSD-3-Clause");
  const [packaging, setPackaging] = useState(false);
  const [validatingPkgId, setValidatingPkgId] = useState<string | null>(null);
  const [error, setError] = useState<ApiClientError | string | null>(null);

  const effectiveTaskId = tasks.some((t) => t.id === selectedTaskId) ? selectedTaskId : (tasks[0]?.id ?? "");
  const taskSolutions = solutions.filter((s) => s.task_id === effectiveTaskId);
  const taskSuites = testSuites.filter((ts) => ts.task_id === effectiveTaskId);
  const activePackage = packages.find((p) => p.id === selectedPackageId) ?? packages[0] ?? null;

  const packageFiles = activePackage ? Object.keys(activePackage.files).sort() : [];
  const activeFilePath =
    activePackage && activePackage.files[selectedFile] !== undefined
      ? selectedFile
      : (packageFiles[0] ?? "");

  const handlePackageSingle = async () => {
    if (!selectedRepo || !effectiveTaskId || !taskSolutions[0] || !taskSuites[0]) return;
    setError(null);
    setPackaging(true);
    try {
      const pkg = await apiClient.createHarborPackage({
        repository_id: selectedRepo.id,
        task_id: effectiveTaskId,
        solution_id: taskSolutions[0].id,
        test_suite_id: taskSuites[0].id,
        license_name: licenseName.trim() || "BSD-3-Clause",
      });
      onPackageCreated(pkg);
      setSelectedPackageId(pkg.id);
    } catch (err) {
      setError(err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Harbor packaging failed");
    } finally {
      setPackaging(false);
    }
  };

  const handlePackageAll = async () => {
    if (!selectedRepo) return;
    setError(null);
    setPackaging(true);
    try {
      const pkgs = await apiClient.createHarborPackagesBatch({
        repository_id: selectedRepo.id,
        license_name: licenseName.trim() || "BSD-3-Clause",
      });
      onPackagesBatchCreated(pkgs);
      if (pkgs[0]) setSelectedPackageId(pkgs[0].id);
    } catch (err) {
      setError(err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Batch packaging failed");
    } finally {
      setPackaging(false);
    }
  };

  const handleValidateHarbor = async (pkgId: string, modes: HarborAgentMode[]) => {
    setError(null);
    setValidatingPkgId(pkgId);
    try {
      const report = await apiClient.validateHarborPackage({
        package_id: pkgId,
        modes,
      });
      onValidationRecorded(report);
    } catch (err) {
      setError(err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Harbor run failed");
    } finally {
      setValidatingPkgId(null);
    }
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Harbor v0.25.x Task Packager & Validator"
        subtitle="Assemble compliant Harbor task directories, inspect generated manifests without secret leaks, export ZIPs, and validate nop/oracle rewards."
        actions={
          selectedRepo && packages.length > 0 ? (
            <a
              href={apiClient.getHarborBatchDownloadUrl(selectedRepo.id)}
              className="rounded-lg border border-blue-500/40 bg-blue-600/20 px-3.5 py-2 text-xs font-semibold text-blue-200 hover:bg-blue-600/30"
            >
              Download All Packages (.zip)
            </a>
          ) : undefined
        }
      />

      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      {/* Host Harbor Runtime Diagnostics */}
      <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Host Harbor v0.25.x Runtime Readiness
            </h3>
            <p className="mt-1 text-xs text-slate-400">
              Honest live host inspection — Harbor execution never runs fake rewards when Docker, Python ≥3.12, or Harbor CLI is absent.
            </p>
          </div>
          <StatusBadge tone={harborEnv?.can_run_harbor ? "emerald" : "amber"}>
            {harborEnv?.can_run_harbor ? "HARBOR READY" : "UNAVAILABLE ON HOST"}
          </StatusBadge>
        </div>
        {harborEnv && (
          <div className="mt-3 grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-lg border border-slate-800 bg-[#070b14] p-2.5">
              <span className="text-slate-400">Python Runtime: </span>
              <span className={harborEnv.harbor_python_compatible ? "font-mono text-emerald-300" : "font-mono text-amber-300"}>
                {harborEnv.python_version} ({harborEnv.harbor_python_compatible ? "≥3.12 OK" : "needs ≥3.12"})
              </span>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#070b14] p-2.5">
              <span className="text-slate-400">Git CLI: </span>
              <span className={harborEnv.git_available ? "font-mono text-emerald-300" : "font-mono text-rose-300"}>
                {harborEnv.git_available ? harborEnv.git_version ?? "Installed" : "Unavailable"}
              </span>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#070b14] p-2.5">
              <span className="text-slate-400">Docker Daemon: </span>
              <span className={harborEnv.docker_available ? "font-mono text-emerald-300" : "font-mono text-amber-300"}>
                {harborEnv.docker_available ? harborEnv.docker_version ?? "Ready" : "Unavailable"}
              </span>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#070b14] p-2.5">
              <span className="text-slate-400">Harbor CLI (0.25.x): </span>
              <span className={harborEnv.harbor_available && harborEnv.harbor_version_compatible ? "font-mono text-emerald-300" : "font-mono text-amber-300"}>
                {harborEnv.harbor_available ? harborEnv.harbor_version : "Not Installed"}
              </span>
            </div>
          </div>
        )}
        {harborEnv && harborEnv.blocking_reasons.length > 0 && (
          <ul className="mt-3 list-disc space-y-1 pl-5 text-[11px] text-amber-200/90">
            {harborEnv.blocking_reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        )}
      </section>

      {/* Packaging Controls */}
      <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
        <div className="grid gap-4 md:grid-cols-3">
          <div className="md:col-span-2">
            <label htmlFor="harbor-task-select" className="block text-xs font-medium text-slate-300">
              Select Coding Task (with generated Reference Solution & Test Suite)
            </label>
            <select
              id="harbor-task-select"
              value={effectiveTaskId}
              onChange={(e) => setSelectedTaskId(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 text-xs text-slate-100"
            >
              {tasks.length === 0 ? (
                <option value="">No tasks available</option>
              ) : (
                tasks.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.title} ({t.category})
                  </option>
                ))
              )}
            </select>
          </div>
          <div>
            <label htmlFor="harbor-license-input" className="block text-xs font-medium text-slate-300">
              Task Metadata License
            </label>
            <input
              id="harbor-license-input"
              type="text"
              value={licenseName}
              onChange={(e) => setLicenseName(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100"
            />
          </div>
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-end gap-3">
          <button
            type="button"
            disabled={!selectedRepo || tasks.length === 0 || packaging}
            onClick={() => void handlePackageAll()}
            className="rounded-lg border border-violet-500/40 bg-violet-600/20 px-4 py-2 text-xs font-semibold text-violet-200 hover:bg-violet-600/30 disabled:opacity-40"
          >
            {packaging ? "Packaging..." : "Package All Completed Tasks"}
          </button>
          <button
            type="button"
            disabled={!selectedRepo || !effectiveTaskId || !taskSolutions[0] || !taskSuites[0] || packaging}
            onClick={() => void handlePackageSingle()}
            className="rounded-lg bg-gradient-to-r from-blue-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white hover:from-blue-500 hover:to-violet-500 disabled:opacity-40"
          >
            {packaging ? "Packaging..." : "Assemble Selected Harbor Package"}
          </button>
        </div>
      </section>

      {!selectedRepo ? (
        <EmptyState
          title="Select or clone a repository first"
          description="Clone pallets/click with its pinned commit on Repositories, generate 5 tasks, solutions, and tests, then package for Harbor v0.25.x."
        />
      ) : loading ? (
        <LoadingState label="Loading Harbor packages..." />
      ) : packages.length === 0 ? (
        <EmptyState
          title="No Harbor packages assembled yet"
          description="Assemble packages above once your tasks have reference solutions and feature test suites."
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
          <section className="space-y-2.5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Harbor Task Packages ({packages.length})
            </h3>
            {packages.map((pkg) => {
              const active = activePackage?.id === pkg.id;
              return (
                <div
                  key={pkg.id}
                  className={`rounded-xl border p-3 transition ${
                    active
                      ? "border-blue-500/60 bg-blue-500/15"
                      : "border-slate-800 bg-[#0c1220]"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => setSelectedPackageId(pkg.id)}
                    className="w-full text-left"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-mono text-xs font-semibold text-slate-100">
                        {pkg.task_slug}
                      </span>
                      <StatusBadge tone={pkg.validation.is_valid ? "emerald" : "rose"}>
                        {pkg.validation.is_valid ? "VALID" : "INVALID"}
                      </StatusBadge>
                    </div>
                    <p className="mt-1 font-mono text-[11px] text-slate-400">
                      commit {pkg.base_commit.slice(0, 10)} · F2P {pkg.fail_to_pass.length} · P2P {pkg.pass_to_pass.length}
                    </p>
                  </button>
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    <a
                      href={apiClient.getHarborPackageDownloadUrl(pkg.id)}
                      className="rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-200 hover:border-blue-400"
                    >
                      Download .zip
                    </a>
                    <button
                      type="button"
                      disabled={validatingPkgId === pkg.id}
                      onClick={() => void handleValidateHarbor(pkg.id, ["nop", "oracle"])}
                      className="rounded border border-violet-500/40 bg-violet-600/20 px-2 py-1 text-[11px] text-violet-200 hover:bg-violet-600/30 disabled:opacity-40"
                    >
                      {validatingPkgId === pkg.id ? "Running..." : "Run nop + oracle"}
                    </button>
                  </div>
                </div>
              );
            })}
          </section>

          {activePackage && (
            <section className="space-y-4 rounded-xl border border-slate-800 bg-[#0c1220] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="font-mono text-sm font-semibold text-white">{activePackage.task_slug}</h4>
                  <p className="font-mono text-[11px] text-slate-400">
                    schema v{activePackage.validation.schema_version ?? "1.4"} · base_commit {activePackage.base_commit}
                  </p>
                </div>
                <StatusBadge tone={activePackage.validation.is_valid ? "emerald" : "rose"}>
                  {activePackage.validation.is_valid ? "Harbor Spec Valid" : "Validation Failed"}
                </StatusBadge>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {packageFiles.map((filePath) => (
                  <button
                    key={filePath}
                    type="button"
                    onClick={() => setSelectedFile(filePath)}
                    className={`rounded-md border px-2.5 py-1 font-mono text-[11px] ${
                      activeFilePath === filePath
                        ? "border-blue-500 bg-blue-500/20 text-blue-200"
                        : "border-slate-700 bg-[#070b14] text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {filePath}
                  </button>
                ))}
              </div>

              {activeFilePath && (
                <pre className="max-h-96 overflow-auto rounded-lg border border-slate-800 bg-[#070b14] p-4 font-mono text-xs text-slate-200">
                  {activePackage.files[activeFilePath]}
                </pre>
              )}

              {harborValidations.filter((v) => v.package_id === activePackage.id).length > 0 && (
                <div className="space-y-2 border-t border-slate-800 pt-4">
                  <h5 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Recorded Harbor nop / oracle Results
                  </h5>
                  {harborValidations
                    .filter((v) => v.package_id === activePackage.id)
                    .map((rep) => (
                      <div key={rep.id} className="rounded-lg border border-slate-800 bg-[#070b14] p-3 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-slate-200">{rep.summary}</span>
                          <StatusBadge tone={harborTone(rep.overall_status)}>
                            {rep.overall_status.toUpperCase()}
                          </StatusBadge>
                        </div>
                        <div className="mt-2 grid gap-2 sm:grid-cols-2">
                          {rep.results.map((r) => (
                            <div key={r.mode} className="rounded border border-slate-800 p-2 font-mono text-[11px]">
                              <div className="flex justify-between">
                                <span className="text-blue-300">agent={r.mode}</span>
                                <span className="text-slate-400">
                                  expected={r.expected_reward} · observed={r.observed_reward ?? "none"}
                                </span>
                              </div>
                              {r.command.length > 0 && (
                                <p className="mt-1 truncate text-[10px] text-slate-400" title={r.command.join(" ")}>
                                  $ {r.command.join(" ")}
                                </p>
                              )}
                              {r.error_reason && (
                                <p className="mt-1 text-amber-300">{r.error_reason}</p>
                              )}
                              {(r.stdout || r.stderr) && (
                                <details className="mt-1.5 text-[10px]">
                                  <summary className="cursor-pointer text-slate-300">Harbor Execution Logs</summary>
                                  {r.stdout && (
                                    <pre className="mt-1 max-h-32 overflow-auto text-slate-300">{r.stdout}</pre>
                                  )}
                                  {r.stderr && (
                                    <pre className="mt-1 max-h-32 overflow-auto text-rose-300">{r.stderr}</pre>
                                  )}
                                </details>
                              )}
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                </div>
              )}
            </section>
          )}
        </div>
      )}
    </div>
  );
}
