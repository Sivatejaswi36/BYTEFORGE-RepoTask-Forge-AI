import { useEffect, useRef, useState, type DragEvent } from "react";
import { ApiClientError, apiClient } from "../services/apiClient";
import type {
  ApprovedRepositoriesInfo,
  FileTreeNode,
  Repository,
  RepositoryAnalysisResponse,
} from "../types/api";
import { EmptyState, ErrorBanner, LoadingState, SectionHeader, StatusBadge } from "../components/ui";

interface RepositoriesViewProps {
  repositories: Repository[];
  selectedRepo: Repository | null;
  analysis: RepositoryAnalysisResponse | null;
  analysisLoading: boolean;
  maxUploadBytes?: number;
  onSelectRepo: (repoId: string) => void;
  onRepositoryUploaded: (repo: Repository) => void;
  onAnalysisUpdated: (analysis: RepositoryAnalysisResponse) => void;
}

function FileTreeBranch({ node, depth = 0 }: { node: FileTreeNode; depth?: number }) {
  const [expanded, setExpanded] = useState(depth < 2);
  const isDir = node.node_type === "directory";

  return (
    <div className="font-mono text-xs">
      <div
        className="flex items-center justify-between rounded px-2 py-1 hover:bg-slate-800/50"
        style={{ paddingLeft: `${depth * 14 + 8}px` }}
      >
        {isDir ? (
          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            className="flex items-center gap-1.5 text-left text-blue-300"
          >
            <span>{expanded ? "▾" : "▸"}</span>
            <span>{node.name}/</span>
          </button>
        ) : (
          <span className="text-slate-200">{node.name}</span>
        )}
        {!isDir && (
          <span className="text-[11px] text-slate-500">
            {node.language ?? "unknown"} · {node.size_bytes} B
          </span>
        )}
      </div>
      {isDir && expanded && node.children.map((child) => (
        <FileTreeBranch key={child.path} node={child} depth={depth + 1} />
      ))}
    </div>
  );
}

