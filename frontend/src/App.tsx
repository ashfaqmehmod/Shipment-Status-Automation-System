/**
 * Root application shell.
 * Execution flow:
 * 1. Check AuthProvider session state; show LoginPage when unauthenticated.
 * 2. Render navy Sidebar + TopBar matching the Soco Metal Container Management System mockup.
 * 3. Route between Dashboard, Containers, Review Queue, Alerts, Agents, and Settings views.
 * 4. Open shared Add Container, Container Detail (with audit log), and Export Report modals.
 */

import { useCallback, useState } from "react";
import { AddContainerModal } from "./components/AddContainerModal";
import { ContainerDetailModal } from "./components/ContainerDetailModal";
import { ExportReportModal } from "./components/ExportReportModal";
import { Sidebar } from "./components/Sidebar";
import { TopBar } from "./components/TopBar";
import { AuthProvider, useAuth } from "./hooks/useAuth";
import { AgentsPage } from "./pages/AgentsPage";
import { AlertsPage } from "./pages/AlertsPage";
import { ContainersPage } from "./pages/ContainersPage";
import { DashboardPage } from "./pages/DashboardPage";
import { LoginPage } from "./pages/LoginPage";
import { ReviewQueuePage } from "./pages/ReviewQueuePage";
import { SettingsPage } from "./pages/SettingsPage";
import type { Container, DashboardOverview, NavSection } from "./types/api";

function WorkspaceShell() {
  const { user, loading, isAdmin, canExport, logout } = useAuth();
  const [section, setSection] = useState<NavSection>("dashboard");
  const [unreadAlerts, setUnreadAlerts] = useState(0);
  const [pendingReviews, setPendingReviews] = useState(0);
  const [portLabel, setPortLabel] = useState("Matadi");
  const [refreshToken, setRefreshToken] = useState(0);
  const [showAdd, setShowAdd] = useState(false);
  const [showExport, setShowExport] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [selectedContainer, setSelectedContainer] = useState<Container | null>(null);

  const handleOverviewLoaded = useCallback((overview: DashboardOverview) => {
    setUnreadAlerts(overview.unread_alerts_count);
    setPendingReviews(overview.pending_review_count);
    setPortLabel(overview.port_status.port_name.replace(/\s+Port$/i, ""));
  }, []);

  const triggerRefresh = useCallback(() => {
    setRefreshToken((n) => n + 1);
  }, []);

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F4F6FA] text-sm text-slate-500">
        Loading session...
      </div>
    );
  }
  if (!user) {
    return <LoginPage />;
  }

  function handleNavSelect(next: NavSection) {
    if (next === "reports") {
      setShowExport(true);
      return;
    }
    setSection(next);
  }

  return (
    <div className="flex min-h-screen overflow-x-hidden bg-[#F4F6FA]">
      <Sidebar
        active={section}
        onSelect={handleNavSelect}
        unreadAlerts={unreadAlerts}
        pendingReviews={pendingReviews}
        canExport={canExport}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          user={user}
          unreadAlerts={unreadAlerts}
          onBellClick={() => setSection("alerts")}
          onLogout={logout}
          onMenuClick={() => setMobileNavOpen(true)}
        />

        <main className="flex-1 p-4 sm:p-5 lg:p-6">
          {section === "dashboard" ? (
            <DashboardPage
              isAdmin={isAdmin}
              canExport={canExport}
              refreshToken={refreshToken}
              onNavigate={handleNavSelect}
              onOpenAdd={() => setShowAdd(true)}
              onOpenExport={() => setShowExport(true)}
              onInspect={setSelectedContainer}
              onOverviewLoaded={handleOverviewLoaded}
            />
          ) : null}
          {section === "containers" ? (
            <ContainersPage
              isAdmin={isAdmin}
              canExport={canExport}
              refreshToken={refreshToken}
              portLabel={portLabel}
              onOpenAdd={() => setShowAdd(true)}
              onOpenExport={() => setShowExport(true)}
              onInspect={setSelectedContainer}
            />
          ) : null}
          {section === "review_queue" ? (
            <ReviewQueuePage isAdmin={isAdmin} onChanged={triggerRefresh} />
          ) : null}
          {section === "alerts" ? (
            <AlertsPage canAcknowledge={canExport} onChanged={triggerRefresh} />
          ) : null}
          {section === "agents" ? <AgentsPage isAdmin={isAdmin} /> : null}
          {section === "settings" ? <SettingsPage isAdmin={isAdmin} /> : null}
        </main>
      </div>

      {showAdd ? (
        <AddContainerModal onClose={() => setShowAdd(false)} onCreated={triggerRefresh} />
      ) : null}
      {showExport ? <ExportReportModal onClose={() => setShowExport(false)} /> : null}
      {selectedContainer ? (
        <ContainerDetailModal
          container={selectedContainer}
          isAdmin={isAdmin}
          onClose={() => setSelectedContainer(null)}
          onUpdated={triggerRefresh}
        />
      ) : null}
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <WorkspaceShell />
    </AuthProvider>
  );
}
