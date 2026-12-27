import { useCallback, useEffect, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { ContainerTable } from "../components/ContainerTable";
import { useDebounce } from "../hooks/useDebounce";
import { fetchContainers, triggerSheetSync } from "../services/api/endpoints";
import type { Container } from "../types/api";

interface ContainersPageProps {
  isAdmin: boolean;
  canExport: boolean;
  refreshToken: number;
  portLabel: string;
  onOpenAdd: () => void;
  onOpenExport: () => void;
  onInspect: (container: Container) => void;
}

export function ContainersPage({
  isAdmin,
  canExport,
  refreshToken,
  portLabel,
  onOpenAdd,
  onOpenExport,
  onInspect,
}: ContainersPageProps) {
  const [containers, setContainers] = useState<Container[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const debouncedSearch = useDebounce(search, 300);

  const loadRows = useCallback(async () => {
    try {
      const rows = await fetchContainers({ search: debouncedSearch, status: statusFilter });
      setContainers(rows);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load containers");
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, statusFilter]);

  useEffect(() => {
    void loadRows();
  }, [loadRows, refreshToken]);

  async function handleSync() {
    setSyncing(true);
    setMessage(null);
    try {
      const summary = await triggerSheetSync();
      setMessage(
        `Sync complete: ${summary.pulled_from_sheet} pulled, ${summary.pushed_to_sheet} pushed, ${summary.created_in_db} created.`,
      );
      await loadRows();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sheet sync failed");
    } finally {
      setSyncing(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900">All Containers</h2>
          <p className="text-xs text-slate-500">
            Search, filter, inspect immutable audit logs, or sync with Google Sheets.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {canExport ? (
            <button
              type="button"
              onClick={onOpenExport}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-4 w-4" />
              Export Report
            </button>
          ) : null}
          {isAdmin ? (
            <button
              type="button"
              disabled={syncing}
              onClick={handleSync}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#132238] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#1f3554] disabled:opacity-60"
            >
              <RefreshCw className={`h-4 w-4 ${syncing ? "animate-spin" : ""}`} />
              {syncing ? "Syncing..." : "Sync Sheet Now"}
            </button>
          ) : null}
        </div>
      </div>

      {message ? (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-700">
          {message}
        </div>
      ) : null}

      <ContainerTable
        containers={containers}
        loading={loading}
        error={error}
        search={search}
        onSearchChange={setSearch}
        statusFilter={statusFilter}
        onStatusFilterChange={setStatusFilter}
        isAdmin={isAdmin}
        portLabel={portLabel}
        onAddContainer={onOpenAdd}
        onInspect={onInspect}
      />
    </div>
  );
}
