import { AlertTriangle, Anchor, Container, ShieldCheck, Ship } from "lucide-react";
import type { DashboardOverview } from "../types/api";

interface SummaryCardsProps {
  overview: DashboardOverview;
  onFilterSelect?: (statusKey: string) => void;
}

function pct(count: number, total: number): string {
  if (total === 0) return "0% of total";
  return `${Math.round((count / total) * 100)}% of total`;
}

export function SummaryCards({ overview, onFilterSelect }: SummaryCardsProps) {
  const portShort = overview.port_status.port_name.replace(/\s+Port$/i, "");
  const cards = [
    {
      label: "Total Containers",
      value: overview.total_containers,
      sub: `+${overview.created_this_month} this month`,
      subColor: "text-emerald-600",
      icon: Container,
      iconBg: "bg-slate-100 text-[#1E3A5F]",
      filter: "all",
    },
    {
      label: "In Transit",
      value: overview.in_transit,
      sub: pct(overview.in_transit, overview.total_containers),
      subColor: "text-blue-600",
      icon: Ship,
      iconBg: "bg-blue-50 text-blue-600",
      filter: "In Transit",
    },
    {
      label: `At ${portShort} Port`,
      value: overview.at_port,
      sub: pct(overview.at_port, overview.total_containers),
      subColor: "text-amber-600",
      icon: Anchor,
      iconBg: "bg-amber-50 text-amber-600",
      filter: "At Port",
    },
    {
      label: "Delivered",
      value: overview.delivered,
      sub: pct(overview.delivered, overview.total_containers),
      subColor: "text-emerald-600",
      icon: ShieldCheck,
      iconBg: "bg-emerald-50 text-emerald-600",
      filter: "Delivered",
    },
    {
      label: "Pending / Delayed",
      value: overview.pending_or_delayed,
      sub: pct(overview.pending_or_delayed, overview.total_containers),
      subColor: "text-red-600",
      icon: AlertTriangle,
      iconBg: "bg-red-50 text-red-600",
      filter: "pending_delayed",
    },
  ];

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
      {cards.map((card) => {
        const Icon = card.icon;
        return (
          <button
            key={card.label}
            type="button"
            onClick={() => onFilterSelect?.(card.filter)}
            className="flex items-center gap-4 rounded-xl border border-slate-200 bg-white p-4 text-left shadow-sm transition hover:border-blue-300"
          >
            <div
              className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-full ${card.iconBg}`}
            >
              <Icon className="h-6 w-6" />
            </div>
            <div className="min-w-0">
              <div className="truncate text-xs font-medium text-slate-500">{card.label}</div>
              <div className="text-2xl font-bold text-slate-900">{card.value}</div>
              <div className={`text-[11px] font-medium ${card.subColor}`}>{card.sub}</div>
            </div>
          </button>
        );
      })}
    </div>
  );
}
