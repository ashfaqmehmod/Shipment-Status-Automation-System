import {
  BarChart3,
  Bell,
  Box,
  ClipboardCheck,
  LayoutDashboard,
  Settings,
  Table2,
  Users,
  X,
} from "lucide-react";
import type { NavSection } from "../types/api";

interface SidebarProps {
  active: NavSection;
  onSelect: (section: NavSection) => void;
  unreadAlerts: number;
  pendingReviews: number;
  canExport: boolean;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
}

export function Sidebar({
  active,
  onSelect,
  unreadAlerts,
  pendingReviews,
  canExport,
  mobileOpen = false,
  onCloseMobile,
}: SidebarProps) {
  const navItems: Array<{
    id: NavSection;
    label: string;
    icon: typeof LayoutDashboard;
    badge?: number;
  }> = [
    { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
    { id: "containers", label: "Containers", icon: Table2 },
    { id: "review_queue", label: "Review Queue", icon: ClipboardCheck, badge: pendingReviews },
    { id: "alerts", label: "Alerts", icon: Bell, badge: unreadAlerts },
    { id: "agents", label: "Agents", icon: Users },
    ...(canExport ? [{ id: "reports" as NavSection, label: "Reports", icon: BarChart3 }] : []),
    { id: "settings", label: "Settings", icon: Settings },
  ];

  function handleSelect(id: NavSection) {
    onSelect(id);
    onCloseMobile?.();
  }

  return (
    <>
      {mobileOpen ? (
        <button
          type="button"
          aria-label="Close navigation menu"
          onClick={onCloseMobile}
          className="fixed inset-0 z-30 bg-slate-900/50 backdrop-blur-[1px] lg:hidden"
        />
      ) : null}

      {/* WHY: Off-canvas drawer on narrow viewports so mobile content gets full width instead of being squeezed beside a 240px rail. */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-60 shrink-0 flex-col bg-[#132238] text-slate-200 transition-transform duration-200 ease-out lg:static lg:translate-x-0 ${
          mobileOpen ? "translate-x-0 shadow-2xl" : "-translate-x-full"
        }`}
      >
        <div className="flex items-center justify-between gap-2 px-5 py-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-white/10 text-white">
              <Box className="h-5 w-5" />
            </div>
            <div className="leading-tight">
              <div className="text-base font-bold tracking-wide text-white">SOCO METAL</div>
              <div className="text-[11px] text-slate-400">Mattress Manufacturer</div>
            </div>
          </div>
          {onCloseMobile ? (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation menu"
              className="rounded-lg p-1 text-slate-400 hover:bg-white/10 hover:text-white lg:hidden"
            >
              <X className="h-5 w-5" />
            </button>
          ) : null}
        </div>

        <nav className="mt-2 flex-1 space-y-1 overflow-y-auto px-3">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = active === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleSelect(item.id)}
                className={`flex w-full items-center justify-between rounded-lg px-3.5 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? "bg-[#243B5E] text-white shadow-sm"
                    : "text-slate-300 hover:bg-white/5 hover:text-white"
                }`}
              >
                <span className="flex items-center gap-3">
                  <Icon className="h-4 w-4" />
                  {item.label}
                </span>
                {item.badge && item.badge > 0 ? (
                  <span className="rounded-full bg-red-500 px-2 py-0.5 text-[11px] font-semibold text-white">
                    {item.badge}
                  </span>
                ) : null}
              </button>
            );
          })}
        </nav>

        <div className="border-t border-white/10 px-5 py-6">
          <p className="text-xs leading-relaxed text-slate-400">
            Better Tracking
            <br />
            Smoother Imports
            <br />
            Stronger Supply Chain
          </p>
          <svg viewBox="0 0 180 56" className="mt-4 w-full opacity-25" aria-hidden="true">
            <path
              d="M12 36 L65 18 L168 32 L115 50 Z"
              fill="none"
              stroke="#94a3b8"
              strokeWidth="1.5"
            />
            <path
              d="M12 36 V44 L115 54 L168 38 V32"
              fill="none"
              stroke="#94a3b8"
              strokeWidth="1.2"
            />
          </svg>
        </div>
      </aside>
    </>
  );
}
