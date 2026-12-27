import type { StatusBreakdownItem } from "../types/api";

const SLICE_COLORS: Record<string, string> = {
  "In Transit": "#2563EB",
  "Approaching Port": "#F59E0B",
  "At Port": "#10B981",
  Delayed: "#EF4444",
  Delivered: "#94A3B8",
  Pending: "#CBD5E1",
};

interface StatusDonutChartProps {
  total: number;
  breakdown: StatusBreakdownItem[];
  portLabel?: string;
}

export function StatusDonutChart({
  total,
  breakdown,
  portLabel = "Matadi",
}: StatusDonutChartProps) {
  const radius = 50;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <h2 className="mb-4 text-sm font-bold text-slate-900">Container Status Overview</h2>
      <div className="flex flex-wrap items-center gap-6">
        <div className="relative h-36 w-36 shrink-0">
          <svg viewBox="0 0 130 130" className="h-full w-full -rotate-90">
            <circle cx="65" cy="65" r={radius} fill="none" stroke="#E2E8F0" strokeWidth="18" />
            {total > 0
              ? breakdown.map((item) => {
                  if (item.count === 0) return null;
                  const dash = (item.count / total) * circumference;
                  const currentOffset = offset;
                  offset += dash;
                  return (
                    <circle
                      key={item.status}
                      cx="65"
                      cy="65"
                      r={radius}
                      fill="none"
                      stroke={SLICE_COLORS[item.status] ?? "#94A3B8"}
                      strokeWidth="18"
                      strokeDasharray={`${dash} ${circumference - dash}`}
                      strokeDashoffset={-currentOffset}
                    />
                  );
                })
              : null}
          </svg>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
            <span className="text-2xl font-bold text-slate-900">{total}</span>
            <span className="text-[11px] font-medium text-slate-500">Total</span>
          </div>
        </div>

        <ul className="min-w-[160px] flex-1 space-y-2 text-xs">
          {breakdown.map((item) => {
            const label =
              item.status === "Approaching Port"
                ? `Approaching ${portLabel}`
                : item.status === "At Port"
                  ? `At ${portLabel} Port`
                  : item.status;
            return (
              <li key={item.status} className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2 text-slate-600">
                  <span
                    className="h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: SLICE_COLORS[item.status] ?? "#94A3B8" }}
                  />
                  {label}
                </span>
                <span className="font-semibold text-slate-800">
                  {item.count}{" "}
                  <span className="font-normal text-slate-400">({item.percentage}%)</span>
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
