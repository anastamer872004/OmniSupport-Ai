/** Human-readable display labels explaining AI internals in plain language. */

import type { ChannelType, RetrievalMode } from "../types/api";

export const DIALECT_LABELS: Record<string, string> = {
  "ar-EG": "Egyptian Arabic (ar-EG)",
  "ar-MSA": "Modern Standard Arabic (ar-MSA)",
  en: "English (en)",
};

export const INTENT_LABELS: Record<string, string> = {
  order_status: "Order Tracking",
  return_refund: "Return & Refund",
  shipping_inquiry: "Shipping & Delivery",
  payment_issue: "Payments & Installments",
  human_escalation: "Human Agent Request",
  complaint: "Customer Complaint",
  greeting: "Greeting",
  general_faq: "Store Policy / FAQ",
  out_of_scope: "Out of Scope",
};

export const CHANNEL_LABELS: Record<ChannelType, string> = {
  web_chat: "Website Live Chat",
  whatsapp: "WhatsApp (Evolution API)",
  messenger: "Facebook Messenger (Meta)",
  telegram: "Telegram Bot",
  api: "Generic REST Webhook",
};

export const STAGE_LABELS: Record<string, { title: string; hint: string }> = {
  guardrail: {
    title: "1. Safety Guardrail",
    hint: "Prompt-injection check & PII masking",
  },
  classification: {
    title: "2. Dialect & Intent Router",
    hint: "Detects ar-EG / ar-MSA / EN & order IDs",
  },
  memory_and_rewrite: {
    title: "3. Memory & Query Rewrite",
    hint: "Resolves follow-up pronouns from history",
  },
  tool_execution: {
    title: "4. Live Database Tools",
    hint: "Queries PostgreSQL orders & 14-day return rules",
  },
  hybrid_rag: {
    title: "5. Hybrid RAG Retrieval",
    hint: "pgvector HNSW + Arabic BM25 RRF + Reranker",
  },
  llm_generation: {
    title: "6. AI Reply Generation",
    hint: "Grounded answer with inline [source] citations",
  },
};

export const TOOL_LABELS: Record<string, string> = {
  lookup_order_status: "Order Status Lookup (PostgreSQL)",
  check_return_eligibility: "14-Day Return Eligibility Check",
};

export const RETRIEVAL_MODE_INFO: Record<
  RetrievalMode,
  { label: string; description: string }
> = {
  hybrid_rrf_rerank: {
    label: "Hybrid RRF + Rerank (Recommended)",
    description:
      "Fuses vector similarity + Arabic BM25 via RRF (k=60), then filters weak matches so off-topic queries return 0 false citations.",
  },
  hybrid_rrf: {
    label: "Hybrid RRF Only (No Reranker)",
    description:
      "Combines pgvector cosine and Arabic BM25 rankings without the final confidence gate.",
  },
  dense_only: {
    label: "Vector Search Only (pgvector)",
    description:
      "Pure semantic embeddings. Notice how off-topic queries still return top-K weak chunks without rerank gating.",
  },
  lexical_only: {
    label: "Arabic Keyword Search (BM25)",
    description:
      "Exact and light-stemmed Arabic/English lexical matching (strips ال / وال / بال / لل prefixes).",
  },
};

export function formatLabel(map: Record<string, string>, key: string): string {
  return map[key] ?? key.replace(/_/g, " ");
}
