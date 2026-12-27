import { Download, List, PlusCircle, UserCog } from "lucide-react";

interface QuickActionsCardProps {
  isAdmin: boolean;
  canExport: boolean;
  onAddContainer: () => void;
  onViewAll: () => void;
  onExport: () => void;
  onManageAgents: () => void;
}

export function QuickActionsCard({
  isAdmin,
  canExport,
  onAddContainer,
  onViewAll,
  onExport,
  onManageAgents,
}: QuickActionsCardProps) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <h2 className="mb-3 text-sm font-bold text-slate-900">Quick Actions</h2>
      <div className="grid grid-cols-2 gap-2.5 text-xs font-semibold text-slate-700">
        {isAdmin ? (
          <button
            type="button"
            onClick={onAddContainer}
            className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2.5 transition hover:border-blue-300 hover:bg-blue-50/50"
          >
            <PlusCircle className="h-4 w-4 text-[#2563EB]" />
            Add Container
          </button>
        ) : null}
        <button
          type="button"
          onClick={onViewAll}
          className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2.5 transition hover:border-blue-300 hover:bg-blue-50/50"
        >
          <List className="h-4 w-4 text-[#2563EB]" />
          View All Containers
        </button>
        {canExport ? (
          <button
            type="button"
            onClick={onExport}
            className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2.5 transition hover:border-blue-300 hover:bg-blue-50/50"
          >
            <Download className="h-4 w-4 text-[#2563EB]" />
            Export Report
          </button>
        ) : null}
        <button
          type="button"
          onClick={onManageAgents}
          className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2.5 transition hover:border-blue-300 hover:bg-blue-50/50"
        >
          <UserCog className="h-4 w-4 text-[#2563EB]" />
          Manage Agents
        </button>
      </div>
    </section>
  );
}
