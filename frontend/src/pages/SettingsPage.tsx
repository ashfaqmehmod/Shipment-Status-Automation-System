import { useCallback, useEffect, useState } from "react";
import { PauseCircle, PlayCircle, RefreshCw } from "lucide-react";
import {
  fetchSystemStatus,
  pauseSystem,
  resumeSystem,
  triggerInboundPoll,
  triggerOutboundRun,
  triggerSheetSync,
} from "../services/api/endpoints";
import { formatTimestamp } from "../services/api/formatters";
import type { SystemStatus } from "../types/api";

export function SettingsPage({ isAdmin }: { isAdmin: boolean }) {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setStatus(await fetchSystemStatus());
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function runAction(label: string, fn: () => Promise<unknown>) {
    setBusy(true);
    setNotice(null);
    try {
      await fn();
      setNotice(`${label} completed successfully.`);
      await load();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : `${label} failed`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-lg font-bold text-slate-900">System Settings &amp; Controls</h2>
        <p className="text-xs text-slate-500">
          Operational health, safety mode, and Admin agent kill switch.
        </p>
      </div>

      {notice ? (
        <div className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-2.5 text-xs font-medium text-blue-700">
          {notice}
        </div>
      ) : null}

      {status ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="mb-3 text-sm font-bold text-slate-900">Runtime Configuration</h3>
            <dl className="space-y-2 text-sm">
              <div className="flex justify-between">
                <dt className="text-slate-500">Automation State</dt>
                <dd className={`font-semibold ${status.agent_paused ? "text-amber-600" : "text-emerald-600"}`}>
                  {status.agent_paused ? "Paused" : "Running"}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">DRY_RUN Safety Mode</dt>
                <dd className="font-semibold text-slate-800">
                  {status.dry_run ? `ON (${status.dry_run_recipient})` : "OFF (Live Emails)"}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Providers</dt>
                <dd className="font-mono text-xs text-slate-700">
                  sheet={status.sheet_provider} · email={status.email_provider} · llm={status.llm_provider}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-500">Worker Heartbeat</dt>
                <dd className="text-slate-700">{formatTimestamp(status.worker_last_heartbeat)}</dd>
              </div>
            </dl>
          </div>

          {isAdmin ? (
            <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900">Admin Controls</h3>
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  status.agent_paused
                    ? runAction("Resume automation", () => resumeSystem())
                    : runAction("Pause automation", () => pauseSystem("Paused from Settings UI"))
                }
                className={`flex w-full items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold text-white ${
                  status.agent_paused ? "bg-emerald-600 hover:bg-emerald-700" : "bg-amber-600 hover:bg-amber-700"
                }`}
              >
                {status.agent_paused ? (
                  <PlayCircle className="h-4 w-4" />
                ) : (
                  <PauseCircle className="h-4 w-4" />
                )}
                {status.agent_paused ? "Resume Automation" : "Pause Automation"}
              </button>

              <div className="grid grid-cols-3 gap-2 pt-1 text-xs font-semibold">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => runAction("Sheet sync", () => triggerSheetSync())}
                  className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-200 py-2 hover:bg-slate-50"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Sync
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => runAction("Outbound run", () => triggerOutboundRun())}
                  className="rounded-lg border border-slate-200 py-2 hover:bg-slate-50"
                >
                  Outbound
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => runAction("Inbound poll", () => triggerInboundPoll())}
                  className="rounded-lg border border-slate-200 py-2 hover:bg-slate-50"
                >
                  Inbound
                </button>
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
