/** Page 9: Follow-ups & Post-Visit Reviews — reminders, lead chase, retry & Google Reviews. */

import { BellRing, Play, Plus, RotateCcw, Star } from "lucide-react";
import { useEffect, useState } from "react";
import { clinicApi } from "../services/clinicApi";
import type { CustomerSummaryDTO, FollowUpDTO, FollowUpType, ReviewDTO } from "../types/clinic";

export function FollowUpsPage() {
  const [followups, setFollowups] = useState<FollowUpDTO[]>([]);
  const [reviews, setReviews] = useState<ReviewDTO[]>([]);
  const [customers, setCustomers] = useState<CustomerSummaryDTO[]>([]);
  const [filterStatus, setFilterStatus] = useState("");
  const [fCustomerId, setFCustomerId] = useState("");
  const [fType, setFType] = useState<FollowUpType>("lead_followup");
  const [fMsg, setFMsg] = useState("");
  const [rCustomerId, setRCustomerId] = useState("");
  const [rRating, setRRating] = useState(5);
  const [rComment, setRComment] = useState("");
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadAll() {
    try {
      const [fups, revs, custs] = await Promise.all([
        clinicApi.listFollowUps(filterStatus || undefined),
        clinicApi.listReviews(),
        clinicApi.listCustomers(),
      ]);
      setFollowups(fups);
      setReviews(revs);
      setCustomers(custs);
      if (!fCustomerId && custs[0]) setFCustomerId(custs[0].id);
      if (!rCustomerId && custs[0]) setRCustomerId(custs[0].id);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load follow-ups.");
    }
  }

  useEffect(() => {
    void loadAll();
  }, [filterStatus]);

  async function handleCreateFollowUp() {
    if (!fCustomerId || !fMsg.trim()) return;
    try {
      await clinicApi.createFollowUp({
        customer_id: fCustomerId,
        followup_type: fType,
        channel: "whatsapp",
        scheduled_at: new Date(Date.now() + 3600 * 1000).toISOString(),
        message_content: fMsg.trim(),
      });
      setFMsg("");
      setBanner("Follow-up scheduled in PostgreSQL (respecting patient opt-out settings).");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to schedule follow-up.");
    }
  }

  async function handleRunDue() {
    const processed = await clinicApi.runDueFollowUps();
    setBanner(`Executed ${processed.length} due follow-up task(s).`);
    await loadAll();
  }

  async function handleSubmitReview() {
    if (!rCustomerId) return;
    const rev = await clinicApi.submitReview({
      customer_id: rCustomerId,
      rating: rRating,
      comment: rComment.trim() || undefined,
    });
    setRComment("");
    setBanner(
      rev.google_review_sent
        ? "Rating recorded! Satisfied patient automatically queued for Google Review link."
        : "Low rating recorded! Clinic staff alerted immediately via Owner Notifications."
    );
    await loadAll();
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Automated Follow-ups, Reminders &amp; Reviews</h1>
          <p>24h appointment reminders, lead follow-ups, retry failed deliveries &amp; Google Reviews</p>
        </div>
        <div className="toolbar-row">
          <select className="select" style={{ width: "160px" }} value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}>
            <option value="">All Statuses</option>
            <option value="scheduled">Scheduled</option>
            <option value="completed">Completed</option>
            <option value="sent">Sent</option>
            <option value="failed">Failed</option>
          </select>
          <button type="button" className="btn btn-primary" onClick={() => void handleRunDue()}>
            <Play size={14} /> Run Due Reminders Now
          </button>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {banner && <div className="success-banner">{banner}</div>}

      <div className="grid-2">
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "0.7rem" }}>
          <h3 className="card-title"><BellRing size={16} /> Schedule Follow-up</h3>
          <div className="form-grid">
            <select className="select" value={fCustomerId} onChange={(e) => setFCustomerId(e.target.value)}>
              {customers.map((c) => <option key={c.id} value={c.id}>{c.display_name ?? c.external_user_id}</option>)}
            </select>
            <select className="select" value={fType} onChange={(e) => setFType(e.target.value as FollowUpType)}>
              <option value="appointment_reminder">Appointment Reminder</option>
              <option value="lead_followup">Lead Follow-up</option>
              <option value="post_visit_feedback">Post-Visit Feedback</option>
              <option value="review_request">Google Review Request</option>
            </select>
          </div>
          <input className="input" placeholder="Message content (Arabic or English)..." value={fMsg} onChange={(e) => setFMsg(e.target.value)} />
          <button type="button" className="btn btn-indigo" onClick={() => void handleCreateFollowUp()}>
            <Plus size={14} /> Schedule Task
          </button>
        </div>

        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "0.7rem" }}>
          <h3 className="card-title"><Star size={16} /> Record Post-Visit Rating</h3>
          <div className="form-grid">
            <select className="select" value={rCustomerId} onChange={(e) => setRCustomerId(e.target.value)}>
              {customers.map((c) => <option key={c.id} value={c.id}>{c.display_name ?? c.external_user_id}</option>)}
            </select>
            <select className="select" value={rRating} onChange={(e) => setRRating(Number(e.target.value))}>
              <option value={5}>5 Stars — Excellent (Auto Google Review)</option>
              <option value={4}>4 Stars — Good (Auto Google Review)</option>
              <option value={3}>3 Stars — Needs Follow-up (Alert Staff)</option>
              <option value={2}>2 Stars — Unhappy (Alert Staff)</option>
              <option value={1}>1 Star — Critical (Alert Staff)</option>
            </select>
          </div>
          <input className="input" placeholder="Patient feedback comment..." value={rComment} onChange={(e) => setRComment(e.target.value)} />
          <button type="button" className="btn btn-primary" onClick={() => void handleSubmitReview()}>
            <Star size={14} /> Submit Rating &amp; Route
          </button>
        </div>
      </div>

      <div className="card">
        <h3 className="card-title" style={{ marginBottom: "0.75rem" }}>Follow-up Queue ({followups.length})</h3>
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Patient</th><th>Type</th><th>Message</th><th>Status</th><th>Error</th><th>Action</th></tr>
            </thead>
            <tbody>
              {followups.map((f) => (
                <tr key={f.id}>
                  <td><strong>{f.customer_name}</strong></td>
                  <td><span className="pill cyan">{f.followup_type.replace(/_/g, " ")}</span></td>
                  <td style={{ maxWidth: "320px", fontSize: "0.8rem" }}>{f.message_content}</td>
                  <td>
                    <span className={`pill ${f.status === "completed" || f.status === "sent" ? "green" : f.status === "failed" ? "red" : "amber"}`}>
                      {f.status}
                    </span>
                  </td>
                  <td style={{ fontSize: "0.77rem", color: "#fca5a5" }}>{f.last_error ?? "—"}</td>
                  <td>
                    {(f.status === "failed" || f.status === "scheduled") && (
                      <button type="button" className="btn btn-sm" onClick={() => void clinicApi.retryFollowUp(f.id).then(loadAll)}>
                        <RotateCcw size={12} /> {f.status === "failed" ? "Retry" : "Send Now"}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h3 className="card-title" style={{ marginBottom: "0.75rem" }}>Patient Reviews ({reviews.length})</h3>
        <div className="grid-3">
          {reviews.map((r) => (
            <div key={r.id} style={{ padding: "0.85rem", borderRadius: "11px", background: "var(--bg-inset)", border: "1px solid var(--border)" }}>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <strong>{r.customer_name}</strong>
                <span className={`pill ${r.rating >= 4 ? "green" : "red"}`}>{r.rating} ★</span>
              </div>
              <p style={{ fontSize: "0.81rem", color: "var(--text-secondary)", margin: "0.4rem 0" }}>
                {r.comment ?? "No comment provided."}
              </p>
              <div style={{ fontSize: "0.73rem", color: "var(--text-muted)" }}>
                {r.google_review_sent ? "Google Review link sent" : r.staff_notified ? "Staff alerted for recovery" : "Recorded"}
              </div>
            </div>
          ))}
        </div>
      </div>
    </>
  );
}
