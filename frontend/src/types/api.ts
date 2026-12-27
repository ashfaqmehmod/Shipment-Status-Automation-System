export type UserRole = "admin" | "finance" | "viewer";

export type ContainerStatus =
  | "Pending"
  | "In Transit"
  | "Approaching Port"
  | "At Port"
  | "Delivered"
  | "Delayed";

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Container {
  id: number;
  container_no: string;
  bl_no: string | null;
  shipping_line: string | null;
  agent_email: string | null;
  agent_id: number | null;
  vessel: string | null;
  origin: string | null;
  eta: string | null;
  status: ContainerStatus;
  days_to_port: number | null;
  last_checked: string | null;
  last_emailed: string | null;
  source_email_id: string | null;
  confidence: string | null;
  locked_by_human: boolean;
  notes: string | null;
  sheet_row_index: number | null;
  created_at: string;
  updated_at: string;
}

export interface ContainerCreatePayload {
  container_no: string;
  bl_no?: string | null;
  shipping_line?: string | null;
  agent_email?: string | null;
  vessel?: string | null;
  origin?: string | null;
  eta?: string | null;
  status?: ContainerStatus;
  locked_by_human?: boolean;
  notes?: string | null;
}

export interface ContainerUpdatePayload {
  bl_no?: string | null;
  shipping_line?: string | null;
  agent_email?: string | null;
  vessel?: string | null;
  origin?: string | null;
  eta?: string | null;
  status?: ContainerStatus;
  locked_by_human?: boolean;
  notes?: string | null;
}

export interface AuditLogEntry {
  id: number;
  entity_type: string;
  entity_id: number;
  container_no: string | null;
  field_name: string;
  old_value: string | null;
  new_value: string | null;
  source_email_id: string | null;
  actor: string;
  created_at: string;
}

export interface ReviewQueueItem {
  id: number;
  container_id: number;
  container_no: string;
  current_status: string;
  current_eta: string | null;
  email_message_id: number | null;
  proposed_status: ContainerStatus | null;
  proposed_eta: string | null;
  proposed_notes: string | null;
  confidence: string | null;
  reason: string;
  status: "pending" | "approved" | "rejected";
  reviewed_by: number | null;
  reviewed_at: string | null;
  resolution_notes: string | null;
  created_at: string;
}

export interface AlertItem {
  id: number;
  container_id: number;
  container_no: string;
  alert_type: "approaching_port" | "arrived_at_port" | "delayed" | "in_transit";
  severity: "info" | "warning" | "critical";
  message: string;
  metadata_json: Record<string, unknown> | null;
  is_read: boolean;
  acknowledged_by: number | null;
  created_at: string;
}

export interface ShippingAgent {
  id: number;
  name: string;
  email: string;
  company: string | null;
  shipping_line: string | null;
  last_emailed_at: string | null;
  is_active: boolean;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface StatusBreakdownItem {
  status: ContainerStatus;
  count: number;
  percentage: number;
}

export interface PortStatusSummary {
  port_name: string;
  containers_at_port: number;
  expected_next_7_days: number;
  agent_paused: boolean;
  worker_last_heartbeat: string | null;
}

export interface DashboardOverview {
  total_containers: number;
  created_this_month: number;
  in_transit: number;
  approaching_port: number;
  at_port: number;
  delivered: number;
  delayed: number;
  pending: number;
  pending_or_delayed: number;
  unread_alerts_count: number;
  pending_review_count: number;
  status_breakdown: StatusBreakdownItem[];
  upcoming_arrivals: Container[];
  port_status: PortStatusSummary;
}

export interface SystemStatus {
  agent_paused: boolean;
  dry_run: boolean;
  dry_run_recipient: string;
  sheet_provider: string;
  email_provider: string;
  llm_provider: string;
  port_name: string;
  worker_last_heartbeat: string | null;
}

export interface SyncSummary {
  created_in_db: number;
  pulled_from_sheet: number;
  pushed_to_sheet: number;
  appended_to_sheet: number;
  conflicts_resolved_by_sheet: number;
  unchanged: number;
}

export type NavSection =
  | "dashboard"
  | "containers"
  | "review_queue"
  | "alerts"
  | "agents"
  | "reports"
  | "settings";
