/** Strict TypeScript contracts mirroring OmniSupport AI FastAPI v1 schemas. */

export type ChannelType = "web_chat" | "whatsapp" | "messenger" | "telegram" | "api";
export type RetrievalMode =
  | "dense_only"
  | "lexical_only"
  | "hybrid_rrf"
  | "hybrid_rrf_rerank";

export interface StageTiming {
  stage: string;
  latency_ms: number;
}

export interface ToolCallRecord {
  tool_name: string;
  arguments: Record<string, unknown>;
  success: boolean;
  output: Record<string, unknown>;
  latency_ms: number;
}

export interface CitationDTO {
  chunk_id: string;
  document_slug: string;
  document_title: string;
  category: string;
  snippet: string;
  dense_score: number;
  lexical_score: number;
  rrf_score: number;
  rerank_score: number;
}

export interface AITraceDTO {
  id: string | null;
  provider: string;
  model: string;
  dialect: "ar-EG" | "ar-MSA" | "en";
  intent: string;
  urgency: string;
  confidence: number;
  guardrail_flagged: boolean;
  escalated: boolean;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_usd: number;
  total_latency_ms: number;
  rewritten_query: string | null;
  stage_timings: StageTiming[];
  tool_calls: ToolCallRecord[];
  citations: CitationDTO[];
  created_at: string | null;
}

export interface MessageDTO {
  id: string;
  conversation_id: string;
  role: "customer" | "assistant" | "human_agent" | "system";
  channel: ChannelType;
  external_message_id: string | null;
  content: string;
  created_at: string;
}

export interface ChatTurnResponse {
  conversation_id: string;
  conversation_status: "open" | "escalated" | "resolved";
  duplicate: boolean;
  inbound_message: MessageDTO;
  reply_message: MessageDTO;
  trace: AITraceDTO | null;
  escalation_id: string | null;
}

export interface WebhookProcessResponse {
  channel: ChannelType;
  processed_count: number;
  ignored_events: number;
  turns: ChatTurnResponse[];
  deliveries: Array<{
    channel: ChannelType;
    recipient_id: string;
    delivered: boolean;
    simulated: boolean;
    detail: string;
  }>;
}

export interface KnowledgeDocumentDTO {
  id: string;
  slug: string;
  title: string;
  category: string;
  language: string;
  source_name: string;
  is_active: boolean;
  updated_at: string;
}

export interface KnowledgeSearchHitDTO {
  chunk_id: string;
  document_id: string;
  document_slug: string;
  document_title: string;
  category: string;
  snippet: string;
  dense_score: number;
  lexical_score: number;
  rrf_score: number;
  rerank_score: number;
}

export interface KnowledgeSearchResponse {
  query: string;
  mode: RetrievalMode;
  total_hits: number;
  hits: KnowledgeSearchHitDTO[];
}

export interface ChannelInfoDTO {
  channel: ChannelType;
  webhook_path: string;
  live_outbound_enabled: boolean;
  signature_enforced: boolean;
  missing_config: string[];
  mode: string;
}

export interface EscalationDTO {
  id: string;
  conversation_id: string;
  reason: string;
  confidence_score: number;
  summary: string;
  status: "pending" | "in_progress" | "resolved";
  created_at: string;
}

export interface ComponentHealthDTO {
  name: string;
  healthy: boolean;
  detail: string;
}

export interface HealthResponseDTO {
  status: string;
  service: string;
  environment: string;
  components: ComponentHealthDTO[];
}

export interface ConversationSummaryDTO {
  id: string;
  customer_id: string;
  channel: ChannelType;
  status: "open" | "escalated" | "resolved";
  detected_dialect: "ar-EG" | "ar-MSA" | "en";
  last_intent: string | null;
  summary: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetailDTO extends ConversationSummaryDTO {
  messages: MessageDTO[];
  escalations: EscalationDTO[];
  traces: AITraceDTO[];
}

export interface AnalyticsOverviewDTO {
  tenant_slug: string;
  total_conversations: number;
  total_messages: number;
  total_ai_traces: number;
  open_escalations: number;
  escalation_rate: number;
  guardrail_blocks: number;
  avg_latency_ms: number;
  total_tokens: number;
  total_cost_usd: number;
  dialect_breakdown: Record<string, number>;
  intent_breakdown: Record<string, number>;
  channel_breakdown: Record<string, number>;
}
