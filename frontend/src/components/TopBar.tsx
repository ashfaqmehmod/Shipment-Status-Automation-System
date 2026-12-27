import { Bell, CalendarDays, LogOut } from "lucide-react";
import { formatRoleLabel, getInitials } from "../services/api/formatters";
import type { User } from "../types/api";

interface TopBarProps {
  user: User;
  unreadAlerts: number;
  onBellClick: () => void;
  onLogout: () => void;
}

export function TopBar({ user, unreadAlerts, onBellClick, onLogout }: TopBarProps) {
  const now = new Date();
  const dateLabel = now.toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
  const timeLabel = now.toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
  });
  const roleLabel = formatRoleLabel(user.role);

  return (
    <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 bg-white px-6 py-4">
      <div>
        <h1 className="text-xl font-bold text-slate-900">
          Welcome Back, <span className="text-[#2563EB]">{roleLabel}</span>
        </h1>
        <p className="text-xs text-slate-500">Soco Metal Container Management System</p>
      </div>

      <div className="flex items-center gap-5">
        <div className="hidden items-center gap-2 text-xs text-slate-600 sm:flex">
          <CalendarDays className="h-4 w-4 text-slate-400" />
          <div className="leading-tight">
            <div className="font-medium text-slate-700">{dateLabel}</div>
            <div className="text-slate-400">{timeLabel} (Local Time)</div>
          </div>
        </div>

        <button
          type="button"
          onClick={onBellClick}
          aria-label="Open alerts"
          className="relative rounded-full p-2 text-slate-600 transition hover:bg-slate-100"
        >
          <Bell className="h-5 w-5" />
          {unreadAlerts > 0 ? (
            <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-red-500 px-1 text-[10px] font-bold text-white">
              {unreadAlerts > 9 ? "9+" : unreadAlerts}
            </span>
          ) : null}
        </button>

        <div className="flex items-center gap-3 border-l border-slate-200 pl-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[#132238] text-xs font-bold text-white">
            {getInitials(user.full_name)}
          </div>
          <div className="hidden leading-tight md:block">
            <div className="text-sm font-semibold text-slate-800">{user.full_name}</div>
            <div className="text-xs text-slate-500">{roleLabel}</div>
          </div>
          <button
            type="button"
            onClick={onLogout}
            title="Sign out"
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </header>
  );
}
