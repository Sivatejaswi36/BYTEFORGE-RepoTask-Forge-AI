import type { ReactNode } from "react";
import type { ApiClientError } from "../services/apiClient";
import type { HealthResponse } from "../types/api";

export type BadgeTone = "neutral" | "blue" | "violet" | "emerald" | "amber" | "rose";

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "border-slate-700 bg-slate-800/70 text-slate-300",
  blue: "border-blue-500/40 bg-blue-500/15 text-blue-300",
  violet: "border-violet-500/40 bg-violet-500/15 text-violet-300",
  emerald: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  amber: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  rose: "border-rose-500/40 bg-rose-500/15 text-rose-300",
};

export function StatusBadge({ tone = "neutral", children }: { tone?: BadgeTone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-medium tracking-wide ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}

export function SectionHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-800/80 pb-4">
      <div>
        <h2 className="text-lg font-semibold tracking-tight text-slate-100">{title}</h2>
        {subtitle && <p className="mt-1 text-xs text-slate-400">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function MetricCard({
  label,
  value,
  hint,
  accent = "blue",
}: {
  label: string;
  value: string | number;
  hint?: string;
  accent?: "blue" | "violet" | "emerald" | "amber" | "rose";
}) {
  const accentBorder: Record<string, string> = {
    blue: "border-t-blue-500/70",
    violet: "border-t-violet-500/70",
    emerald: "border-t-emerald-500/70",
    amber: "border-t-amber-500/70",
    rose: "border-t-rose-500/70",
  };
  return (
    <div
      className={`rounded-xl border border-slate-800 border-t-2 ${accentBorder[accent]} bg-[#0c1220] p-4`}
    >
      <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">{label}</p>
      <p className="mt-1.5 font-mono text-2xl font-semibold text-slate-100">{value}</p>
      {hint && <p className="mt-1 text-xs text-slate-400">{hint}</p>}
    </div>
  );
}

export function ErrorBanner({
  error,
  title = "Operation Error",
  onDismiss,
}: {
  error: ApiClientError | string | null;
  title?: string;
  onDismiss?: () => void;
}) {
  if (!error) return null;
  const code = typeof error === "string" ? null : error.code;
  const message = typeof error === "string" ? error : error.message;

  return (
    <div
      role="alert"
      className="flex items-start justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-200"
    >
      <div>
        <div className="flex items-center gap-2">
          <span className="font-semibold text-rose-100">{title}</span>
          {code && (
            <code className="rounded bg-rose-950/80 px-1.5 py-0.5 font-mono text-[11px] text-rose-300">
              {code}
            </code>
          )}
        </div>
        <p className="mt-1 text-xs leading-relaxed text-rose-200/90">{message}</p>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="rounded px-2 py-1 text-xs text-rose-300 hover:bg-rose-500/20"
        >
          Dismiss
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="rounded-xl border border-dashed border-slate-800 bg-[#0c1220]/60 px-6 py-10 text-center">
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      <p className="mx-auto mt-1.5 max-w-md text-xs leading-relaxed text-slate-400">{description}</p>
      {action && <div className="mt-4 flex justify-center">{action}</div>}
    </div>
  );
}

export function LoadingState({ label }: { label: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center gap-3 rounded-xl border border-slate-800 bg-[#0c1220] px-4 py-4 text-xs text-slate-300"
    >
      <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-blue-400 border-t-transparent" />
      <span>{label}</span>
    </div>
  );
}

export function ExecutionUnavailableBanner({
  dockerAvailable,
  backendConnected,
}: {
  dockerAvailable: boolean;
  backendConnected: boolean;
}) {
  if (!backendConnected) {
    return (
      <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-200">
        <div className="flex items-center gap-2">
          <StatusBadge tone="amber">BACKEND_OFFLINE</StatusBadge>
          <span className="font-semibold">Execution status unknown — backend API unreachable</span>
        </div>
        <p className="mt-1.5 text-amber-200/80">
          Start FastAPI on port 8000 to verify Docker sandbox availability. Host execution is permanently blocked.
        </p>
      </div>
    );
  }
  if (dockerAvailable) return null;

  return (
    <div
      role="status"
      className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-100"
    >
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge tone="amber">EXECUTION_UNAVAILABLE</StatusBadge>
        <span className="font-semibold">
          Isolated container runtime (Docker) is not available on this host
        </span>
      </div>
      <p className="mt-1.5 leading-relaxed text-amber-200/90">
        Untrusted repository code and generated tests are never executed on the host machine. Live container
        validation and regression runs require Docker to be installed and running; running now will fail safely
        with <code className="font-mono">SANDBOX_RUNTIME_UNAVAILABLE</code>.
      </p>
    </div>
  );
}

export function isLlmConfigured(health: HealthResponse | null): boolean {
  return (
    Boolean(health?.configuration?.llm_provider) &&
    health?.configuration?.llm_provider !== "unconfigured" &&
    Boolean(health?.configuration?.llm_model_configured)
  );
}

export function LLMUnconfiguredBanner({ health }: { health: HealthResponse | null }) {
  if (!health || isLlmConfigured(health)) return null;

  return (
    <div
      role="status"
      className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-100"
    >
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge tone="amber">LLM_UNCONFIGURED</StatusBadge>
        <span className="font-semibold">AI synthesis requires backend LLM provider configuration</span>
      </div>
      <p className="mt-1.5 leading-relaxed text-amber-200/90">
        Set <code className="font-mono">LLM_PROVIDER</code>, <code className="font-mono">LLM_MODEL</code>,
        and <code className="font-mono">LLM_API_KEY</code> in the backend environment to run live generation.
        No sample or fabricated AI results are substituted.
      </p>
    </div>
  );
}
