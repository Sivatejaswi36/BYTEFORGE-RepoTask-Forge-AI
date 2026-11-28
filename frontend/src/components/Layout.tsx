import { useState, type ReactNode } from "react";
import type { HealthResponse, Repository } from "../types/api";
import { StatusBadge } from "./ui";

export type NavSection =
  | "dashboard"
  | "repositories"
  | "tasks"
  | "solutions"
  | "tests"
  | "harbor"
  | "validation"
  | "regression"
  | "reports"
  | "settings";

export const NAV_ITEMS: Array<{ id: NavSection; label: string; group: string }> = [
  { id: "dashboard", label: "Dashboard", group: "Overview" },
  { id: "repositories", label: "Repositories", group: "Intake & Analysis" },
  { id: "tasks", label: "Task Generator", group: "AI Synthesis" },
  { id: "solutions", label: "Solutions", group: "AI Synthesis" },
  { id: "tests", label: "Test Suites", group: "AI Synthesis" },
  { id: "harbor", label: "Harbor v0.25", group: "Harbor Export" },
  { id: "validation", label: "Validation", group: "Sandbox Verification" },
  { id: "regression", label: "Regression", group: "Sandbox Verification" },
  { id: "reports", label: "Reports", group: "Sandbox Verification" },
  { id: "settings", label: "Settings", group: "System" },
];

interface LayoutProps {
  activeSection: NavSection;
  onNavigate: (section: NavSection) => void;
  repositories: Repository[];
  selectedRepoId: string;
  onSelectRepo: (repoId: string) => void;
  health: HealthResponse | null;
  healthLoading: boolean;
  healthError: string | null;
  onRefresh: () => void;
  compactMode: boolean;
  onToggleCompactMode: () => void;
  children: ReactNode;
}

export function Layout({
  activeSection,
  onNavigate,
  repositories,
  selectedRepoId,
  onSelectRepo,
  health,
  healthLoading,
  healthError,
  onRefresh,
  compactMode,
  onToggleCompactMode,
  children,
}: LayoutProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const handleSelectNav = (id: NavSection) => {
    onNavigate(id);
    setMobileMenuOpen(false);
  };

  const navList = (
    <nav aria-label="Primary navigation" className="flex-1 space-y-1 px-3 py-4">
      {NAV_ITEMS.map((item) => {
        const active = item.id === activeSection;
        return (
          <button
            key={item.id}
            type="button"
            aria-current={active ? "page" : undefined}
            onClick={() => handleSelectNav(item.id)}
            className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-xs font-medium transition ${
              active
                ? "border border-blue-500/40 bg-blue-500/15 text-blue-200"
                : "border border-transparent text-slate-400 hover:bg-slate-800/60 hover:text-slate-200"
            }`}
          >
            <span>{item.label}</span>
            {active && <span className="h-1.5 w-1.5 rounded-full bg-violet-400" />}
          </button>
        );
      })}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-[#070b14] text-slate-100">
      {/* Desktop Sidebar */}
      <aside className="hidden w-60 shrink-0 flex-col border-r border-slate-800/90 bg-[#0c1220] lg:flex">
        <div className="border-b border-slate-800/90 px-4 py-4">
          <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-violet-400">
            BYTEFORGE presents
          </p>
          <div className="mt-1 flex items-center gap-2">
            <span className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-gradient-to-br from-blue-500 to-violet-600 font-mono text-xs font-bold text-white">
              RF
            </span>
            <span className="text-sm font-semibold tracking-tight text-white">
              RepoTask Forge AI
            </span>
          </div>
        </div>
        {navList}
        <div className="border-t border-slate-800/90 p-3 text-[11px] text-slate-400">
          <div className="flex items-center justify-between">
            <span>Sandbox Isolation</span>
            <span className="font-mono text-emerald-300">
              {health?.sandbox_enforced ? "ENFORCED" : "UNKNOWN"}
            </span>
          </div>
          <div className="mt-1 flex items-center justify-between">
            <span>Container Runtime</span>
            <span
              className={`font-mono ${
                health?.docker_available ? "text-emerald-300" : "text-amber-300"
              }`}
            >
              {health ? (health.docker_available ? "READY" : "UNAVAILABLE") : "OFFLINE"}
            </span>
          </div>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/70"
            aria-hidden="true"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside className="relative z-10 flex w-64 flex-col border-r border-slate-800 bg-[#0c1220]">
            <div className="flex items-center justify-between border-b border-slate-800 px-4 py-4">
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-violet-400">
                  BYTEFORGE presents
                </p>
                <p className="text-sm font-semibold text-white">RepoTask Forge AI</p>
              </div>
              <button
                type="button"
                aria-label="Close navigation menu"
                onClick={() => setMobileMenuOpen(false)}
                className="rounded px-2 py-1 text-xs text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                Close
              </button>
            </div>
            {navList}
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 border-b border-slate-800/90 bg-[#0c1220]/95 backdrop-blur">
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
            <div className="flex items-center gap-3">
              <button
                type="button"
                aria-label="Open navigation menu"
                onClick={() => setMobileMenuOpen(true)}
                className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800 lg:hidden"
              >
                Menu
              </button>
              <div className="lg:hidden">
                <span className="text-xs font-semibold text-white">RepoTask Forge AI</span>
              </div>

              <div className="flex items-center gap-2">
                <label htmlFor="global-repo-selector" className="text-xs text-slate-400">
                  Repository
                </label>
                <select
                  id="global-repo-selector"
                  value={selectedRepoId}
                  onChange={(e) => onSelectRepo(e.target.value)}
                  className="max-w-[220px] rounded-lg border border-slate-700 bg-[#070b14] px-2.5 py-1.5 font-mono text-xs text-slate-100"
                >
                  {repositories.length === 0 ? (
                    <option value="">No repositories</option>
                  ) : (
                    repositories.map((repo) => (
                      <option key={repo.id} value={repo.id}>
                        {repo.name} ({repo.total_files} files)
                      </option>
                    ))
                  )}
                </select>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {healthLoading ? (
                <StatusBadge tone="blue">Connecting...</StatusBadge>
              ) : healthError ? (
                <StatusBadge tone="rose">API Offline</StatusBadge>
              ) : (
                <StatusBadge tone="emerald">API Connected</StatusBadge>
              )}

              {health && !health.docker_available && (
                <StatusBadge tone="amber">EXECUTION_UNAVAILABLE</StatusBadge>
              )}

              <button
                type="button"
                onClick={onToggleCompactMode}
                aria-pressed={compactMode}
                className="rounded-lg border border-slate-700 bg-[#070b14] px-2.5 py-1.5 text-xs text-slate-300 hover:border-slate-600 hover:text-white"
                title="Toggle interface density"
              >
                {compactMode ? "Compact UI" : "Comfortable UI"}
              </button>

              <button
                type="button"
                onClick={onRefresh}
                className="rounded-lg border border-blue-500/40 bg-blue-500/15 px-2.5 py-1.5 text-xs font-medium text-blue-200 hover:bg-blue-500/25"
              >
                Sync
              </button>
            </div>
          </div>
        </header>

        <main className={`flex-1 ${compactMode ? "p-4" : "p-5 sm:p-7"}`}>
          <div className="mx-auto max-w-6xl space-y-6">{children}</div>
        </main>
      </div>
    </div>
  );
}
