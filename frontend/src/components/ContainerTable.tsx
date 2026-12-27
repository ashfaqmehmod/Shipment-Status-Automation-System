import { Eye, Lock, Plus, Search } from "lucide-react";
import { formatDaysToPort, formatShortDate } from "../services/api/formatters";
import type { Container } from "../types/api";
import { CarrierBadge } from "./CarrierBadge";
import { StatusChip } from "./StatusChip";

interface ContainerTableProps {
  containers: Container[];
  loading: boolean;
  error: string | null;
  search: string;
  onSearchChange: (value: string) => void;
  statusFilter: string;
  onStatusFilterChange: (value: string) => void;
  isAdmin: boolean;
  portLabel?: string;
  onAddContainer: () => void;
  onInspect: (container: Container) => void;
  limit?: number;
}

const FILTER_OPTIONS = [
  { value: "all", label: "All Statuses" },
  { value: "In Transit", label: "In Transit" },
  { value: "Approaching Port", label: "Approaching Port" },
  { value: "At Port", label: "At Port" },
  { value: "Pending", label: "Pending" },
  { value: "Delayed", label: "Delayed" },
  { value: "Delivered", label: "Delivered" },
  { value: "pending_delayed", label: "Pending / Delayed" },
];

export function ContainerTable({
  containers,
  loading,
  error,
  search,
  onSearchChange,
  statusFilter,
  onStatusFilterChange,
  isAdmin,
  portLabel = "Matadi",
  onAddContainer,
  onInspect,
  limit,
}: ContainerTableProps) {
  const visible = limit ? containers.slice(0, limit) : containers;

  return (
    <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-4 sm:px-5">
        <h2 className="text-base font-bold text-slate-900">Containers</h2>
        <div className="flex w-full flex-wrap items-center gap-2.5 sm:w-auto">
          <div className="relative w-full sm:w-64">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search by container no, BL, vessel, etc..."
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-9 pr-3 text-sm text-slate-800 outline-none transition focus:border-blue-400 focus:bg-white"
            />
          </div>
          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => onStatusFilterChange(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-sm text-slate-700 outline-none focus:border-blue-400"
          >
            {FILTER_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          {isAdmin ? (
            <button
              type="button"
              onClick={onAddContainer}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#2563EB] px-3.5 py-1.5 text-sm font-medium text-white transition hover:bg-blue-700"
            >
              <Plus className="h-4 w-4" />
              Add Container
            </button>
          ) : null}
        </div>
      </div>

      {error ? (
        <div className="px-5 py-6 text-sm text-red-600">{error}</div>
      ) : loading ? (
        <div className="px-5 py-10 text-center text-sm text-slate-500">Loading containers...</div>
      ) : visible.length === 0 ? (
        <div className="px-5 py-10 text-center text-sm text-slate-500">
          No containers match your current search or filter.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-100 bg-slate-50/70 text-xs font-semibold text-slate-500">
              <tr>
                <th className="px-3 py-3 xl:px-4">Container No.</th>
                <th className="px-3 py-3 xl:px-4">Shipping Line</th>
                <th className="px-3 py-3 xl:px-4">Vessel Name</th>
                <th className="px-3 py-3 xl:px-4">Origin</th>
                <th className="px-3 py-3 xl:px-4">ETA / ETD</th>
                <th className="px-3 py-3 xl:px-4">Current Status</th>
                <th className="px-3 py-3 xl:px-4">Days to {portLabel}</th>
                <th className="px-3 py-3 text-right xl:px-4">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {visible.map((c) => (
                <tr key={c.id} className="transition hover:bg-slate-50/80">
                  <td className="whitespace-nowrap px-3 py-2.5 font-semibold text-slate-800 xl:px-4 xl:py-3">
                    <span className="inline-flex items-center gap-1.5">
                      {c.container_no}
                      {c.locked_by_human ? (
                        <span title="Locked by human">
                          <Lock className="h-3.5 w-3.5 text-amber-500" />
                        </span>
                      ) : null}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 xl:px-4 xl:py-3">
                    <CarrierBadge shippingLine={c.shipping_line} />
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-slate-600 xl:px-4 xl:py-3">
                    {c.vessel || "—"}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-slate-600 xl:px-4 xl:py-3">
                    {c.origin || "—"}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-slate-600 xl:px-4 xl:py-3">
                    {c.eta ? `ETA ${formatShortDate(c.eta)}` : "TBD"}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 xl:px-4 xl:py-3">
                    <StatusChip status={c.status} portLabel={portLabel} />
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-slate-600 xl:px-4 xl:py-3">
                    {formatDaysToPort(c.days_to_port, c.status)}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right xl:px-4 xl:py-3">
                    <button
                      type="button"
                      onClick={() => onInspect(c)}
                      title="Inspect container details & audit log"
                      className="rounded-lg p-1.5 text-slate-500 transition hover:bg-slate-100 hover:text-blue-600"
                    >
                      <Eye className="h-4 w-4" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
