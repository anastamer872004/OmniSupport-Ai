/** Page 10: Analytics — Conversion funnel, trends, channel mix, AI vs Human & CSAT. */

import { BarChart3, Cpu, Filter, Star, TrendingUp } from "lucide-react";
import { useEffect, useState } from "react";
import { ActivityTrendChart, HorizontalBarList } from "../components/ClinicCharts";
import { clinicApi } from "../services/clinicApi";
import type { ClinicAnalyticsDTO } from "../types/clinic";

export function AnalyticsPage() {
  const [data, setData] = useState<ClinicAnalyticsDTO | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void clinicApi
      .getClinicAnalytics()
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load analytics."));
  }, []);

  if (error) return <div className="error-banner">{error}</div>;
  if (!data) return <p className="muted-empty">Loading clinic analytics from PostgreSQL...</p>;

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Clinic Growth, Conversion &amp; AI FinOps Analytics</h1>
          <p>Real-time performance metrics across channels, services, AI latency, and satisfaction</p>
        </div>
      </div>

      <div className="kpi-grid-4">
        <div className="kpi-card">
          <div className="kpi-top"><span>Lead Conversion Rate</span><TrendingUp size={15} /></div>
          <div className="kpi-value">{(data.lead_conversion_rate * 100).toFixed(1)}%</div>
          <div className="kpi-sub">{data.total_appointments} bookings from {data.total_customers} contacts</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top"><span>AI vs Human Resolution</span><BarChart3 size={15} /></div>
          <div className="kpi-value">{(data.ai_resolution_rate * 100).toFixed(0)}% AI</div>
          <div className="kpi-sub">{(data.human_escalation_rate * 100).toFixed(1)}% escalated · {data.open_escalations} open</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top"><span>Customer Satisfaction</span><Star size={15} /></div>
          <div className="kpi-value">{data.avg_rating.toFixed(1)} / 5.0</div>
          <div className="kpi-sub">Based on {data.total_reviews} verified post-visit review(s)</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top"><span>AI Token FinOps &amp; Speed</span><Cpu size={15} /></div>
          <div className="kpi-value">{data.avg_latency_ms.toFixed(0)} ms</div>
          <div className="kpi-sub">{data.total_tokens.toLocaleString()} tokens · ${data.total_cost_usd.toFixed(5)} USD</div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: "0.75rem" }}>
            <TrendingUp size={16} /> Conversations &amp; Bookings Over Time
          </h3>
          <ActivityTrendChart data={data.daily_series} />
        </div>
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: "0.75rem" }}>
            <Filter size={16} /> Patient Conversion Funnel
          </h3>
          <HorizontalBarList
            accent="cyan"
            items={data.conversion_funnel.map((f) => ({ label: f.stage, value: f.count }))}
          />
        </div>
      </div>

      <div className="grid-3">
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: "0.75rem" }}>Popular Dental Services</h3>
          <HorizontalBarList
            accent="emerald"
            unit=" EGP"
            items={data.popular_services.map((s) => ({
              label: s.service_name,
              value: s.revenue_egp,
              subtitle: `${s.bookings} visits`,
            }))}
          />
        </div>
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: "0.75rem" }}>Channel Performance</h3>
          <HorizontalBarList
            accent="indigo"
            items={Object.entries(data.channel_breakdown).map(([label, value]) => ({ label, value }))}
          />
        </div>
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: "0.75rem" }}>Detected Languages &amp; Intents</h3>
          <HorizontalBarList
            accent="amber"
            items={Object.entries(data.intent_breakdown).map(([label, value]) => ({
              label: label.replace(/_/g, " "),
              value,
            }))}
          />
        </div>
      </div>
    </>
  );
}
