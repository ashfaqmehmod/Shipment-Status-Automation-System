import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest, setStoredToken } from "../services/api/client";
import { DashboardPage } from "../pages/DashboardPage";
import { ReviewQueuePage } from "../pages/ReviewQueuePage";
import type { AlertItem, Container, DashboardOverview, ReviewQueueItem } from "../types/api";

const SAMPLE_OVERVIEW: DashboardOverview = {
  total_containers: 58,
  created_this_month: 6,
  in_transit: 34,
  approaching_port: 5,
  at_port: 12,
  delivered: 8,
  delayed: 3,
  pending: 1,
  pending_or_delayed: 4,
  unread_alerts_count: 3,
  pending_review_count: 2,
  status_breakdown: [
    { status: "In Transit", count: 34, percentage: 59 },
    { status: "Approaching Port", count: 5, percentage: 9 },
    { status: "At Port", count: 12, percentage: 21 },
    { status: "Delayed", count: 3, percentage: 5 },
    { status: "Delivered", count: 8, percentage: 14 },
    { status: "Pending", count: 1, percentage: 2 },
  ],
  upcoming_arrivals: [
    {
      id: 1,
      container_no: "CMAU9876543",
      bl_no: "BL-1",
      shipping_line: "CMA CGM",
      agent_email: "agent@example.com",
      agent_id: null,
      vessel: "CMA CGM Belem",
      origin: "China",
      eta: "2027-01-01",
      status: "Approaching Port",
      days_to_port: 5,
      last_checked: null,
      last_emailed: null,
      source_email_id: null,
      confidence: "0.92",
      locked_by_human: false,
      notes: null,
      sheet_row_index: 2,
      created_at: "2026-12-27T08:00:00Z",
      updated_at: "2026-12-27T08:00:00Z",
    },
  ],
  port_status: {
    port_name: "Matadi Port",
    containers_at_port: 12,
    expected_next_7_days: 8,
    agent_paused: false,
    worker_last_heartbeat: "2026-12-27T09:00:00Z",
  },
};

const SAMPLE_CONTAINERS: Container[] = SAMPLE_OVERVIEW.upcoming_arrivals;

const SAMPLE_ALERTS: AlertItem[] = [
  {
    id: 10,
    container_id: 1,
    container_no: "CMAU9876543",
    alert_type: "approaching_port",
    severity: "warning",
    message: "CMAU9876543 is approaching Matadi in 5 days",
    metadata_json: null,
    is_read: false,
    acknowledged_by: null,
    created_at: "2026-12-27T09:00:00Z",
  },
];

const SAMPLE_REVIEW_ITEM: ReviewQueueItem = {
  id: 7,
  container_id: 1,
  container_no: "CMAU9876543",
  current_status: "In Transit",
  current_eta: "2027-01-01",
  email_message_id: 3,
  proposed_status: "Delayed",
  proposed_eta: "2027-01-25",
  proposed_notes: "Weather rollover",
  confidence: "0.60",
  reason: "low_confidence,eta_jump_gt_14d",
  status: "pending",
  reviewed_by: null,
  reviewed_at: null,
  resolution_notes: null,
  created_at: "2026-12-27T09:00:00Z",
};

function mockFetch(routes: Record<string, unknown>) {
  return vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const key = String(url);
    for (const [pattern, payload] of Object.entries(routes)) {
      if (key.includes(pattern)) {
        if (payload === 204) {
          return new Response(null, { status: 204 });
        }
        return new Response(JSON.stringify(payload), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
    }
    return new Response(JSON.stringify({ detail: `Unhandled ${init?.method ?? "GET"} ${key}` }), {
      status: 404,
      headers: { "Content-Type": "application/json" },
    });
  });
}

describe("Soco Metal Dashboard & API Client", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders all mockup widgets and enforces role visibility", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "/api/dashboard/overview": SAMPLE_OVERVIEW,
        "/api/containers": SAMPLE_CONTAINERS,
        "/api/alerts": SAMPLE_ALERTS,
      }),
    );

    const { rerender } = render(
      <DashboardPage
        isAdmin={false}
        canExport={true}
        refreshToken={0}
        onNavigate={vi.fn()}
        onOpenAdd={vi.fn()}
        onOpenExport={vi.fn()}
        onInspect={vi.fn()}
        onOverviewLoaded={vi.fn()}
      />,
    );

    await waitFor(() => expect(screen.getByText("Total Containers")).toBeInTheDocument());
    expect(screen.getAllByText("58").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Matadi Port Status")).toBeInTheDocument();
    expect(screen.getByText("Container Status Overview")).toBeInTheDocument();
    expect(screen.getByText("Upcoming Arrivals (Next 10 Days)")).toBeInTheDocument();
    expect(screen.getByText("Recent Alerts")).toBeInTheDocument();
    expect(screen.getByText("Quick Actions")).toBeInTheDocument();
    // Finance can Export Report, cannot Add Container
    expect(screen.getByText("Export Report")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /add container/i })).not.toBeInTheDocument();

    // Viewer sees neither Export Report nor Add Container
    rerender(
      <DashboardPage
        isAdmin={false}
        canExport={false}
        refreshToken={1}
        onNavigate={vi.fn()}
        onOpenAdd={vi.fn()}
        onOpenExport={vi.fn()}
        onInspect={vi.fn()}
        onOverviewLoaded={vi.fn()}
      />,
    );
    await waitFor(() => expect(screen.queryByText("Export Report")).not.toBeInTheDocument());
  });

  it("allows Admin to approve a flagged item in ReviewQueuePage", async () => {
    const fetchMock = mockFetch({
      "/api/review-queue/7/approve": { ...SAMPLE_REVIEW_ITEM, status: "approved" },
      "/api/review-queue": [SAMPLE_REVIEW_ITEM],
    });
    vi.stubGlobal("fetch", fetchMock);
    const onChanged = vi.fn();

    render(<ReviewQueuePage isAdmin={true} onChanged={onChanged} />);

    await waitFor(() => expect(screen.getByText("CMAU9876543")).toBeInTheDocument());
    expect(screen.getByText("low_confidence")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /approve & apply/i }));

    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  });

  it("attaches bearer token, handles 204, and parses FastAPI detail errors", async () => {
    setStoredToken("jwt-abc");
    const ok204 = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(null, { status: 204 }),
    );
    vi.stubGlobal("fetch", ok204);

    const result = await apiRequest<void>("/api/containers/1", { method: "DELETE" });
    expect(result).toBeUndefined();
    const sentHeaders = ok204.mock.calls[0]?.[1]?.headers as Headers;
    expect(sentHeaders.get("Authorization")).toBe("Bearer jwt-abc");

    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(JSON.stringify({ detail: "Duplicate container" }), {
            status: 409,
            headers: { "Content-Type": "application/json" },
          }),
      ),
    );
    await expect(apiRequest("/api/containers", { method: "POST" })).rejects.toThrow(ApiError);
    await expect(apiRequest("/api/containers", { method: "POST" })).rejects.toThrow(
      "Duplicate container",
    );
  });
});
