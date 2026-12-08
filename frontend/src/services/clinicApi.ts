/** Typed REST client for all Clinic Manager, CRM, Booking, Auth, and Workflow endpoints. */

import type {
  AgentConfigResponse,
  AppointmentDTO,
  AppointmentStatus,
  AuditLogDTO,
  AuthTokenResponse,
  AvailableSlotDTO,
  BusinessProfileDTO,
  ClinicAnalyticsDTO,
  CustomerDetailDTO,
  CustomerLifecycleStatus,
  CustomerNoteDTO,
  CustomerSummaryDTO,
  FollowUpDTO,
  FollowUpType,
  IntegrationConfigDTO,
  NotificationDTO,
  ReviewDTO,
  ServiceDTO,
  StaffDTO,
  UserDTO,
  UserRole,
  WorkflowExecutionDTO,
  WorkflowRegistryDTO,
} from "../types/clinic";
import type {
  ChannelType,
  ChatTurnResponse,
  ConversationDetailDTO,
  ConversationSummaryDTO,
  HealthResponseDTO,
  KnowledgeDocumentDTO,
  KnowledgeSearchResponse,
  MessageDTO,
  RetrievalMode,
} from "../types/api";

export const DEFAULT_CLINIC_TENANT = "nile-dental";
const TOKEN_KEY = "omniclinic_jwt_token";

class ClinicApiClient {
  private readonly baseUrl: string;

  constructor(baseUrl = import.meta.env.VITE_API_BASE_URL || "/api/v1") {
    this.baseUrl = baseUrl.replace(/\/$/, "");
  }

  getToken(): string | null {
    return window.localStorage.getItem(TOKEN_KEY);
  }

