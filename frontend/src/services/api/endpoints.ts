import { apiRequest } from "./client";
import type {
  AlertItem,
  AuditLogEntry,
  Container,
  ContainerCreatePayload,
  ContainerUpdatePayload,
  DashboardOverview,
  ReviewQueueItem,
  ShippingAgent,
  SyncSummary,
  SystemStatus,
  TokenResponse,
  User,
} from "../../types/api";

export const loginApi = (email: string, password: string): Promise<TokenResponse> =>
  apiRequest<TokenResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });

export const fetchCurrentUser = (): Promise<User> => apiRequest<User>("/api/auth/me");

export const fetchDashboardOverview = (): Promise<DashboardOverview> =>
  apiRequest<DashboardOverview>("/api/dashboard/overview");

export const fetchContainers = (params?: {
  search?: string;
  status?: string;
  locked_only?: boolean;
}): Promise<Container[]> => {
  const query = new URLSearchParams();
  if (params?.search?.trim()) query.set("search", params.search.trim());
  if (params?.status && params.status !== "all") query.set("status", params.status);
  if (params?.locked_only) query.set("locked_only", "true");
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiRequest<Container[]>(`/api/containers${suffix}`);
};

export const createContainer = (payload: ContainerCreatePayload): Promise<Container> =>
  apiRequest<Container>("/api/containers", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const updateContainer = (
  id: number,
  payload: ContainerUpdatePayload,
): Promise<Container> =>
  apiRequest<Container>(`/api/containers/${id}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });

export const deleteContainer = (id: number): Promise<void> =>
  apiRequest<void>(`/api/containers/${id}`, { method: "DELETE" });

export const fetchContainerAudit = (id: number): Promise<AuditLogEntry[]> =>
  apiRequest<AuditLogEntry[]>(`/api/containers/${id}/audit`);

export const triggerSheetSync = (): Promise<SyncSummary> =>
  apiRequest<SyncSummary>("/api/containers/sync", { method: "POST" });

export const triggerOutboundRun = (): Promise<{ emails_sent: number; containers_emailed: number }> =>
  apiRequest("/api/outbound/run", { method: "POST" });

export const triggerInboundPoll = (): Promise<{
  messages_processed: number;
  updates_extracted: number;
}> => apiRequest("/api/inbound/poll", { method: "POST" });

export const fetchAlerts = (unreadOnly = false, limit = 50): Promise<AlertItem[]> =>
  apiRequest<AlertItem[]>(`/api/alerts?unread_only=${unreadOnly}&limit=${limit}`);

export const markAlertRead = (id: number): Promise<AlertItem> =>
  apiRequest<AlertItem>(`/api/alerts/${id}/read`, { method: "PATCH" });

export const fetchReviewQueue = (statusFilter?: string): Promise<ReviewQueueItem[]> => {
  const suffix = statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : "";
  return apiRequest<ReviewQueueItem[]>(`/api/review-queue${suffix}`);
};

export const approveReviewItem = (
  id: number,
  payload: { status?: string; eta?: string | null; notes?: string | null; resolution_notes?: string },
): Promise<ReviewQueueItem> =>
  apiRequest<ReviewQueueItem>(`/api/review-queue/${id}/approve`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const rejectReviewItem = (
  id: number,
  resolutionNotes?: string,
): Promise<ReviewQueueItem> =>
  apiRequest<ReviewQueueItem>(`/api/review-queue/${id}/reject`, {
    method: "POST",
    body: JSON.stringify({ resolution_notes: resolutionNotes ?? null }),
  });

export const fetchAgents = (): Promise<ShippingAgent[]> =>
  apiRequest<ShippingAgent[]>("/api/agents");

export const createAgent = (payload: {
  name: string;
  email: string;
  company?: string;
  shipping_line?: string;
  notes?: string;
}): Promise<ShippingAgent> =>
  apiRequest<ShippingAgent>("/api/agents", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const updateAgent = (
  id: number,
  payload: { name?: string; company?: string; shipping_line?: string; is_active?: boolean; notes?: string },
): Promise<ShippingAgent> =>
  apiRequest<ShippingAgent>(`/api/agents/${id}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });

export const deleteAgent = (id: number): Promise<void> =>
  apiRequest<void>(`/api/agents/${id}`, { method: "DELETE" });

export const fetchSystemStatus = (): Promise<SystemStatus> =>
  apiRequest<SystemStatus>("/api/system/status");

export const pauseSystem = (reason?: string): Promise<SystemStatus> =>
  apiRequest<SystemStatus>("/api/system/pause", {
    method: "POST",
    body: JSON.stringify({ reason: reason ?? null }),
  });

export const resumeSystem = (): Promise<SystemStatus> =>
  apiRequest<SystemStatus>("/api/system/resume", { method: "POST" });
