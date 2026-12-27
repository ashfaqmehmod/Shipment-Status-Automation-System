import { useEffect, useState } from "react";
import { Lock, Unlock, X } from "lucide-react";
import { fetchContainerAudit, updateContainer } from "../services/api/endpoints";
import { formatTimestamp } from "../services/api/formatters";
import type { AuditLogEntry, Container, ContainerStatus } from "../types/api";
import { StatusChip } from "./StatusChip";

interface ContainerDetailModalProps {
  container: Container;
  isAdmin: boolean;
  onClose: () => void;
  onUpdated: () => void;
}

const STATUSES: ContainerStatus[] = [
  "Pending",
  "In Transit",
  "Approaching Port",
  "At Port",
  "Delayed",
  "Delivered",
];

export function ContainerDetailModal({
  container,
  isAdmin,
  onClose,
  onUpdated,
}: ContainerDetailModalProps) {
  const [audit, setAudit] = useState<AuditLogEntry[]>([]);
  const [status, setStatus] = useState<ContainerStatus>(container.status);
  const [eta, setEta] = useState(container.eta ?? "");
  const [notes, setNotes] = useState(container.notes ?? "");
  const [locked, setLocked] = useState(container.locked_by_human);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchContainerAudit(container.id)
      .then((entries) => {
        if (active) setAudit(entries);
      })
      .catch(() => {
        if (active) setAudit([]);
      });
    return () => {
      active = false;
    };
  }, [container.id]);

  async function handleSave() {
    setSaving(true);
    setError(null);
    try {
      await updateContainer(container.id, {
        status,
        eta: eta || null,
        notes: notes.trim() || null,
        locked_by_human: locked,
      });
      onUpdated();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update container");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h3 className="flex items-center gap-2 text-lg font-bold text-slate-900">
              {container.container_no}
              <StatusChip status={container.status} />
            </h3>
            <p className="text-xs text-slate-500">
              BL: {container.bl_no || "N/A"} · Line: {container.shipping_line || "N/A"} · Agent:{" "}
              {container.agent_email || "N/A"}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close detail modal"
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {error ? <p className="mb-3 rounded-lg bg-red-50 p-2 text-xs text-red-700">{error}</p> : null}

        {isAdmin ? (
          <div className="mb-5 space-y-3 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-slate-600">Status</span>
                <select
                  value={status}
                  onChange={(e) => setStatus(e.target.value as ContainerStatus)}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5"
                >
                  {STATUSES.map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-slate-600">ETA</span>
                <input
                  type="date"
                  value={eta}
                  onChange={(e) => setEta(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5"
                />
              </label>
            </div>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Notes</span>
              <textarea
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5"
              />
            </label>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => setLocked((v) => !v)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium ${
                  locked
                    ? "border-amber-300 bg-amber-50 text-amber-700"
                    : "border-slate-200 bg-white text-slate-600"
                }`}
              >
                {locked ? <Lock className="h-3.5 w-3.5" /> : <Unlock className="h-3.5 w-3.5" />}
                {locked ? "Locked by Human (AI blocked)" : "Unlocked (AI auto-update allowed)"}
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={handleSave}
                className="rounded-lg bg-[#2563EB] px-4 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
              >
                {saving ? "Saving..." : "Save Changes"}
              </button>
            </div>
          </div>
        ) : null}

        <div>
          <h4 className="mb-2 text-xs font-bold uppercase tracking-wide text-slate-500">
            Audit History (Immutable)
          </h4>
          {audit.length === 0 ? (
            <p className="text-xs text-slate-400">No audit entries recorded yet.</p>
          ) : (
            <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 text-xs">
              {audit.map((entry) => (
                <li key={entry.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                  <div>
                    <span className="font-semibold text-slate-700">{entry.field_name}</span>:{" "}
                    <span className="text-slate-400">{entry.old_value ?? "∅"}</span> →{" "}
                    <span className="font-medium text-slate-800">{entry.new_value ?? "∅"}</span>
                  </div>
                  <div className="text-slate-400">
                    {entry.actor} · {formatTimestamp(entry.created_at)}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
