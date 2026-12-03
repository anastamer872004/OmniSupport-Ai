/** Strongly typed HTTP client for OmniSupport AI FastAPI v1 endpoints. */

import type {
  AnalyticsOverviewDTO,
  ChannelInfoDTO,
  ChannelType,
  ChatTurnResponse,
  EscalationDTO,
  HealthResponseDTO,
  KnowledgeDocumentDTO,
  KnowledgeSearchResponse,
  RetrievalMode,
  WebhookProcessResponse,
} from "../types/api";

const DEFAULT_TENANT_SLUG = "nile-mart";

export class OmniSupportApiClient {
  private readonly baseUrl: string;
  private readonly tenantSlug: string;

  constructor(baseUrl = "/api/v1", tenantSlug = DEFAULT_TENANT_SLUG) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.tenantSlug = tenantSlug;
  }

  /** Send a message via Web Chat or simulate an authentic channel webhook payload. */
  async sendChannelMessage(params: {
    channel: ChannelType;
    externalUserId: string;
    text: string;
    conversationId?: string | null;
  }): Promise<ChatTurnResponse> {
    if (params.channel === "web_chat") {
      return this.request<ChatTurnResponse>("/chat/messages", {
        method: "POST",
        body: JSON.stringify({
          tenant_slug: this.tenantSlug,
          channel: "web_chat",
          external_user_id: params.externalUserId,
          conversation_id: params.conversationId ?? null,
          customer_name: "Demo Visitor",
          text: params.text,
        }),
      });
    }

    const webhookBody = this.buildChannelPayload(params.channel, params.externalUserId, params.text);
    const resp = await this.request<WebhookProcessResponse>(
      `/webhooks/${params.channel}?tenant_slug=${encodeURIComponent(this.tenantSlug)}`,
      { method: "POST", body: JSON.stringify(webhookBody) }
    );
    if (!resp.turns.length) {
      throw new Error(`Channel '${params.channel}' ignored the simulated payload.`);
    }
    return resp.turns[0];
  }

  async listKnowledgeDocuments(): Promise<KnowledgeDocumentDTO[]> {
    return this.request<KnowledgeDocumentDTO[]>(
      `/knowledge/documents?tenant_slug=${encodeURIComponent(this.tenantSlug)}`
    );
  }

  async upsertKnowledgeDocument(payload: {
    slug: string;
    title: string;
    category: string;
    content: string;
  }): Promise<void> {
    await this.request("/knowledge/documents", {
      method: "POST",
      body: JSON.stringify({ tenant_slug: this.tenantSlug, ...payload }),
    });
  }

  async deleteKnowledgeDocument(documentId: string): Promise<void> {
    await this.request(
      `/knowledge/documents/${documentId}?tenant_slug=${encodeURIComponent(this.tenantSlug)}`,
      { method: "DELETE" }
    );
  }

  async searchKnowledge(
    query: string,
    mode: RetrievalMode,
    topK = 4
  ): Promise<KnowledgeSearchResponse> {
    return this.request<KnowledgeSearchResponse>("/knowledge/search", {
      method: "POST",
      body: JSON.stringify({
        tenant_slug: this.tenantSlug,
        query,
        mode,
        top_k: topK,
      }),
    });
  }

  async getReadiness(): Promise<HealthResponseDTO> {
    return this.request<HealthResponseDTO>("/ready");
  }

  async getAnalyticsOverview(): Promise<AnalyticsOverviewDTO> {
    return this.request<AnalyticsOverviewDTO>(
      `/analytics/overview?tenant_slug=${encodeURIComponent(this.tenantSlug)}`
    );
  }

  async listChannels(): Promise<ChannelInfoDTO[]> {
    return this.request<ChannelInfoDTO[]>("/channels");
  }

  async listEscalations(): Promise<EscalationDTO[]> {
    return this.request<EscalationDTO[]>(
      `/escalations?tenant_slug=${encodeURIComponent(this.tenantSlug)}`
    );
  }

  async resolveEscalation(escalationId: string): Promise<EscalationDTO> {
    return this.request<EscalationDTO>(
      `/escalations/${escalationId}?tenant_slug=${encodeURIComponent(this.tenantSlug)}`,
      { method: "PATCH", body: JSON.stringify({ status: "resolved" }) }
    );
  }

  private buildChannelPayload(
    channel: ChannelType,
    externalUserId: string,
    text: string
  ): Record<string, unknown> {
    const uniqueId = `sim-${Date.now()}-${Math.floor(Math.random() * 10000)}`;
    if (channel === "whatsapp") {
      return {
        event: "messages.upsert",
        instance: "nilemart-simulator",
        data: {
          key: { remoteJid: `${externalUserId}@s.whatsapp.net`, fromMe: false, id: uniqueId },
          pushName: "WhatsApp Customer",
          message: { conversation: text },
        },
      };
    }
    if (channel === "messenger") {
      return {
        object: "page",
        entry: [
          {
            messaging: [
              { sender: { id: externalUserId }, message: { mid: uniqueId, text } },
            ],
          },
        ],
      };
    }
    return {
      update_id: Date.now(),
      message: {
        message_id: Math.floor(Math.random() * 999999),
        from: { id: Number(externalUserId.replace(/\D/g, "")) || 42, is_bot: false, first_name: "Telegram User" },
        chat: { id: externalUserId },
        text,
      },
    };
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(`${this.baseUrl}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
    });
    if (!response.ok) {
      const detail = await response.text();
      throw new Error(`API ${response.status}: ${detail}`);
    }
    if (response.status === 204) {
      return undefined as T;
    }
    return (await response.json()) as T;
  }
}

export const apiClient = new OmniSupportApiClient();
