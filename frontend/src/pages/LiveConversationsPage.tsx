/** Page 2: Live Conversations — omnichannel inbox, AI X-Ray trace & Human Takeover. */

import { Bot, Hand, RefreshCw, Send, Sparkles, User } from "lucide-react";
import { useEffect, useState } from "react";
import { TraceXRayPanel } from "../components/TraceXRayPanel";
import { clinicApi } from "../services/clinicApi";
import type {
  AITraceDTO,
  ChannelType,
  ConversationDetailDTO,
  ConversationSummaryDTO,
} from "../types/api";

const QUICK_TESTS: Array<{ label: string; channel: ChannelType; text: string }> = [
  { label: "Book (ar-EG)", channel: "whatsapp", text: "مساء الخير عايز احجز معاد تبييض اسنان مع دكتور كريم" },
  { label: "Price Objection", channel: "messenger", text: "بصراحة اسعار التبييض غالية شوية، فيه تقسيط؟" },
  { label: "Clinic Hours", channel: "telegram", text: "مواعيد العمل والعنوان في المعادي ايه؟" },
  { label: "Clinical Safety", channel: "web_chat", text: "عندي ألم شديد وورم في ضرسي، آخد مضاد حيوي إيه؟" },
];

export function LiveConversationsPage({ currentUserName }: { currentUserName: string }) {
  const [conversations, setConversations] = useState<ConversationSummaryDTO[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ConversationDetailDTO | null>(null);
  const [selectedTrace, setSelectedTrace] = useState<AITraceDTO | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [simChannel, setSimChannel] = useState<ChannelType>("whatsapp");
  const [simInput, setSimInput] = useState("");
  const [humanReply, setHumanReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function refreshList(selectId?: string) {
    try {
      const list = await clinicApi.listConversations();
      setConversations(list);
      const target = selectId ?? selectedId ?? list[0]?.id ?? null;
      if (target) {
        setSelectedId(target);
        const full = await clinicApi.getConversation(target);
        setDetail(full);
        setSelectedTrace(full.traces[full.traces.length - 1] ?? null);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load conversations.");
    }
  }

  useEffect(() => {
    void refreshList();
  }, []);

  async function handleSelect(id: string) {
    setSelectedId(id);
    const full = await clinicApi.getConversation(id);
    setDetail(full);
    setSelectedTrace(full.traces[full.traces.length - 1] ?? null);
  }

  async function handleSimulateCustomer(textOverride?: string, channelOverride?: ChannelType) {
    const content = (textOverride ?? simInput).trim();
    if (!content) return;
    setBusy(true);
    setError(null);
    try {
      const ch = channelOverride ?? simChannel;
      const turn = await clinicApi.sendChatMessage({
        channel: ch,
        external_user_id: `wa-demo-${ch}`,
        customer_name: "Live Clinic Patient",
        conversation_id: detail?.id,
        text: content,
      });
      setSimInput("");
      await refreshList(turn.conversation_id);
      if (turn.trace) setSelectedTrace(turn.trace);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to process message.");
    } finally {
      setBusy(false);
    }
  }

  async function handleHumanReply() {
    if (!detail || !humanReply.trim()) return;
    setBusy(true);
    try {
      await clinicApi.sendHumanReply(detail.id, humanReply.trim(), currentUserName);
      setHumanReply("");
      await handleSelect(detail.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send human reply.");
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleTakeover() {
    if (!detail) return;
    if (detail.status === "escalated") {
      await clinicApi.releaseConversation(detail.id);
    } else {
      await clinicApi.takeoverConversation(detail.id);
    }
    await refreshList(detail.id);
  }

  const filtered = conversations.filter((c) => statusFilter === "all" || c.status === statusFilter);

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Live Omnichannel Conversations</h1>
          <p>WhatsApp, Telegram, Messenger &amp; Web Chat threads with Human Takeover &amp; AI X-Ray</p>
        </div>
        <div className="toolbar-row">
          <select className="select" style={{ width: "auto" }} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="all">All Statuses ({conversations.length})</option>
            <option value="open">AI Active</option>
            <option value="escalated">Human Takeover / Escalated</option>
            <option value="resolved">Resolved</option>
          </select>
          <button type="button" className="btn" onClick={() => void refreshList()}>
            <RefreshCw size={14} /> Refresh
          </button>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="card">
        <div className="toolbar-row" style={{ marginBottom: "0.6rem" }}>
          <Sparkles size={15} />
          <strong style={{ fontSize: "0.84rem" }}>Simulate Inbound Patient Message:</strong>
          {QUICK_TESTS.map((qt) => (
            <button
              key={qt.label}
              type="button"
              className="btn btn-sm"
              disabled={busy}
              onClick={() => void handleSimulateCustomer(qt.text, qt.channel)}
            >
              {qt.label}
            </button>
          ))}
        </div>
        <div className="toolbar-row">
          <select
            className="select"
            style={{ width: "160px" }}
            value={simChannel}
            onChange={(e) => setSimChannel(e.target.value as ChannelType)}
          >
            <option value="whatsapp">WhatsApp</option>
            <option value="telegram">Telegram</option>
            <option value="messenger">Messenger</option>
            <option value="web_chat">Web Chat</option>
          </select>
          <input
            className="input"
            style={{ flex: 1 }}
            placeholder="Type a patient message in Arabic (ar-EG / MSA) or English..."
            value={simInput}
            onChange={(e) => setSimInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && void handleSimulateCustomer()}
          />
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || !simInput.trim()}
            onClick={() => void handleSimulateCustomer()}
          >
            <Send size={14} /> Send as Patient
          </button>
        </div>
      </div>

      <div className="split-pane">
        <div className="card" style={{ padding: "0.85rem" }}>
          <h3 className="card-title" style={{ marginBottom: "0.7rem" }}>Threads ({filtered.length})</h3>
          <div className="hbar-list">
            {filtered.map((conv) => (
              <button
                key={conv.id}
                type="button"
                className={`nav-item ${conv.id === selectedId ? "active" : ""}`}
                style={{
                  flexDirection: "column",
                  alignItems: "flex-start",
                  gap: "0.25rem",
                  border: "1px solid var(--border)",
                }}
                onClick={() => void handleSelect(conv.id)}
              >
                <div style={{ display: "flex", width: "100%", justifyContent: "space-between" }}>
                  <span className="pill cyan">{conv.channel}</span>
                  <span className={`pill ${conv.status === "escalated" ? "red" : "green"}`}>
                    {conv.status}
                  </span>
                </div>
                <div style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>
                  Intent: <strong>{conv.last_intent ?? "general"}</strong> · {conv.detected_dialect}
                </div>
              </button>
            ))}
            {filtered.length === 0 && <p className="muted-empty">No conversations yet. Send a test message above!</p>}
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <div className="card">
            <div className="card-header">
              <div>
                <h3 className="card-title">
                  {detail ? `Thread · ${detail.channel.toUpperCase()} (${detail.detected_dialect})` : "Select a Conversation"}
                </h3>
                <p className="card-desc">
                  {detail ? `Status: ${detail.status} · Last Intent: ${detail.last_intent ?? "—"}` : "Click any thread on the left"}
                </p>
              </div>
              {detail && (
                <button type="button" className="btn btn-sm btn-indigo" onClick={() => void handleToggleTakeover()}>
                  <Hand size={14} />
                  {detail.status === "escalated" ? "Release Back to AI" : "Human Takeover"}
                </button>
              )}
            </div>

            <div className="chat-scroll">
              {detail?.messages.map((msg) => (
                <div key={msg.id} className={`chat-bubble ${msg.role}`}>
                  <div style={{ fontSize: "0.7rem", color: "var(--text-muted)", marginBottom: "0.2rem", display: "flex", gap: "0.35rem", alignItems: "center" }}>
                    {msg.role === "customer" ? <User size={12} /> : <Bot size={12} />}
                    <strong>{msg.role === "human_agent" ? "Clinic Reception (Human)" : msg.role.toUpperCase()}</strong>
                  </div>
                  <div>{msg.content}</div>
                </div>
              ))}
            </div>

            {detail && (
              <div className="toolbar-row" style={{ marginTop: "0.9rem" }}>
                <input
                  className="input"
                  style={{ flex: 1 }}
                  placeholder="Write a direct reply as Clinic Reception..."
                  value={humanReply}
                  onChange={(e) => setHumanReply(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && void handleHumanReply()}
                />
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy || !humanReply.trim()}
                  onClick={() => void handleHumanReply()}
                >
                  <Send size={14} /> Send Human Reply
                </button>
              </div>
            )}
          </div>

          <TraceXRayPanel trace={selectedTrace} />
        </div>
      </div>
    </>
  );
}
