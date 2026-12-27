import { useState, type FormEvent } from "react";
import { X } from "lucide-react";
import { createContainer } from "../services/api/endpoints";
import type { ContainerStatus } from "../types/api";

interface AddContainerModalProps {
  onClose: () => void;
  onCreated: () => void;
}

const STATUSES: ContainerStatus[] = [
  "Pending",
  "In Transit",
  "Approaching Port",
  "At Port",
  "Delayed",
  "Delivered",
];

export function AddContainerModal({ onClose, onCreated }: AddContainerModalProps) {
  const [containerNo, setContainerNo] = useState("");
  const [blNo, setBlNo] = useState("");
  const [shippingLine, setShippingLine] = useState("");
  const [agentEmail, setAgentEmail] = useState("");
  const [vessel, setVessel] = useState("");
  const [origin, setOrigin] = useState("");
  const [eta, setEta] = useState("");
  const [status, setStatus] = useState<ContainerStatus>("Pending");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await createContainer({
        container_no: containerNo.trim().toUpperCase(),
        bl_no: blNo.trim() || null,
        shipping_line: shippingLine.trim() || null,
        agent_email: agentEmail.trim() || null,
        vessel: vessel.trim() || null,
        origin: origin.trim() || null,
        eta: eta || null,
        status,
        notes: notes.trim() || null,
      });
      onCreated();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create container");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-bold text-slate-900">Add Container</h3>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3 text-sm">
          {error ? <p className="rounded-lg bg-red-50 p-2.5 text-red-700">{error}</p> : null}
          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Container No. *</span>
              <input
                required
                value={containerNo}
                onChange={(e) => setContainerNo(e.target.value)}
                placeholder="MSKU1234567"
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">BL No.</span>
              <input
                value={blNo}
                onChange={(e) => setBlNo(e.target.value)}
                placeholder="BL-9001"
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Shipping Line</span>
              <input
                value={shippingLine}
                onChange={(e) => setShippingLine(e.target.value)}
                placeholder="Maersk"
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Agent Email</span>
              <input
                type="email"
                value={agentEmail}
                onChange={(e) => setAgentEmail(e.target.value)}
                placeholder="agent@example.com"
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Vessel</span>
              <input
                value={vessel}
                onChange={(e) => setVessel(e.target.value)}
                placeholder="MSC Orion"
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Origin</span>
              <input
                value={origin}
                onChange={(e) => setOrigin(e.target.value)}
                placeholder="China"
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">ETA</span>
              <input
                type="date"
                value={eta}
                onChange={(e) => setEta(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Status</span>
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value as ContainerStatus)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              >
                {STATUSES.map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600">Notes</span>
            <textarea
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2"
            />
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-200 px-4 py-2 font-medium text-slate-600 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-lg bg-[#2563EB] px-4 py-2 font-medium text-white hover:bg-blue-700 disabled:opacity-60"
            >
              {saving ? "Saving..." : "Save Container"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