export function RepositoriesView({
  repositories,
  selectedRepo,
  analysis,
  analysisLoading,
  maxUploadBytes,
  onSelectRepo,
  onRepositoryUploaded,
  onAnalysisUpdated,
}: RepositoriesViewProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [repoName, setRepoName] = useState("");
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<number>(0);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);
  const [error, setError] = useState<ApiClientError | string | null>(null);
  const [analyzing, setAnalyzing] = useState(false);

  // Verified Upstream Git Cloning (Hackathon Track 1)
  const [approvedInfo, setApprovedInfo] = useState<ApprovedRepositoriesInfo | null>(null);
  const [gitUrl, setGitUrl] = useState("https://github.com/pallets/click");
  const [gitName, setGitName] = useState("click");
  const [commitSha, setCommitSha] = useState("cf19179e8e2fd54c601378cec9e0d21bb12b6fb1");
  const [verifyBaseline, setVerifyBaseline] = useState(false);
  const [cloning, setCloning] = useState(false);

  useEffect(() => {
    void apiClient.getApprovedRepositories().then((info) => {
      setApprovedInfo(info);
      setGitUrl(info.default_click_repo_url);
      setCommitSha(info.default_click_base_commit);
    }).catch(() => undefined);
  }, []);

  const handleGitClone = async () => {
    setError(null);
    setUploadSuccess(null);
    setCloning(true);
    try {
      const result = await apiClient.cloneGitRepository({
        name: gitName.trim() || "click",
        source_type: "git_https",
        git_url: gitUrl.trim(),
        commit_sha: commitSha.trim() || undefined,
        hackathon_mode: true,
        verify_baseline_tests: verifyBaseline,
      });
      setUploadSuccess(
        `Cloned '${result.repository.name}' at verified commit ${result.repository.commit_sha ?? "HEAD"} (${result.repository.total_files} files, ${result.repository.baseline_test_count ?? 0} baseline tests indexed).`
      );
      onRepositoryUploaded(result.repository);
    } catch (err) {
      setError(err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Git clone failed");
    } finally {
      setCloning(false);
    }
  };

  const handleFileUpload = async (file: File) => {
    setError(null);
    setUploadSuccess(null);

    if (!file.name.toLowerCase().endsWith(".zip")) {
      setError(`Unsupported file '${file.name}'. Please upload a .zip repository archive.`);
      return;
    }
    if (file.size === 0) {
      setError("Selected ZIP archive is empty (0 bytes).");
      return;
    }
    if (typeof maxUploadBytes === "number" && file.size > maxUploadBytes) {
      setError(
        `Archive '${file.name}' (${(file.size / 1024 / 1024).toFixed(2)} MiB) exceeds configured upload limit (${(maxUploadBytes / 1024 / 1024).toFixed(1)} MiB).`
      );
      return;
    }

    setUploading(true);
    setUploadProgress(0);
    try {
      const result = await apiClient.uploadRepositoryZip(file, {
        name: repoName.trim() || undefined,
        onProgress: (pct) => setUploadProgress(pct),
      });
      setUploadSuccess(`Uploaded '${result.repository.name}' (${result.repository.total_files} files).`);
      setRepoName("");
      onRepositoryUploaded(result.repository);
    } catch (err) {
      setError(err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0];
    if (file) {
      void handleFileUpload(file);
    }
  };

  const handleRunAnalysis = async () => {
    if (!selectedRepo) return;
    setError(null);
    setAnalyzing(true);
    try {
      const result = await apiClient.analyzeRepository(selectedRepo.id);
      onAnalysisUpdated(result);
    } catch (err) {
      setError(err instanceof ApiClientError ? err : err instanceof Error ? err.message : "Analysis failed");
    } finally {
      setAnalyzing(false);
    }
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Repositories & Static Analysis"
        subtitle="Upload ZIP archives into isolated storage and inspect static structure, symbols, and exclusions."
      />

      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      {/* Verified Approved Git Clone (Innodata Hackathon) */}
      <section className="rounded-xl border border-violet-500/30 bg-[#0c1220] p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-violet-300">
              Innodata Hackathon — Clone Approved Upstream Repository
            </h3>
            <p className="mt-1 text-xs text-slate-400">
              Clones allowlisted GitHub repositories (default: pallets/click at verified baseline commit) without executing untrusted repo code on host.
            </p>
          </div>
          <StatusBadge tone="violet">Pinned Commit Verified</StatusBadge>
        </div>
        <div className="mt-4 grid gap-3 md:grid-cols-3">
          <div>
            <label htmlFor="approved-repo-select" className="block text-xs font-medium text-slate-300">
              Approved Repository URL
            </label>
            <select
              id="approved-repo-select"
              value={gitUrl}
              onChange={(e) => {
                const url = e.target.value;
                setGitUrl(url);
                const slug = url.split("/").pop() ?? "repo";
                setGitName(slug);
                if (url !== approvedInfo?.default_click_repo_url) setCommitSha("");
                else setCommitSha(approvedInfo?.default_click_base_commit ?? "");
              }}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100"
            >
              {(approvedInfo?.approved_repositories ?? [
                "https://github.com/pallets/click",
                "https://github.com/colinhacks/zod",
                "https://github.com/open-source-parsers/jsoncpp",
              ]).map((url) => (
                <option key={url} value={url}>
                  {url}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="git-commit-input" className="block text-xs font-medium text-slate-300">
              Pinned Base Commit SHA (40-char)
            </label>
            <input
              id="git-commit-input"
              type="text"
              value={commitSha}
              onChange={(e) => setCommitSha(e.target.value)}
              placeholder="40-char hex commit hash"
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100"
            />
          </div>
          <div className="flex flex-col justify-between gap-2">
            <label className="mt-5 flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={verifyBaseline}
                onChange={(e) => setVerifyBaseline(e.target.checked)}
              />
              Run Docker baseline tests (if Docker available)
            </label>
            <button
              type="button"
              disabled={cloning}
              onClick={() => void handleGitClone()}
              className="rounded-lg bg-gradient-to-r from-violet-600 to-blue-600 px-4 py-2 text-xs font-semibold text-white hover:from-violet-500 hover:to-blue-500 disabled:opacity-50"
            >
              {cloning ? "Cloning & Indexing..." : "Clone Verified Repository"}
            </button>
          </div>
        </div>
      </section>

      {uploadSuccess && (
        <div
          role="status"
          className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-200"
        >
          {uploadSuccess}
        </div>
      )}

      {/* Upload Dropzone */}
      <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-[220px] flex-1">
            <label htmlFor="repo-name-input" className="block text-xs font-medium text-slate-300">
              Repository Name (optional)
            </label>
            <input
              id="repo-name-input"
              type="text"
              value={repoName}
              onChange={(e) => setRepoName(e.target.value)}
              placeholder="Defaults to archive filename"
              className="mt-1.5 w-full max-w-sm rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100 placeholder:text-slate-500"
            />
          </div>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
          >
            Choose .zip File
          </button>
        </div>

        <input
          ref={fileInputRef}
          type="file"
          accept=".zip,application/zip"
          aria-label="Upload ZIP repository file"
          className="sr-only"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void handleFileUpload(f);
            e.target.value = "";
          }}
        />

        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={`mt-4 rounded-xl border-2 border-dashed p-6 text-center transition ${
            dragging
              ? "border-blue-400 bg-blue-500/10"
              : "border-slate-700/80 bg-[#070b14]/60"
          }`}
        >
          <p className="text-xs font-medium text-slate-200">
            Drag and drop a <code className="font-mono text-blue-300">.zip</code> repository archive here
          </p>
          <p className="mt-1 text-[11px] text-slate-400">
            Path traversal, symlinks, encrypted entries, and oversized payloads are rejected on upload.
          </p>
          {uploading && (
            <div className="mx-auto mt-4 max-w-md">
              <div className="flex justify-between text-[11px] text-blue-300">
                <span>Uploading archive...</span>
                <span className="font-mono">{uploadProgress}%</span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-800">
                <div
                  className="h-full bg-gradient-to-r from-blue-500 to-violet-500 transition-all"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
            </div>
          )}
        </div>
      </section>

      {/* Repository List & Details */}
      <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
        <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Stored Repositories ({repositories.length})
          </h3>
          {repositories.length === 0 ? (
            <p className="mt-4 text-xs text-slate-500">No repositories uploaded yet.</p>
          ) : (
            <ul className="mt-3 space-y-1.5">
              {repositories.map((repo) => {
                const active = selectedRepo?.id === repo.id;
                return (
                  <li key={repo.id}>
                    <button
                      type="button"
                      onClick={() => onSelectRepo(repo.id)}
                      className={`w-full rounded-lg border p-2.5 text-left transition ${
                        active
                          ? "border-blue-500/50 bg-blue-500/15"
                          : "border-slate-800 bg-[#070b14]/60 hover:border-slate-700"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-mono text-xs font-semibold text-slate-100">
                          {repo.name}
                        </span>
                        <StatusBadge tone="violet">{repo.primary_language ?? "unknown"}</StatusBadge>
                      </div>
                      <p className="mt-1 text-[11px] text-slate-400">
                        {repo.total_files} files · {(repo.total_bytes / 1024).toFixed(1)} KB
                      </p>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className="space-y-4">
          {!selectedRepo ? (
            <EmptyState
              title="No repository selected"
              description="Upload a ZIP repository or select one from the list to view its files and static analysis."
            />
          ) : (
            <>
              <div className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h3 className="font-mono text-base font-semibold text-white">
                      {selectedRepo.name}
                    </h3>
                    <p className="mt-0.5 font-mono text-[11px] text-slate-400">
                      ID: {selectedRepo.id} · Source: {selectedRepo.source_reference}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleRunAnalysis()}
                    disabled={analyzing}
                    className="rounded-lg border border-violet-500/50 bg-violet-600/20 px-3.5 py-2 text-xs font-semibold text-violet-200 hover:bg-violet-600/30 disabled:opacity-50"
                  >
                    {analyzing ? "Running Static Analysis..." : "Run Static Analysis"}
                  </button>
                </div>

                <div className="mt-4 grid gap-3 sm:grid-cols-4">
                  <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                    <p className="text-[11px] text-slate-400">Files</p>
                    <p className="mt-1 font-mono text-sm font-semibold">{selectedRepo.total_files}</p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                    <p className="text-[11px] text-slate-400">Size</p>
                    <p className="mt-1 font-mono text-sm font-semibold">
                      {(selectedRepo.total_bytes / 1024).toFixed(1)} KB
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                    <p className="text-[11px] text-slate-400">Primary Language</p>
                    <p className="mt-1 font-mono text-sm font-semibold">
                      {selectedRepo.primary_language ?? "unknown"}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                    <p className="text-[11px] text-slate-400">AST Symbols</p>
                    <p className="mt-1 font-mono text-sm font-semibold">
                      {analysis ? analysis.symbol_count : "Not analyzed"}
                    </p>
                  </div>
                </div>

                {(selectedRepo.commit_sha || selectedRepo.baseline_test_status || selectedRepo.hackathon_approved) && (
                  <div className="mt-3 grid gap-3 sm:grid-cols-3">
                    <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                      <p className="text-[11px] text-slate-400">Verified Base Commit SHA</p>
                      <p className="mt-1 truncate font-mono text-xs text-blue-300" title={selectedRepo.commit_sha ?? undefined}>
                        {selectedRepo.commit_sha ?? "Not pinned"}
                      </p>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                      <p className="text-[11px] text-slate-400">Baseline Test Status</p>
                      <p className="mt-1 font-mono text-xs text-slate-200">
                        {selectedRepo.baseline_test_status ?? "not_run"} ({selectedRepo.baseline_test_count ?? 0} indexed)
                      </p>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-[#070b14] p-3">
                      <p className="text-[11px] text-slate-400">Hackathon Allowlist</p>
                      <p className="mt-1 font-mono text-xs">
                        {selectedRepo.hackathon_approved ? (
                          <span className="text-emerald-300">Approved Upstream Repo</span>
                        ) : (
                          <span className="text-slate-400">Custom ZIP Archive</span>
                        )}
                      </p>
                    </div>
                  </div>
                )}
              </div>

              {analysisLoading ? (
                <LoadingState label="Loading repository analysis..." />
              ) : !analysis ? (
                <EmptyState
                  title="Static analysis has not been run yet"
                  description="Click 'Run Static Analysis' to build the file tree, detect frameworks/configs, and extract AST symbols without executing code."
                />
              ) : (
                <div className="grid gap-4 lg:grid-cols-2">
                  <div className="rounded-xl border border-slate-800 bg-[#0c1220] p-4">
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                      Repository File Tree
                    </h4>
                    <div className="mt-3 max-h-80 overflow-auto rounded-lg border border-slate-800 bg-[#070b14] p-2">
                      {analysis.file_tree ? (
                        <FileTreeBranch node={analysis.file_tree} />
                      ) : (
                        <p className="p-2 text-xs text-slate-500">No file tree available.</p>
                      )}
                    </div>
                  </div>

                  <div className="space-y-4">
                    <div className="rounded-xl border border-slate-800 bg-[#0c1220] p-4">
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                        Languages & Stack
                      </h4>
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        {Object.entries(analysis.languages_files).map(([lang, count]) => (
                          <StatusBadge key={lang} tone="blue">
                            {lang}: {count}
                          </StatusBadge>
                        ))}
                        {analysis.build_systems.map((bs) => (
                          <StatusBadge key={bs} tone="violet">
                            build: {bs}
                          </StatusBadge>
                        ))}
                        {analysis.test_frameworks.map((tf) => (
                          <StatusBadge key={tf} tone="emerald">
                            test: {tf}
                          </StatusBadge>
                        ))}
                      </div>
                      <dl className="mt-3 space-y-1.5 text-xs text-slate-300">
                        <div>
                          <span className="text-slate-500">READMEs:</span>{" "}
                          <span className="font-mono">{analysis.readme_files.join(", ") || "None"}</span>
                        </div>
                        <div>
                          <span className="text-slate-500">Configs:</span>{" "}
                          <span className="font-mono">{analysis.config_files.join(", ") || "None"}</span>
                        </div>
                        <div>
                          <span className="text-slate-500">Test Dirs:</span>{" "}
                          <span className="font-mono">{analysis.test_directories.join(", ") || "None"}</span>
                        </div>
                        <div>
                          <span className="text-slate-500">Total Indexed Lines:</span>{" "}
                          <span className="font-mono">{analysis.total_lines}</span>
                        </div>
                      </dl>
                    </div>

                    <div className="rounded-xl border border-slate-800 bg-[#0c1220] p-4">
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                        Excluded Files ({analysis.excluded_files.length}) & Parse Diagnostics (
                        {analysis.code_understanding?.parse_errors.length ?? 0})
                      </h4>
                      {analysis.excluded_files.length === 0 ? (
                        <p className="mt-2 text-xs text-slate-500">No secret, binary, or oversized files excluded.</p>
                      ) : (
                        <ul className="mt-2 max-h-32 space-y-1 overflow-auto font-mono text-[11px]">
                          {analysis.excluded_files.map((ex) => (
                            <li key={ex.path} className="flex justify-between text-amber-300">
                              <span>{ex.path}</span>
                              <span>{ex.reason}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                      {analysis.code_understanding && analysis.code_understanding.parse_errors.length > 0 && (
                        <ul className="mt-2 space-y-1 border-t border-slate-800 pt-2 font-mono text-[11px] text-rose-300">
                          {analysis.code_understanding.parse_errors.map((pe) => (
                            <li key={pe.file_path}>
                              {pe.file_path}: {pe.error_type} — {pe.message}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
