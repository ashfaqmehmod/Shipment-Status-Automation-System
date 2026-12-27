import { useCallback, useEffect, useState } from "react";
import { ContainerTable } from "../components/ContainerTable";
import { PortStatusCard } from "../components/PortStatusCard";
import { QuickActionsCard } from "../components/QuickActionsCard";
import { RecentAlertsCard } from "../components/RecentAlertsCard";
import { StatusDonutChart } from "../components/StatusDonutChart";
import { SummaryCards } from "../components/SummaryCards";
import { UpcomingArrivalsCard } from "../components/UpcomingArrivalsCard";
import { useDebounce } from "../hooks/useDebounce";
import { usePolling } from "../hooks/usePolling";
import { fetchAlerts, fetchContainers, fetchDashboardOverview, markAlertRead } from "../services/api/endpoints";
import type { AlertItem, Container, DashboardOverview, NavSection } from "../types/api";

interface DashboardPageProps {
  isAdmin: boolean;
  canExport: boolean;
  refreshToken: number;
  onNavigate: (section: NavSection) => void;
  onOpenAdd: () => void;
  onOpenExport: () => void;
  onInspect: (container: Container) => void;
  onOverviewLoaded: (overview: DashboardOverview) => void;
}

export function DashboardPage({
  isAdmin,
  canExport,
  refreshToken,
  onNavigate,
  onOpenAdd,
  onOpenExport,
  onInspect,
  onOverviewLoaded,
}: DashboardPageProps) {
  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [containers, setContainers] = useState<Container[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const debouncedSearch = useDebounce(search, 300);

  const loadData = useCallback(async () => {
    try {
      const [ov, rows, recentAlerts] = await Promise.all([
        fetchDashboardOverview(),
        fetchContainers({ search: debouncedSearch, status: statusFilter }),
        fetchAlerts(false, 6),
      ]);
      setOverview(ov);
      setContainers(rows);
      setAlerts(recentAlerts);
      setError(null);
      onOverviewLoaded(ov);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, statusFilter, onOverviewLoaded]);

  useEffect(() => {
    void loadData();
  }, [loadData, refreshToken]);

  // Poll every 30s so Sheet edits or incoming email updates surface within 60s.
  usePolling(loadData, 30_000);

  async function handleAcknowledge(id: number) {
    await markAlertRead(id);
    await loadData();
  }

  const portLabel = overview?.port_status.port_name.replace(/\s+Port$/i, "") ?? "Matadi";

  return (
    <div className="space-y-5">
      {overview ? (
        <SummaryCards overview={overview} onFilterSelect={(key) => setStatusFilter(key)} />
      ) : null}

      {/* Keep full-width table on 1280px laptops; side-by-side rail activates on 2xl (1536px+) so all columns stay visible. */}
      <div className="grid grid-cols-1 gap-5 2xl:grid-cols-[1fr_300px]">
        <div className="min-w-0 space-y-5">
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
            limit={10}
          />

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            {overview ? (
              <StatusDonutChart
                total={overview.total_containers}
                breakdown={overview.status_breakdown}
                portLabel={portLabel}
              />
            ) : null}
            <UpcomingArrivalsCard
              arrivals={overview?.upcoming_arrivals ?? []}
              portLabel={portLabel}
              onInspect={onInspect}
            />
          </div>
        </div>

        <div className="grid grid-cols-1 gap-5 md:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-1">
          <RecentAlertsCard
            alerts={alerts}
            onViewAll={() => onNavigate("alerts")}
            onAcknowledge={handleAcknowledge}
            canAcknowledge={canExport}
          />
          {overview ? <PortStatusCard status={overview.port_status} /> : null}
          <QuickActionsCard
            isAdmin={isAdmin}
            canExport={canExport}
            onAddContainer={onOpenAdd}
            onViewAll={() => onNavigate("containers")}
            onExport={onOpenExport}
            onManageAgents={() => onNavigate("agents")}
          />
        </div>
      </div>
    </div>
  );
}
