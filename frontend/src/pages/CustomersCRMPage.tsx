/** Page 4: Customers CRM — patient directory, segmentation, 360 profile & persistent notes. */

import { Plus, Search, StickyNote, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";
import { clinicApi } from "../services/clinicApi";
import type { ChannelType } from "../types/api";
import type {
  CustomerDetailDTO,
  CustomerLifecycleStatus,
  CustomerSummaryDTO,
} from "../types/clinic";

export function CustomersCRMPage() {
  const [customers, setCustomers] = useState<CustomerSummaryDTO[]>([]);
  const [search, setSearch] = useState("");
  const [segment, setSegment] = useState("");
  const [selected, setSelected] = useState<CustomerDetailDTO | null>(null);
  const [showAdd, setShowAdd] = useState(false);
  const [newName, setNewName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newChannel, setNewChannel] = useState<ChannelType>("whatsapp");
  const [newStatus, setNewStatus] = useState<CustomerLifecycleStatus>("lead");
  const [noteText, setNoteText] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function loadCustomers() {
    try {
      const list = await clinicApi.listCustomers(search || undefined, segment || undefined);
      setCustomers(list);
      if (selected) {
        const refreshed = await clinicApi.getCustomerDetail(selected.id);
        setSelected(refreshed);
      } else if (list[0]) {
        const first = await clinicApi.getCustomerDetail(list[0].id);
        setSelected(first);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load customers.");
    }
  }

  useEffect(() => {
    void loadCustomers();
  }, [segment]);

  async function handleSelectCustomer(id: string) {
    const detail = await clinicApi.getCustomerDetail(id);
    setSelected(detail);
  }

  async function handleCreateCustomer() {
    if (!newName.trim()) return;
    try {
      const created = await clinicApi.createCustomer({
        display_name: newName.trim(),
        phone: newPhone.trim() || undefined,
        email: newEmail.trim() || undefined,
        channel: newChannel,
        lifecycle_status: newStatus,
      });
      setShowAdd(false);
      setNewName("");
      setNewPhone("");
      setNewEmail("");
      await loadCustomers();
      await handleSelectCustomer(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create patient.");
    }
  }

  async function handleAddNote() {
    if (!selected || !noteText.trim()) return;
    await clinicApi.addCustomerNote(selected.id, noteText.trim());
    setNoteText("");
    await handleSelectCustomer(selected.id);
  }

  async function handleSegmentChange(status: CustomerLifecycleStatus) {
    if (!selected) return;
    await clinicApi.updateCustomer(selected.id, { lifecycle_status: status });
    await loadCustomers();
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Patients &amp; Customers CRM</h1>
          <p>360° patient profiles, persistent AI memory notes, booking history &amp; segmentation</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setShowAdd((v) => !v)}>
          <UserPlus size={15} /> Add Patient
        </button>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {showAdd && (
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: "0.75rem" }}>Create New Patient Profile</h3>
          <div className="form-grid">
            <div className="field-group">
              <label>Full Name</label>
              <input className="input" value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="e.g. Layla Ibrahim" />
            </div>
            <div className="field-group">
              <label>Phone</label>
              <input className="input" value={newPhone} onChange={(e) => setNewPhone(e.target.value)} placeholder="+20100..." />
            </div>
            <div className="field-group">
              <label>Email</label>
              <input className="input" value={newEmail} onChange={(e) => setNewEmail(e.target.value)} placeholder="patient@example.com" />
            </div>
            <div className="field-group">
              <label>Channel</label>
              <select className="select" value={newChannel} onChange={(e) => setNewChannel(e.target.value as ChannelType)}>
                <option value="whatsapp">WhatsApp</option>
                <option value="telegram">Telegram</option>
                <option value="messenger">Messenger</option>
                <option value="web_chat">Web Chat</option>
              </select>
            </div>
            <div className="field-group">
              <label>Lifecycle Segment</label>
              <select className="select" value={newStatus} onChange={(e) => setNewStatus(e.target.value as CustomerLifecycleStatus)}>
                <option value="lead">Lead</option>
                <option value="prospect">Prospect</option>
                <option value="patient">Patient</option>
                <option value="vip">VIP</option>
              </select>
            </div>
          </div>
          <div className="toolbar-row" style={{ marginTop: "0.85rem" }}>
            <button type="button" className="btn btn-primary" onClick={() => void handleCreateCustomer()}>
              <Plus size={14} /> Save Patient to PostgreSQL
            </button>
          </div>
        </div>
      )}

      <div className="toolbar-row">
        <input
          className="input"
          style={{ maxWidth: "320px" }}
          placeholder="Search name, phone, or email..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void loadCustomers()}
        />
        <button type="button" className="btn" onClick={() => void loadCustomers()}>
          <Search size={14} /> Search
        </button>
        <select className="select" style={{ width: "170px" }} value={segment} onChange={(e) => setSegment(e.target.value)}>
          <option value="">All Segments</option>
          <option value="vip">VIP</option>
          <option value="patient">Patient</option>
          <option value="prospect">Prospect</option>
          <option value="lead">Lead</option>
        </select>
      </div>

      <div className="split-pane">
        <div className="card" style={{ padding: "0.8rem" }}>
          <h3 className="card-title" style={{ marginBottom: "0.65rem" }}>Directory ({customers.length})</h3>
          <div className="hbar-list">
            {customers.map((c) => (
              <button
                key={c.id}
                type="button"
                className={`nav-item ${selected?.id === c.id ? "active" : ""}`}
                style={{ flexDirection: "column", alignItems: "flex-start", border: "1px solid var(--border)" }}
                onClick={() => void handleSelectCustomer(c.id)}
              >
                <div style={{ display: "flex", width: "100%", justifyContent: "space-between" }}>
                  <strong>{c.display_name ?? c.external_user_id}</strong>
                  <span className={`pill ${c.lifecycle_status === "vip" ? "amber" : c.lifecycle_status === "patient" ? "green" : "blue"}`}>
                    {c.lifecycle_status}
                  </span>
                </div>
                <span style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
                  {c.phone ?? c.channel} · {c.appointment_count} bookings
                </span>
              </button>
            ))}
          </div>
        </div>

        <div className="card">
          {selected ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
              <div className="card-header" style={{ marginBottom: 0 }}>
                <div>
                  <h3 className="card-title">{selected.display_name ?? selected.external_user_id}</h3>
                  <p className="card-desc">
                    {selected.phone ?? "No phone"} · {selected.email ?? "No email"} · Channel: {selected.channel} · Dialect: {selected.preferred_dialect}
                  </p>
                </div>
                <select
                  className="select"
                  style={{ width: "140px" }}
                  value={selected.lifecycle_status}
                  onChange={(e) => void handleSegmentChange(e.target.value as CustomerLifecycleStatus)}
                >
                  <option value="lead">Lead</option>
                  <option value="prospect">Prospect</option>
                  <option value="patient">Patient</option>
                  <option value="vip">VIP</option>
                  <option value="inactive">Inactive</option>
                </select>
              </div>

              <div>
                <h4 style={{ margin: "0 0 0.5rem" }}>Appointment History ({selected.appointments.length})</h4>
                <div className="data-table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr><th>Code</th><th>Service</th><th>Doctor</th><th>Date</th><th>Status</th></tr>
                    </thead>
                    <tbody>
                      {selected.appointments.map((a) => (
                        <tr key={a.id}>
                          <td><code>{a.booking_code}</code></td>
                          <td>{a.service_name}</td>
                          <td>{a.staff_name}</td>
                          <td>{new Date(a.start_time).toLocaleString()}</td>
                          <td><span className={`pill ${a.status === "cancelled" ? "red" : "green"}`}>{a.status}</span></td>
                        </tr>
                      ))}
                      {selected.appointments.length === 0 && (
                        <tr><td colSpan={5} className="muted-empty">No appointments yet.</td></tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              <div>
                <h4 style={{ margin: "0 0 0.5rem" }}>
                  <StickyNote size={14} style={{ verticalAlign: "middle" }} /> Persistent CRM &amp; AI Memory Notes ({selected.notes.length})
                </h4>
                <div className="toolbar-row" style={{ marginBottom: "0.65rem" }}>
                  <input
                    className="input"
                    style={{ flex: 1 }}
                    placeholder="Add preference or follow-up note..."
                    value={noteText}
                    onChange={(e) => setNoteText(e.target.value)}
                  />
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => void handleAddNote()}>
                    Add Note
                  </button>
                </div>
                <div className="hbar-list">
                  {selected.notes.map((n) => (
                    <div key={n.id} style={{ padding: "0.55rem 0.75rem", background: "var(--bg-inset)", borderRadius: "9px", border: "1px solid var(--border)", fontSize: "0.82rem" }}>
                      <strong>{n.author_name}</strong> <span className="pill slate">{n.category}</span>
                      <p style={{ margin: "0.25rem 0 0", color: "var(--text-secondary)" }}>{n.content}</p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <p className="muted-empty">Select a patient from the directory to view their 360° profile.</p>
          )}
        </div>
      </div>
    </>
  );
}
