import { Bell, CalendarDays, LogOut, Menu } from "lucide-react";
import { formatRoleLabel, getInitials } from "../services/api/formatters";
import type { User } from "../types/api";

interface TopBarProps {
  user: User;
  unreadAlerts: number;
  onBellClick: () => void;
  onLogout: () => void;
  onMenuClick?: () => void;
}

export function TopBar({ user, unreadAlerts, onBellClick, onLogout, onMenuClick }: TopBarProps) {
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
    <header className="flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 sm:px-6 sm:py-4">
      <div className="flex min-w-0 items-center gap-3">
        {onMenuClick ? (
          <button
            type="button"
            onClick={onMenuClick}
            aria-label="Open navigation menu"
            className="shrink-0 rounded-lg p-1.5 text-slate-600 transition hover:bg-slate-100 lg:hidden"
          >
            <Menu className="h-5 w-5" />
          </button>
        ) : null}
        <div className="min-w-0">
          <h1 className="truncate text-base font-bold text-slate-900 sm:text-xl">
            Welcome Back, <span className="text-[#2563EB]">{roleLabel}</span>
          </h1>
          <p className="truncate text-[11px] text-slate-500 sm:text-xs">
            Soco Metal Container Management System
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2 sm:gap-5">
        <div className="hidden items-center gap-2 text-xs text-slate-600 md:flex">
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

        <div className="flex items-center gap-2 border-l border-slate-200 pl-2 sm:gap-3 sm:pl-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-[#132238] text-xs font-bold text-white sm:h-9 sm:w-9">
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
