import { CalendarClock, Container } from "lucide-react";
import type { PortStatusSummary } from "../types/api";

export function PortStatusCard({ status }: { status: PortStatusSummary }) {
  const shortPort = status.port_name.replace(/\s+Port$/i, "");

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-bold text-slate-900">{status.port_name} Status</h2>
        <span
          className={`inline-flex items-center gap-1.5 text-xs font-semibold ${
            status.agent_paused ? "text-amber-600" : "text-emerald-600"
          }`}
        >
          <span
            className={`h-2 w-2 rounded-full ${
              status.agent_paused ? "bg-amber-500" : "bg-emerald-500"
            }`}
          />
          {status.agent_paused ? "Paused" : "Live"}
        </span>
      </div>

      {/* Inline harbor illustration avoids external hotlinked image dependencies */}
      <svg
        viewBox="0 0 320 96"
        className="mb-3 h-24 w-full rounded-lg border border-slate-100"
        aria-label={`${status.port_name} harbor illustration`}
      >
        <defs>
          <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#dbeafe" />
            <stop offset="100%" stopColor="#f0f9ff" />
          </linearGradient>
          <linearGradient id="water" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#38bdf8" />
            <stop offset="100%" stopColor="#1e40af" />
          </linearGradient>
        </defs>
        <rect width="320" height="58" fill="url(#sky)" />
        <rect y="58" width="320" height="38" fill="url(#water)" />
        <path d="M0 58 Q80 42 160 54 T320 50 V58 Z" fill="#94a3b8" opacity="0.4" />
        <rect x="30" y="42" width="110" height="16" fill="#334155" />
        <rect x="38" y="34" width="22" height="8" fill="#2563EB" />
        <rect x="64" y="34" width="22" height="8" fill="#EF4444" />
        <rect x="90" y="34" width="22" height="8" fill="#10B981" />
        <rect x="116" y="30" width="16" height="12" fill="#f8fafc" />
        <path d="M210 58 V24 L245 24 M218 24 L218 58" stroke="#1e293b" strokeWidth="3" fill="none" />
        <path d="M262 58 V20 L300 20 M270 20 L270 58" stroke="#1e293b" strokeWidth="3" fill="none" />
        <rect x="195" y="48" width="125" height="10" fill="#64748b" />
        <rect x="200" y="72" width="38" height="3" rx="1.5" fill="#bae6fd" opacity="0.6" />
        <rect x="255" y="80" width="44" height="3" rx="1.5" fill="#bae6fd" opacity="0.5" />
      </svg>

      <div className="grid grid-cols-2 gap-3">
        <div className="rounded-lg bg-slate-50 p-3">
          <div className="text-[11px] font-medium text-slate-500">Containers at {shortPort}</div>
          <div className="mt-1 flex items-center gap-2 text-lg font-bold text-slate-900">
            <Container className="h-4 w-4 text-[#1E3A5F]" />
            {status.containers_at_port}
          </div>
        </div>
        <div className="rounded-lg bg-slate-50 p-3">
          <div className="text-[11px] font-medium text-slate-500">Expected in next 7 days</div>
          <div className="mt-1 flex items-center gap-2 text-lg font-bold text-slate-900">
            <CalendarClock className="h-4 w-4 text-[#2563EB]" />
            {status.expected_next_7_days}
          </div>
        </div>
      </div>
    </section>
  );
}
