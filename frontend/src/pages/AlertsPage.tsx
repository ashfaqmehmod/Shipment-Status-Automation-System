import { useCallback, useEffect, useState } from "react";
import { fetchAlerts, markAlertRead } from "../services/api/endpoints";
import { formatTimestamp } from "../services/api/formatters";
import type { AlertItem } from "../types/api";

export function AlertsPage({
  canAcknowledge,
  onChanged,
}: {
  canAcknowledge: boolean;
  onChanged: () => void;
}) {
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setAlerts(await fetchAlerts(unreadOnly, 100));
    } finally {
      setLoading(false);
    }
  }, [unreadOnly]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleRead(id: number) {
    await markAlertRead(id);
    await load();
    onChanged();
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900">Shipment Alerts</h2>
          <p className="text-xs text-slate-500">
            Approaching port, arrived at port, delayed, and in-transit notifications.
          </p>
        </div>
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1 text-xs font-semibold">
          <button
            type="button"
            onClick={() => setUnreadOnly(false)}
            className={`rounded-md px-3 py-1.5 ${!unreadOnly ? "bg-[#132238] text-white" : "text-slate-600"}`}
          >
            All
          </button>
          <button
            type="button"
            onClick={() => setUnreadOnly(true)}
            className={`rounded-md px-3 py-1.5 ${unreadOnly ? "bg-[#132238] text-white" : "text-slate-600"}`}
          >
            Unread
          </button>
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
        {loading ? (
          <p className="p-8 text-center text-sm text-slate-500">Loading alerts...</p>
        ) : alerts.length === 0 ? (
          <p className="p-8 text-center text-sm text-slate-500">No alerts found.</p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {alerts.map((alert) => (
              <li key={alert.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 text-sm">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-slate-900">{alert.message}</span>
                    {!alert.is_read ? (
                      <span className="rounded-full bg-blue-100 px-2 py-0.5 text-[10px] font-bold text-blue-700">
                        UNREAD
                      </span>
                    ) : null}
                  </div>
                  <div className="mt-0.5 text-xs text-slate-400">
                    {alert.container_no} · {alert.severity.toUpperCase()} ·{" "}
                    {formatTimestamp(alert.created_at)}
                  </div>
                </div>
                {!alert.is_read && canAcknowledge ? (
                  <button
                    type="button"
                    onClick={() => handleRead(alert.id)}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Mark as Read
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
