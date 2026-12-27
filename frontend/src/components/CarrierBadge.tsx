const CARRIER_META: Record<string, { abbr: string; bg: string; fg: string }> = {
  maersk: { abbr: "M", bg: "bg-sky-100", fg: "text-sky-700" },
  "hapag-lloyd": { abbr: "HL", bg: "bg-orange-100", fg: "text-orange-700" },
  hapag: { abbr: "HL", bg: "bg-orange-100", fg: "text-orange-700" },
  "cma cgm": { abbr: "CM", bg: "bg-indigo-100", fg: "text-indigo-700" },
  evergreen: { abbr: "EG", bg: "bg-emerald-100", fg: "text-emerald-700" },
  msc: { abbr: "MS", bg: "bg-amber-100", fg: "text-amber-700" },
  oocl: { abbr: "OO", bg: "bg-rose-100", fg: "text-rose-700" },
};

export function CarrierBadge({ shippingLine }: { shippingLine: string | null }) {
  if (!shippingLine) {
    return <span className="text-slate-400">—</span>;
  }
  const key = shippingLine.trim().toLowerCase();
  const meta = CARRIER_META[key] ?? {
    abbr: shippingLine.slice(0, 2).toUpperCase(),
    bg: "bg-slate-100",
    fg: "text-slate-600",
  };
  return (
    <div className="flex items-center gap-2">
      <span
        className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-[10px] font-bold ${meta.bg} ${meta.fg}`}
      >
        {meta.abbr}
      </span>
      <span className="text-slate-700">{shippingLine}</span>
    </div>
  );
}
