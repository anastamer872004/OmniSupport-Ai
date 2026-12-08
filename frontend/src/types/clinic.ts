/** TypeScript DTOs for the 12-page Clinic Manager Admin Dashboard. */

export type UserRole = "owner" | "admin" | "doctor" | "receptionist" | "viewer";
export type AppointmentStatus = "pending" | "confirmed" | "completed" | "cancelled" | "no_show";
export type CustomerLifecycleStatus = "lead" | "prospect" | "patient" | "vip" | "inactive";
export type FollowUpStatus = "scheduled" | "sent" | "completed" | "failed" | "cancelled";
export type FollowUpType =
  | "appointment_reminder"
  | "lead_followup"
  | "post_visit_feedback"
  | "review_request";

export interface UserDTO {
  id: string;
  tenant_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  tenant_slug: string;
  user: UserDTO;
}

export interface AuditLogDTO {
  id: string;
  actor_email: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface BusinessProfileDTO {
  id: string;
  tenant_id: string;
  business_type: string;
  display_name: string;
  tagline: string | null;
  phone: string | null;
  email: string | null;
  address: string | null;
  timezone: string;
  currency: string;
  google_review_url: string | null;
  working_hours_json: Record<string, { open: string; close: string; enabled: boolean }>;
  booking_rules_json: Record<string, unknown>;
  ai_config_json: Record<string, unknown>;
  notification_settings_json: Record<string, unknown>;
}

export interface ToolMetadataDTO {
  name: string;
  category: string;
  description: string;
}

export interface AgentConfigResponse {
  ai_config: {
    agent_name?: string;
    personality?: string;
    system_instructions?: string;
    supported_languages?: string[];
    business_context?: string;
    enabled_tools?: string[];
    escalation_confidence_threshold?: number;
    auto_escalate_clinical?: boolean;
    llm_model_preference?: string;
  };
  available_tools: ToolMetadataDTO[];
}

export interface ServiceDTO {
  id: string;
  code: string;
  name: string;
  name_ar: string | null;
  category: string;
  description: string;
  duration_minutes: number;
  price_egp: number;
  currency: string;
  is_active: boolean;
}

export interface StaffAvailabilityDTO {
  id: string;
  staff_id: string;
  day_of_week: number;
  start_time: string;
  end_time: string;
  slot_duration_minutes: number;
  is_active: boolean;
}

export interface StaffDTO {
  id: string;
  code: string;
  name: string;
  name_ar: string | null;
  role_title: string;
  specialty: string;
  phone: string | null;
  email: string | null;
  bio: string | null;
  is_active: boolean;
  availability: StaffAvailabilityDTO[];
}

export interface AvailableSlotDTO {
  staff_id: string;
  staff_name: string;
  service_id: string;
  service_name: string;
  start_time_utc: string;
  end_time_utc: string;
  local_date: string;
  local_start_time: string;
  local_end_time: string;
  timezone: string;
}

export interface AppointmentDTO {
  id: string;
  booking_code: string;
  customer_id: string;
  customer_name: string;
  customer_phone: string | null;
  staff_id: string;
  staff_name: string;
  service_id: string;
  service_name: string;
  duration_minutes: number;
  start_time: string;
  end_time: string;
  status: AppointmentStatus;
  price_egp: number;
  source_channel: string;
  notes: string | null;
  cancellation_reason: string | null;
  reschedule_reason: string | null;
  reminder_sent: boolean;
  feedback_requested: boolean;
  created_at: string;
}

export interface CustomerNoteDTO {
  id: string;
  customer_id: string;
  author_name: string;
  category: string;
  content: string;
  created_at: string;
}

export interface FollowUpDTO {
  id: string;
  customer_id: string;
  customer_name: string;
  appointment_id: string | null;
  followup_type: FollowUpType;
  channel: string;
  status: FollowUpStatus;
  scheduled_at: string;
  completed_at: string | null;
  message_content: string;
  attempts: number;
  last_error: string | null;
  created_at: string;
}

export interface ReviewDTO {
  id: string;
  customer_id: string;
  customer_name: string;
  appointment_id: string | null;
  rating: number;
  comment: string | null;
  google_review_sent: boolean;
  staff_notified: boolean;
  created_at: string;
}

export interface CustomerSummaryDTO {
  id: string;
  channel: string;
  external_user_id: string;
  display_name: string | null;
  phone: string | null;
  email: string | null;
  preferred_dialect: string;
  lifecycle_status: CustomerLifecycleStatus;
  opt_out_followups: boolean;
  preferences_json: Record<string, unknown>;
  last_contacted_at: string | null;
  created_at: string;
  appointment_count: number;
}

export interface CustomerDetailDTO extends CustomerSummaryDTO {
  appointments: AppointmentDTO[];
  conversations: Array<{
    id: string;
    channel: string;
    status: string;
    detected_dialect: string;
    last_intent: string | null;
    created_at: string;
  }>;
  notes: CustomerNoteDTO[];
  followups: FollowUpDTO[];
  reviews: ReviewDTO[];
}

export interface NotificationDTO {
  id: string;
  category: string;
  title: string;
  message: string;
  severity: "info" | "warning" | "critical";
  is_read: boolean;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface WorkflowExecutionDTO {
  id: string;
  workflow_id: string;
  workflow_name: string;
  status: "running" | "success" | "failed";
  trigger_source: string;
  duration_ms: number;
  error_message: string | null;
  payload_json: Record<string, unknown>;
  started_at: string;
  finished_at: string | null;
}

export interface WorkflowRegistryDTO {
  id: string;
  workflow_key: string;
  name: string;
  category: string;
  description: string;
  n8n_workflow_id: string | null;
  webhook_path: string | null;
  json_filename: string | null;
  is_active: boolean;
  config_json: Record<string, unknown>;
  n8n_editor_url: string;
  total_executions: number;
  failed_executions: number;
  last_execution: WorkflowExecutionDTO | null;
}

export interface IntegrationConfigDTO {
  id: string;
  provider: string;
  display_name: string;
  category: string;
  is_enabled: boolean;
  status: string;
  config_json: Record<string, unknown>;
}

export interface ClinicAnalyticsDTO {
  tenant_slug: string;
  total_customers: number;
  total_appointments: number;
  today_appointments: number;
  pending_appointments: number;
  confirmed_appointments: number;
  completed_appointments: number;
  cancelled_appointments: number;
  total_conversations: number;
  ai_resolution_rate: number;
  human_escalation_rate: number;
  lead_conversion_rate: number;
  total_revenue_egp: number;
  avg_rating: number;
  total_reviews: number;
  open_escalations: number;
  scheduled_followups: number;
  failed_followups: number;
  avg_latency_ms: number;
  total_tokens: number;
  total_cost_usd: number;
  channel_breakdown: Record<string, number>;
  dialect_breakdown: Record<string, number>;
  intent_breakdown: Record<string, number>;
  daily_series: Array<{ date: string; conversations: number; appointments: number; revenue_egp: number }>;
  popular_services: Array<{ service_name: string; bookings: number; revenue_egp: number }>;
  conversion_funnel: Array<{ stage: string; count: number }>;
}
