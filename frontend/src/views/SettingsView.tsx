import { getApiBaseUrl } from "../services/apiClient";
import type { HealthResponse, TestFramework } from "../types/api";
import { SectionHeader, StatusBadge } from "../components/ui";

interface SettingsViewProps {
  health: HealthResponse | null;
  compactMode: boolean;
  onToggleCompactMode: () => void;
  defaultFramework: TestFramework;
  onChangeDefaultFramework: (fw: TestFramework) => void;
  defaultTaskCount: number;
  onChangeDefaultTaskCount: (count: number) => void;
}

export function SettingsView({
  health,
  compactMode,
  onToggleCompactMode,
  defaultFramework,
  onChangeDefaultFramework,
  defaultTaskCount,
  onChangeDefaultTaskCount,
}: SettingsViewProps) {
  const cfg = health?.configuration ?? {};

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Platform Settings & Security Diagnostics"
        subtitle="Inspect redacted backend configuration and manage non-secret UI preferences (no secrets are stored in browser storage)."
      />

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
          <h3 className="text-sm font-semibold text-white">UI Preferences (In-Memory Only)</h3>
          <div className="mt-4 space-y-4 text-xs">
            <div className="flex items-center justify-between">
              <div>
                <p className="font-medium text-slate-200">Compact Layout Density</p>
                <p className="text-slate-400">Reduces outer padding for dense code/diff inspection.</p>
              </div>
              <button
                type="button"
                onClick={onToggleCompactMode}
                aria-pressed={compactMode}
                className="rounded-lg border border-slate-700 bg-[#070b14] px-3 py-1.5 font-mono text-xs text-slate-200"
              >
                {compactMode ? "Enabled" : "Disabled"}
              </button>
            </div>

            <div>
              <label htmlFor="pref-framework" className="block font-medium text-slate-200">
                Default Test Framework
              </label>
              <select
                id="pref-framework"
                value={defaultFramework}
                onChange={(e) => onChangeDefaultFramework(e.target.value as TestFramework)}
                className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100"
              >
                <option value="pytest">pytest</option>
                <option value="unittest">unittest</option>
                <option value="vitest">vitest</option>
                <option value="jest">jest</option>
                <option value="go_test">go_test</option>
                <option value="cargo_test">cargo_test</option>
              </select>
            </div>

            <div>
              <label htmlFor="pref-task-count" className="block font-medium text-slate-200">
                Default Target Task Count
              </label>
              <input
                id="pref-task-count"
                type="number"
                min={1}
                max={20}
                value={defaultTaskCount}
                onChange={(e) =>
                  onChangeDefaultTaskCount(Math.max(1, Math.min(20, Number(e.target.value) || 3)))
                }
                className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-xs text-slate-100"
              />
            </div>
          </div>
        </section>

        <section className="rounded-xl border border-slate-800 bg-[#0c1220] p-5">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">Backend Runtime & Security</h3>
            <StatusBadge tone={health?.sandbox_enforced ? "emerald" : "amber"}>
              {health?.sandbox_enforced ? "Host Execution Blocked" : "Unknown"}
            </StatusBadge>
          </div>
          <dl className="mt-4 space-y-2.5 text-xs">
            <div className="flex justify-between border-b border-slate-800/70 pb-2">
              <dt className="text-slate-400">Backend API Base URL</dt>
              <dd className="font-mono text-blue-300">{getApiBaseUrl()}</dd>
            </div>
            <div className="flex justify-between border-b border-slate-800/70 pb-2">
              <dt className="text-slate-400">Docker Available</dt>
              <dd className="font-mono text-slate-200">
                {health ? String(health.docker_available) : "offline"}
              </dd>
            </div>
            <div className="flex justify-between border-b border-slate-800/70 pb-2">
              <dt className="text-slate-400">LLM Provider</dt>
              <dd className="font-mono text-slate-200">{String(cfg.llm_provider ?? "offline")}</dd>
            </div>
            <div className="flex justify-between border-b border-slate-800/70 pb-2">
              <dt className="text-slate-400">LLM API Key (Redacted)</dt>
              <dd className="font-mono text-slate-300">{String(cfg.llm_api_key ?? "<offline>")}</dd>
            </div>
            <div className="flex justify-between border-b border-slate-800/70 pb-2">
              <dt className="text-slate-400">Max Upload Bytes</dt>
              <dd className="font-mono text-slate-200">{String(cfg.max_upload_bytes ?? "-")}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-400">Sandbox Network Disabled</dt>
              <dd className="font-mono text-emerald-300">
                {String(cfg.sandbox_network_disabled ?? "-")}
              </dd>
            </div>
          </dl>
        </section>
      </div>
    </div>
  );
}
