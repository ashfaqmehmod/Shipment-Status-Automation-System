import { formatShortDate } from "../services/api/formatters";
import type { Container } from "../types/api";
import { StatusChip } from "./StatusChip";

interface UpcomingArrivalsCardProps {
  arrivals: Container[];
  portLabel?: string;
  onInspect: (container: Container) => void;
}

export function UpcomingArrivalsCard({
  arrivals,
  portLabel = "Matadi",
  onInspect,
}: UpcomingArrivalsCardProps) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <h2 className="mb-3 text-sm font-bold text-slate-900">Upcoming Arrivals (Next 10 Days)</h2>
      {arrivals.length === 0 ? (
        <p className="py-6 text-center text-xs text-slate-400">
          No containers scheduled to arrive within the next 10 days.
        </p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {arrivals.slice(0, 5).map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => onInspect(item)}
                className="flex w-full items-center justify-between gap-2 py-2.5 text-left text-xs transition hover:bg-slate-50"
              >
                <span className="w-28 shrink-0 font-semibold text-slate-800">
                  {item.container_no}
                </span>
                <span className="hidden w-24 shrink-0 truncate text-slate-500 sm:inline">
                  {item.shipping_line || "—"}
                </span>
                <span className="flex-1 truncate text-slate-600">
                  ETA {formatShortDate(item.eta)}{" "}
                  {item.days_to_port !== null ? `(${item.days_to_port} days)` : ""}
                </span>
                <StatusChip status={item.status} compact portLabel={portLabel} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
