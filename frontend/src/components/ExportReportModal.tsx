import { useState } from "react";
import { Download, FileSpreadsheet, FileText, X } from "lucide-react";
import { downloadReport } from "../services/api/client";

export function ExportReportModal({ onClose }: { onClose: () => void }) {
  const [busy, setBusy] = useState<"csv" | "xlsx" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload(format: "csv" | "xlsx") {
    setBusy(format);
    setError(null);
    try {
      await downloadReport(format);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-bold text-slate-900">Export Report</h3>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close export modal"
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        {error ? <p className="mb-3 rounded-lg bg-red-50 p-2 text-xs text-red-700">{error}</p> : null}
        <div className="space-y-2.5 text-sm">
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => handleDownload("csv")}
            className="flex w-full items-center justify-between rounded-xl border border-slate-200 px-4 py-3 font-medium text-slate-800 hover:border-blue-300 hover:bg-blue-50/40"
          >
            <span className="flex items-center gap-2.5">
              <FileText className="h-5 w-5 text-blue-600" />
              Download CSV (.csv)
            </span>
            <Download className="h-4 w-4 text-slate-400" />
          </button>
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => handleDownload("xlsx")}
            className="flex w-full items-center justify-between rounded-xl border border-slate-200 px-4 py-3 font-medium text-slate-800 hover:border-emerald-300 hover:bg-emerald-50/40"
          >
            <span className="flex items-center gap-2.5">
              <FileSpreadsheet className="h-5 w-5 text-emerald-600" />
              Download Excel (.xlsx)
            </span>
            <Download className="h-4 w-4 text-slate-400" />
          </button>
        </div>
      </div>
    </div>
  );
}
