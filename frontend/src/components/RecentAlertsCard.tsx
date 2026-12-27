import { AlertTriangle, CheckCircle2, Clock, Info } from "lucide-react";
import { formatTimestamp } from "../services/api/formatters";
import type { AlertItem } from "../types/api";

interface RecentAlertsCardProps {
  alerts: AlertItem[];
  onViewAll: () => void;
  onAcknowledge?: (id: number) => void;
  canAcknowledge?: boolean;
}

const ALERT_ICON: Record<AlertItem["alert_type"], { icon: typeof Info; cls: string }> = {
  approaching_port: { icon: Clock, cls: "bg-amber-100 text-amber-600" },
  arrived_at_port: { icon: CheckCircle2, cls: "bg-emerald-100 text-emerald-600" },
  delayed: { icon: AlertTriangle, cls: "bg-red-100 text-red-600" },
  in_transit: { icon: Info, cls: "bg-blue-100 text-blue-600" },
};

export function RecentAlertsCard({
  alerts,
  onViewAll,
  onAcknowledge,
  canAcknowledge = false,
}: RecentAlertsCardProps) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-bold text-slate-900">Recent Alerts</h2>
        <button
          type="button"
          onClick={onViewAll}
          className="text-xs font-semibold text-[#2563EB] hover:underline"
        >
          View All
        </button>
      </div>
      {alerts.length === 0 ? (
        <p className="py-6 text-center text-xs text-slate-400">No alerts yet.</p>
      ) : (
        <ul className="space-y-3">
          {alerts.slice(0, 4).map((alert) => {
            const meta = ALERT_ICON[alert.alert_type] ?? ALERT_ICON.in_transit;
            const Icon = meta.icon;
            return (
              <li key={alert.id} className="flex items-start gap-3">
                <span
                  className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${meta.cls}`}
                >
                  <Icon className="h-4 w-4" />
                </span>
                <div className="min-w-0 flex-1 text-xs">
                  <div className="font-semibold text-slate-800">{alert.message}</div>
                  <div className="mt-0.5 flex items-center justify-between gap-2 text-slate-400">
                    <span>{formatTimestamp(alert.created_at)}</span>
                    {!alert.is_read && canAcknowledge && onAcknowledge ? (
                      <button
                        type="button"
                        onClick={() => onAcknowledge(alert.id)}
                        className="font-medium text-blue-600 hover:underline"
                      >
                        Mark read
                      </button>
                    ) : null}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
