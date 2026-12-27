import { useCallback, useEffect, useState } from "react";
import { Check, X } from "lucide-react";
import {
  approveReviewItem,
  fetchReviewQueue,
  rejectReviewItem,
} from "../services/api/endpoints";
import { formatShortDate } from "../services/api/formatters";
import type { ContainerStatus, ReviewQueueItem } from "../types/api";
import { StatusChip } from "../components/StatusChip";

const STATUSES: ContainerStatus[] = [
  "Pending",
  "In Transit",
  "Approaching Port",
  "At Port",
  "Delayed",
  "Delivered",
];

function ReviewCard({
  item,
  isAdmin,
  onResolved,
}: {
  item: ReviewQueueItem;
  isAdmin: boolean;
  onResolved: () => void;
}) {
  const [status, setStatus] = useState<string>(item.proposed_status ?? item.current_status);
  const [eta, setEta] = useState<string>(item.proposed_eta ?? item.current_eta ?? "");
  const [notes, setNotes] = useState<string>(item.proposed_notes ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleApprove() {
    setBusy(true);
    setError(null);
    try {
      await approveReviewItem(item.id, {
        status: status || undefined,
        eta: eta || null,
        notes: notes.trim() || null,
      });
      onResolved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleReject() {
    setBusy(true);
    setError(null);
    try {
      await rejectReviewItem(item.id, "Rejected via Review Queue UI");
      onResolved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Rejection failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="text-base font-bold text-slate-900">{item.container_no}</span>
          <StatusChip status={item.current_status} />
          <span className="text-xs text-slate-400">→</span>
          {item.proposed_status ? <StatusChip status={item.proposed_status} /> : null}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {item.confidence ? (
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-600">
              Confidence: {Math.round(Number(item.confidence) * 100)}%
            </span>
          ) : null}
          {item.reason.split(",").map((r) => (
            <span
              key={r}
              className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 font-semibold text-amber-700"
            >
              {r}
            </span>
          ))}
        </div>
      </div>

      <p className="mb-3 text-xs text-slate-500">
        Current ETA: {formatShortDate(item.current_eta)} · Proposed ETA:{" "}
        {formatShortDate(item.proposed_eta)}
      </p>

      {error ? <p className="mb-3 rounded-lg bg-red-50 p-2 text-xs text-red-700">{error}</p> : null}

      {isAdmin && item.status === "pending" ? (
        <div className="space-y-3 border-t border-slate-100 pt-3 text-sm">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Approved Status</span>
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5"
              >
                {STATUSES.map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Approved ETA</span>
              <input
                type="date"
                value={eta}
                onChange={(e) => setEta(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5"
              />
            </label>
          </div>
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600">Notes</span>
            <input
              type="text"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5"
            />
          </label>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={handleReject}
              className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-3.5 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50 disabled:opacity-60"
            >
              <X className="h-3.5 w-3.5" />
              Reject
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={handleApprove}
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
            >
              <Check className="h-3.5 w-3.5" />
              Approve &amp; Apply
            </button>
          </div>
        </div>
      ) : (
        <div className="text-xs font-medium text-slate-500">
          Status: <span className="uppercase">{item.status}</span>
          {item.resolution_notes ? ` · ${item.resolution_notes}` : ""}
        </div>
      )}
    </article>
  );
}

export function ReviewQueuePage({
  isAdmin,
  onChanged,
}: {
  isAdmin: boolean;
  onChanged: () => void;
}) {
  const [filter, setFilter] = useState<"pending" | "approved" | "rejected">("pending");
  const [items, setItems] = useState<ReviewQueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setItems(await fetchReviewQueue(filter));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load review queue");
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900">Human Review Queue</h2>
          <p className="text-xs text-slate-500">
            Low-confidence, locked, invalid-transition, and large ETA jump updates wait here before
            touching PostgreSQL or Google Sheets.
          </p>
        </div>
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1 text-xs font-semibold">
          {(["pending", "approved", "rejected"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setFilter(tab)}
              className={`rounded-md px-3 py-1.5 capitalize transition ${
                filter === tab ? "bg-[#132238] text-white" : "text-slate-600 hover:bg-slate-50"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>
      </div>

      {error ? <p className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p> : null}
      {loading ? (
        <p className="py-8 text-center text-sm text-slate-500">Loading flagged updates...</p>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
          No {filter} items in the Review Queue.
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <ReviewCard
              key={item.id}
              item={item}
              isAdmin={isAdmin}
              onResolved={() => {
                void load();
                onChanged();
              }}
            />
          ))}
        </div>
      )}
    </div>
  );
}
