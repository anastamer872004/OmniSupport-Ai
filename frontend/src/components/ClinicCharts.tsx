/** Lightweight crisp SVG charts for Overview & Analytics (zero external chart bloat). */

interface SeriesPoint {
  date: string;
  conversations: number;
  appointments: number;
  revenue_egp: number;
}

export function ActivityTrendChart({ data }: { data: SeriesPoint[] }) {
  const maxVal = Math.max(1, ...data.map((d) => Math.max(d.conversations, d.appointments)));

  return (
    <div className="svg-chart-wrap">
      <svg viewBox="0 0 560 190" className="trend-svg" role="img" aria-label="7-day clinic activity">
        {[0, 0.25, 0.5, 0.75, 1].map((ratio) => {
          const y = 155 - ratio * 130;
          return (
            <line
              key={ratio}
              x1="32"
              y1={y}
              x2="544"
              y2={y}
              stroke="rgba(148,163,184,0.14)"
              strokeDasharray="3 4"
            />
          );
        })}
        {data.map((point, idx) => {
          const groupX = 48 + idx * 72;
          const convH = Math.max(4, (point.conversations / maxVal) * 125);
          const apptH = Math.max(4, (point.appointments / maxVal) * 125);
          return (
            <g key={point.date}>
              <rect
                x={groupX}
                y={155 - convH}
                width="20"
                height={convH}
                rx="5"
                fill="url(#gradCyan)"
              >
                <title>{`${point.date}: ${point.conversations} conversations`}</title>
              </rect>
              <rect
                x={groupX + 24}
                y={155 - apptH}
                width="20"
                height={apptH}
                rx="5"
                fill="url(#gradIndigo)"
              >
                <title>{`${point.date}: ${point.appointments} bookings (${point.revenue_egp} EGP)`}</title>
              </rect>
              <text x={groupX + 22} y="176" textAnchor="middle" fill="#94a3b8" fontSize="10.5">
                {point.date.slice(5)}
              </text>
            </g>
          );
        })}
        <defs>
          <linearGradient id="gradCyan" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#22d3ee" />
            <stop offset="100%" stopColor="#0284c7" />
          </linearGradient>
          <linearGradient id="gradIndigo" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#818cf8" />
            <stop offset="100%" stopColor="#4f46e5" />
          </linearGradient>
        </defs>
      </svg>
      <div className="chart-legend">
        <span>
          <i className="legend-dot cyan" /> Conversations
        </span>
        <span>
          <i className="legend-dot indigo" /> Appointments
        </span>
      </div>
    </div>
  );
}

export function HorizontalBarList({
  items,
  unit = "",
  accent = "indigo",
}: {
  items: Array<{ label: string; value: number; subtitle?: string }>;
  unit?: string;
  accent?: "indigo" | "emerald" | "cyan" | "amber";
}) {
  const max = Math.max(1, ...items.map((i) => i.value));
  if (items.length === 0) {
    return <p className="muted-empty">No data recorded yet.</p>;
  }
  return (
    <div className="hbar-list">
      {items.map((item) => (
        <div className="hbar-row" key={item.label}>
          <div className="hbar-meta">
            <span className="hbar-label">{item.label}</span>
            <span className="hbar-value">
              {item.value.toLocaleString()}
              {unit}
              {item.subtitle ? <small> · {item.subtitle}</small> : null}
            </span>
          </div>
          <div className="hbar-track">
            <div
              className={`hbar-fill ${accent}`}
              style={{ width: `${Math.max(4, Math.round((item.value / max) * 100))}%` }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}