  setToken(token: string | null): void {
    if (token) {
      window.localStorage.setItem(TOKEN_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_KEY);
    }
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const token = this.getToken();
    const headers: Record<string, string> = {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    };
    const response = await fetch(`${this.baseUrl}${path}`, {
      ...init,
      headers: { ...headers, ...(init?.headers as Record<string, string> | undefined) },
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      const msg =
        (payload as { detail?: string; error?: string }).detail ??
        `Request failed (${response.status})`;
      throw new Error(msg);
    }
    if (response.status === 204) {
      return undefined as T;
    }
    return (await response.json()) as T;
  }

  // Health & Auth
  getReadiness(): Promise<HealthResponseDTO> {
    return this.request<HealthResponseDTO>("/ready");
  }

  login(email: string, password: string, tenantSlug = DEFAULT_CLINIC_TENANT): Promise<AuthTokenResponse> {
    return this.request<AuthTokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ tenant_slug: tenantSlug, email, password }),
    });
  }

  getMe(): Promise<UserDTO> {
    return this.request<UserDTO>("/auth/me");
  }

  listUsers(tenantSlug = DEFAULT_CLINIC_TENANT): Promise<UserDTO[]> {
    return this.request<UserDTO[]>(`/auth/users?tenant_slug=${tenantSlug}`);
  }

  registerUser(payload: {
    email: string;
    full_name: string;
    password: string;
    role: UserRole;
  }): Promise<UserDTO> {
    return this.request<UserDTO>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ tenant_slug: DEFAULT_CLINIC_TENANT, ...payload }),
    });
  }

  updateUser(userId: string, payload: { role?: UserRole; is_active?: boolean }): Promise<UserDTO> {
    return this.request<UserDTO>(`/auth/users/${userId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  listAuditLogs(tenantSlug = DEFAULT_CLINIC_TENANT): Promise<AuditLogDTO[]> {
    return this.request<AuditLogDTO[]>(`/auth/audit-logs?tenant_slug=${tenantSlug}`);
  }

  // Analytics & Notifications
  getClinicAnalytics(tenantSlug = DEFAULT_CLINIC_TENANT): Promise<ClinicAnalyticsDTO> {
    return this.request<ClinicAnalyticsDTO>(`/analytics/clinic-overview?tenant_slug=${tenantSlug}`);
  }

  listNotifications(tenantSlug = DEFAULT_CLINIC_TENANT): Promise<NotificationDTO[]> {
    return this.request<NotificationDTO[]>(`/notifications?tenant_slug=${tenantSlug}`);
  }

  markNotificationRead(id: string): Promise<NotificationDTO> {
    return this.request<NotificationDTO>(
      `/notifications/${id}/read?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "PATCH" }
    );
  }

  // Conversations & Chat
  listConversations(tenantSlug = DEFAULT_CLINIC_TENANT): Promise<ConversationSummaryDTO[]> {
    return this.request<ConversationSummaryDTO[]>(`/conversations?tenant_slug=${tenantSlug}`);
  }

  getConversation(id: string, tenantSlug = DEFAULT_CLINIC_TENANT): Promise<ConversationDetailDTO> {
    return this.request<ConversationDetailDTO>(`/conversations/${id}?tenant_slug=${tenantSlug}`);
  }

  sendChatMessage(payload: {
    channel: ChannelType;
    external_user_id: string;
    customer_name?: string;
    conversation_id?: string;
    text: string;
  }): Promise<ChatTurnResponse> {
    return this.request<ChatTurnResponse>("/chat/messages", {
      method: "POST",
      body: JSON.stringify({ tenant_slug: DEFAULT_CLINIC_TENANT, ...payload }),
    });
  }

  sendHumanReply(conversationId: string, content: string, agentName: string): Promise<MessageDTO> {
    return this.request<MessageDTO>(
      `/conversations/${conversationId}/reply?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "POST", body: JSON.stringify({ content, agent_name: agentName }) }
    );
  }

  takeoverConversation(conversationId: string): Promise<ConversationSummaryDTO> {
    return this.request<ConversationSummaryDTO>(
      `/conversations/${conversationId}/takeover?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "POST" }
    );
  }

  releaseConversation(conversationId: string): Promise<ConversationSummaryDTO> {
    return this.request<ConversationSummaryDTO>(
      `/conversations/${conversationId}/release?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "POST" }
    );
  }

  // Clinic Profile, AI Config, Services & Staff
  getClinicProfile(): Promise<BusinessProfileDTO> {
    return this.request<BusinessProfileDTO>(`/clinic/profile?tenant_slug=${DEFAULT_CLINIC_TENANT}`);
  }

  updateClinicProfile(payload: Partial<BusinessProfileDTO>): Promise<BusinessProfileDTO> {
    return this.request<BusinessProfileDTO>(`/clinic/profile?tenant_slug=${DEFAULT_CLINIC_TENANT}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  }

  getAgentConfig(): Promise<AgentConfigResponse> {
    return this.request<AgentConfigResponse>(
      `/clinic/agent-config?tenant_slug=${DEFAULT_CLINIC_TENANT}`
    );
  }

  updateAgentConfig(payload: Record<string, unknown>): Promise<AgentConfigResponse> {
    return this.request<AgentConfigResponse>(
      `/clinic/agent-config?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "PUT", body: JSON.stringify(payload) }
    );
  }

  executeTool(toolName: string, args: Record<string, unknown>): Promise<Record<string, unknown>> {
    return this.request<Record<string, unknown>>(
      `/clinic/tools/${toolName}/execute?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "POST", body: JSON.stringify(args) }
    );
  }

  listServices(): Promise<ServiceDTO[]> {
    return this.request<ServiceDTO[]>(`/clinic/services?tenant_slug=${DEFAULT_CLINIC_TENANT}`);
  }

  createService(payload: {
    code: string;
    name: string;
    name_ar?: string;
    category: string;
    description: string;
    duration_minutes: number;
    price_egp: number;
  }): Promise<ServiceDTO> {
    return this.request<ServiceDTO>(`/clinic/services?tenant_slug=${DEFAULT_CLINIC_TENANT}`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  updateService(serviceId: string, payload: Partial<ServiceDTO>): Promise<ServiceDTO> {
    return this.request<ServiceDTO>(
      `/clinic/services/${serviceId}?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "PATCH", body: JSON.stringify(payload) }
    );
  }

  listStaff(): Promise<StaffDTO[]> {
    return this.request<StaffDTO[]>(`/clinic/staff?tenant_slug=${DEFAULT_CLINIC_TENANT}`);
  }

  createStaff(payload: {
    code: string;
    name: string;
    name_ar?: string;
    role_title: string;
    specialty: string;
    phone?: string;
    email?: string;
    bio?: string;
  }): Promise<StaffDTO> {
    return this.request<StaffDTO>(`/clinic/staff?tenant_slug=${DEFAULT_CLINIC_TENANT}`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  updateStaff(staffId: string, payload: Partial<StaffDTO>): Promise<StaffDTO> {
    return this.request<StaffDTO>(`/clinic/staff/${staffId}?tenant_slug=${DEFAULT_CLINIC_TENANT}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  // Appointments
  listAppointments(params?: {
    staff_id?: string;
    service_id?: string;
    status?: string;
  }): Promise<AppointmentDTO[]> {
    const qs = new URLSearchParams({ tenant_slug: DEFAULT_CLINIC_TENANT });
    if (params?.staff_id) qs.set("staff_id", params.staff_id);
    if (params?.service_id) qs.set("service_id", params.service_id);
    if (params?.status) qs.set("status", params.status);
    return this.request<AppointmentDTO[]>(`/appointments?${qs.toString()}`);
  }

  checkAvailability(date: string, serviceId?: string, staffId?: string): Promise<AvailableSlotDTO[]> {
    const qs = new URLSearchParams({ tenant_slug: DEFAULT_CLINIC_TENANT, date });
    if (serviceId) qs.set("service_id", serviceId);
    if (staffId) qs.set("staff_id", staffId);
    return this.request<AvailableSlotDTO[]>(`/appointments/availability?${qs.toString()}`);
  }

  createAppointment(payload: {
    customer_id: string;
    staff_id: string;
    service_id: string;
    start_time: string;
    source_channel?: ChannelType;
    notes?: string;
  }): Promise<AppointmentDTO> {
    return this.request<AppointmentDTO>("/appointments", {
      method: "POST",
      body: JSON.stringify({ tenant_slug: DEFAULT_CLINIC_TENANT, ...payload }),
    });
  }

  updateAppointmentStatus(id: string, status: AppointmentStatus): Promise<AppointmentDTO> {
    return this.request<AppointmentDTO>(
      `/appointments/${id}/status?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "PATCH", body: JSON.stringify({ status }) }
    );
  }

  rescheduleAppointment(id: string, newStartTime: string, reason: string): Promise<AppointmentDTO> {
    return this.request<AppointmentDTO>(
      `/appointments/${id}/reschedule?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "POST", body: JSON.stringify({ new_start_time: newStartTime, reason }) }
    );
  }

  cancelAppointment(id: string, reason: string): Promise<AppointmentDTO> {
    return this.request<AppointmentDTO>(
      `/appointments/${id}/cancel?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "POST", body: JSON.stringify({ reason }) }
    );
  }

  // Customers CRM, Follow-ups & Reviews
  listCustomers(search?: string, segment?: string): Promise<CustomerSummaryDTO[]> {
    const qs = new URLSearchParams({ tenant_slug: DEFAULT_CLINIC_TENANT });
    if (search) qs.set("search", search);
    if (segment) qs.set("lifecycle_status", segment);
    return this.request<CustomerSummaryDTO[]>(`/customers?${qs.toString()}`);
  }

  createCustomer(payload: {
    display_name: string;
    phone?: string;
    email?: string;
    channel: ChannelType;
    lifecycle_status: CustomerLifecycleStatus;
  }): Promise<CustomerSummaryDTO> {
    return this.request<CustomerSummaryDTO>("/customers", {
      method: "POST",
      body: JSON.stringify({ tenant_slug: DEFAULT_CLINIC_TENANT, ...payload }),
    });
  }

  getCustomerDetail(customerId: string): Promise<CustomerDetailDTO> {
    return this.request<CustomerDetailDTO>(
      `/customers/${customerId}?tenant_slug=${DEFAULT_CLINIC_TENANT}`
    );
  }

  updateCustomer(
    customerId: string,
    payload: { lifecycle_status?: CustomerLifecycleStatus; opt_out_followups?: boolean }
  ): Promise<CustomerSummaryDTO> {
    return this.request<CustomerSummaryDTO>(
      `/customers/${customerId}?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "PATCH", body: JSON.stringify(payload) }
    );
  }

  addCustomerNote(customerId: string, content: string, category = "clinical_pref"): Promise<CustomerNoteDTO> {
    return this.request<CustomerNoteDTO>(
      `/customers/${customerId}/notes?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "POST", body: JSON.stringify({ content, category, author_name: "Clinic Admin" }) }
    );
  }

  listFollowUps(status?: string): Promise<FollowUpDTO[]> {
    const qs = new URLSearchParams({ tenant_slug: DEFAULT_CLINIC_TENANT });
    if (status) qs.set("status", status);
    return this.request<FollowUpDTO[]>(`/followups?${qs.toString()}`);
  }

  createFollowUp(payload: {
    customer_id: string;
    followup_type: FollowUpType;
    channel: ChannelType;
    scheduled_at: string;
    message_content: string;
  }): Promise<FollowUpDTO> {
    return this.request<FollowUpDTO>("/followups", {
      method: "POST",
      body: JSON.stringify({ tenant_slug: DEFAULT_CLINIC_TENANT, ...payload }),
    });
  }

  retryFollowUp(id: string): Promise<FollowUpDTO> {
    return this.request<FollowUpDTO>(`/followups/${id}/retry?tenant_slug=${DEFAULT_CLINIC_TENANT}`, {
      method: "POST",
    });
  }

  runDueFollowUps(): Promise<FollowUpDTO[]> {
    return this.request<FollowUpDTO[]>(`/followups/run-due?tenant_slug=${DEFAULT_CLINIC_TENANT}`, {
      method: "POST",
    });
  }

  listReviews(): Promise<ReviewDTO[]> {
    return this.request<ReviewDTO[]>(`/reviews?tenant_slug=${DEFAULT_CLINIC_TENANT}`);
  }

  submitReview(payload: {
    customer_id: string;
    rating: number;
    comment?: string;
  }): Promise<ReviewDTO> {
    return this.request<ReviewDTO>("/reviews", {
      method: "POST",
      body: JSON.stringify({ tenant_slug: DEFAULT_CLINIC_TENANT, ...payload }),
    });
  }

  // Knowledge Base
  listKnowledgeDocs(): Promise<KnowledgeDocumentDTO[]> {
    return this.request<KnowledgeDocumentDTO[]>(
      `/knowledge/documents?tenant_slug=${DEFAULT_CLINIC_TENANT}`
    );
  }

  upsertKnowledgeDoc(payload: {
    slug: string;
    title: string;
    category: string;
    content: string;
  }): Promise<{ chunks_indexed: number }> {
    return this.request<{ chunks_indexed: number }>("/knowledge/documents", {
      method: "POST",
      body: JSON.stringify({ tenant_slug: DEFAULT_CLINIC_TENANT, ...payload }),
    });
  }

  uploadKnowledgeText(title: string, category: string, content: string): Promise<{ chunks_indexed: number }> {
    const qs = new URLSearchParams({ tenant_slug: DEFAULT_CLINIC_TENANT, title, category });
    return this.request<{ chunks_indexed: number }>(`/knowledge/upload-text?${qs.toString()}`, {
      method: "POST",
      headers: { "Content-Type": "text/plain;charset=utf-8" },
      body: content,
    });
  }

  deleteKnowledgeDoc(docId: string): Promise<void> {
    return this.request<void>(
      `/knowledge/documents/${docId}?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "DELETE" }
    );
  }

  searchKnowledge(query: string, mode: RetrievalMode, topK = 5): Promise<KnowledgeSearchResponse> {
    return this.request<KnowledgeSearchResponse>("/knowledge/search", {
      method: "POST",
      body: JSON.stringify({ tenant_slug: DEFAULT_CLINIC_TENANT, query, mode, top_k: topK }),
    });
  }

  // Workflows & Integrations
  listWorkflows(): Promise<WorkflowRegistryDTO[]> {
    return this.request<WorkflowRegistryDTO[]>(`/workflows?tenant_slug=${DEFAULT_CLINIC_TENANT}`);
  }

  toggleWorkflow(id: string, isActive: boolean): Promise<{ is_active: boolean }> {
    return this.request<{ is_active: boolean }>(
      `/workflows/${id}?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "PATCH", body: JSON.stringify({ is_active: isActive }) }
    );
  }

  listWorkflowExecutions(): Promise<WorkflowExecutionDTO[]> {
    return this.request<WorkflowExecutionDTO[]>(
      `/workflows/executions?tenant_slug=${DEFAULT_CLINIC_TENANT}`
    );
  }

  triggerWorkflowRun(id: string, status: "success" | "failed" = "success"): Promise<WorkflowExecutionDTO> {
    return this.request<WorkflowExecutionDTO>(
      `/workflows/${id}/execute?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      {
        method: "POST",
        body: JSON.stringify({
          status,
          trigger_source: "dashboard_test",
          duration_ms: 112.4,
          error_message: status === "failed" ? "Simulated error test from Clinic Manager" : null,
        }),
      }
    );
  }

  listIntegrations(): Promise<IntegrationConfigDTO[]> {
    return this.request<IntegrationConfigDTO[]>(`/integrations?tenant_slug=${DEFAULT_CLINIC_TENANT}`);
  }

  updateIntegration(provider: string, isEnabled: boolean): Promise<IntegrationConfigDTO> {
    return this.request<IntegrationConfigDTO>(
      `/integrations/${provider}?tenant_slug=${DEFAULT_CLINIC_TENANT}`,
      { method: "PATCH", body: JSON.stringify({ is_enabled: isEnabled }) }
    );
  }
}

export const clinicApi = new ClinicApiClient();
