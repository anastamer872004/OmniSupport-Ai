/** Page 1: Clinic Manager Overview — live KPIs, 7-day trend, upcoming visits & alerts. */

import {
  Bell,
  Bot,
  CalendarCheck,
  CheckCircle2,
  Clock,
  DollarSign,
  TrendingUp,
  UserCheck,
  Users,
} from "lucide-react";
import { useEffect, useState } from "react";
import { ActivityTrendChart, HorizontalBarList } from "../components/ClinicCharts";
import { clinicApi } from "../services/clinicApi";
import type { AppointmentDTO, ClinicAnalyticsDTO, NotificationDTO } from "../types/clinic";

export function OverviewPage({ onNavigate }: { onNavigate: (page: string) => void }) {
  const [analytics, setAnalytics] = useState<ClinicAnalyticsDTO | null>(null);
  const [appointments, setAppointments] = useState<AppointmentDTO[]>([]);
  const [notifications, setNotifications] = useState<NotificationDTO[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function loadOverview() {
    try {
      const [stats, appts, alerts] = await Promise.all([
        clinicApi.getClinicAnalytics(),
        clinicApi.listAppointments(),
        clinicApi.listNotifications(),
      ]);
      setAnalytics(stats);
      setAppointments(appts);
      setNotifications(alerts);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load overview metrics.");
    }
  }

  useEffect(() => {
    void loadOverview();
  }, []);

  async function handleMarkRead(id: string) {
    await clinicApi.markNotificationRead(id);
    setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
  }

  const upcoming = appointments
    .filter((a) => a.status === "confirmed" || a.status === "pending")
    .slice(0, 6);

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Clinic Operations Overview</h1>
          <p>Live NileSmile Dental Clinic KPIs powered by PostgreSQL, AI Agent &amp; n8n</p>
        </div>
        <div className="toolbar-row">
          <button type="button" className="btn" onClick={() => onNavigate("appointments")}>
            <CalendarCheck size={15} /> Manage Appointments
          </button>
          <button type="button" className="btn btn-primary" onClick={() => onNavigate("conversations")}>
            <Bot size={15} /> Open Live AI Chat
          </button>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="kpi-grid-4">
        <div className="kpi-card">
          <div className="kpi-top">
            <span>Total Patients &amp; Leads</span>
            <Users size={16} />
          </div>
          <div className="kpi-value">{analytics?.total_customers ?? "—"}</div>
          <div className="kpi-sub">
            Conversion rate: {analytics ? `${(analytics.lead_conversion_rate * 100).toFixed(1)}%` : "—"}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span>Total Appointments</span>
            <CalendarCheck size={16} />
          </div>
          <div className="kpi-value">{analytics?.total_appointments ?? "—"}</div>
          <div className="kpi-sub">
            Today: {analytics?.today_appointments ?? 0} · Pending: {analytics?.pending_appointments ?? 0}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span>AI Resolution Rate</span>
            <Bot size={16} />
          </div>
          <div className="kpi-value">
            {analytics ? `${(analytics.ai_resolution_rate * 100).toFixed(0)}%` : "—"}
          </div>
          <div className="kpi-sub">
            Escalation: {analytics ? `${(analytics.human_escalation_rate * 100).toFixed(1)}%` : "—"} ·{" "}
            {analytics?.total_conversations ?? 0} chats
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top">
            <span>Booked Revenue (EGP)</span>
            <DollarSign size={16} />
          </div>
          <div className="kpi-value">
            {analytics ? `${analytics.total_revenue_egp.toLocaleString()} EGP` : "—"}
          </div>
          <div className="kpi-sub">
            CSAT: {analytics ? `${analytics.avg_rating.toFixed(1)} ★ (${analytics.total_reviews} reviews)` : "—"}
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <TrendingUp size={16} /> 7-Day Conversations &amp; Bookings
              </h3>
              <p className="card-desc">Live daily counts aggregated from PostgreSQL</p>
            </div>
          </div>
          {analytics ? <ActivityTrendChart data={analytics.daily_series} /> : <p className="muted-empty">Loading chart...</p>}
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <UserCheck size={16} /> Top Services by Revenue
              </h3>
              <p className="card-desc">Non-cancelled appointments across all channels</p>
            </div>
          </div>
          {analytics ? (
            <HorizontalBarList
              accent="emerald"
              unit=" EGP"
              items={analytics.popular_services.map((s) => ({
                label: s.service_name,
                value: s.revenue_egp,
                subtitle: `${s.bookings} bookings`,
              }))}
            />
          ) : (
            <p className="muted-empty">Loading services...</p>
          )}
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <Clock size={16} /> Upcoming Appointments
              </h3>
              <p className="card-desc">Confirmed and pending visits on the clinic schedule</p>
            </div>
          </div>
          <div className="data-table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Patient</th>
                  <th>Service</th>
                  <th>Doctor</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {upcoming.map((a) => (
                  <tr key={a.id}>
                    <td><code>{a.booking_code}</code></td>
                    <td>{a.customer_name}</td>
                    <td>{a.service_name}</td>
                    <td>{a.staff_name}</td>
                    <td>
                      <span className={`pill ${a.status === "confirmed" ? "green" : "amber"}`}>
                        {a.status}
                      </span>
                    </td>
                  </tr>
                ))}
                {upcoming.length === 0 && (
                  <tr>
                    <td colSpan={5} className="muted-empty">No upcoming appointments scheduled.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <Bell size={16} /> Recent Clinic Alerts &amp; Activity
              </h3>
              <p className="card-desc">Real-time owner notifications from AI tools and bookings</p>
            </div>
          </div>
          <div className="hbar-list">
            {notifications.slice(0, 6).map((note) => (
              <div
                key={note.id}
                style={{
                  padding: "0.68rem 0.8rem",
                  borderRadius: "10px",
                  background: note.is_read ? "var(--bg-inset)" : "rgba(16,185,129,0.08)",
                  border: "1px solid var(--border)",
                  display: "flex",
                  justifyContent: "space-between",
                  gap: "0.75rem",
                  alignItems: "center",
                }}
              >
                <div>
                  <div style={{ fontWeight: 600, fontSize: "0.84rem" }}>
                    <span
                      className={`pill ${
                        note.severity === "critical" ? "red" : note.severity === "warning" ? "amber" : "cyan"
                      }`}
                      style={{ marginRight: "0.45rem" }}
                    >
                      {note.severity}
                    </span>
                    {note.title}
                  </div>
                  <p style={{ margin: "0.24rem 0 0", fontSize: "0.78rem", color: "var(--text-muted)" }}>
                    {note.message}
                  </p>
                </div>
                {!note.is_read && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => void handleMarkRead(note.id)}
                  >
                    <CheckCircle2 size={13} /> Read
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </>
  );
}
