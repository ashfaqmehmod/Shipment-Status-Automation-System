import type { ContainerStatus } from "../types/api";

const STATUS_STYLES: Record<string, string> = {
  "In Transit": "bg-blue-50 text-blue-600 border-blue-200",
  "Approaching Port": "bg-amber-50 text-amber-600 border-amber-200",
  "At Port": "bg-emerald-50 text-emerald-600 border-emerald-200",
  Delayed: "bg-red-50 text-red-600 border-red-200",
  Delivered: "bg-green-50 text-green-700 border-green-200",
  Pending: "bg-slate-100 text-slate-600 border-slate-200",
};

interface StatusChipProps {
  status: ContainerStatus | string;
  compact?: boolean;
  portLabel?: string;
}

export function StatusChip({ status, compact = false, portLabel = "Matadi" }: StatusChipProps) {
  let label = status;
  if (status === "Approaching Port") {
    label = compact ? "Approaching" : `Approaching ${portLabel}`;
  } else if (status === "At Port") {
    label = compact ? `At ${portLabel}` : `At ${portLabel} Port`;
  }
  const style = STATUS_STYLES[status] ?? STATUS_STYLES.Pending;

  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-md border px-2.5 py-0.5 text-xs font-medium ${style}`}
    >
      {label}
    </span>
  );
}
