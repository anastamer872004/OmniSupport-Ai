/** Page 12: Settings — Clinic Profile, Working Hours, Users/RBAC & Security Audit Logs. */

import { Building2, Save, Shield, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";
import { clinicApi } from "../services/clinicApi";
import type { AuditLogDTO, BusinessProfileDTO, UserDTO, UserRole } from "../types/clinic";

export function SettingsPage() {
  const [profile, setProfile] = useState<BusinessProfileDTO | null>(null);
  const [users, setUsers] = useState<UserDTO[]>([]);
  const [logs, setLogs] = useState<AuditLogDTO[]>([]);
  const [newEmail, setNewEmail] = useState("");
  const [newName, setNewName] = useState("");
  const [newPass, setNewPass] = useState("");
  const [newRole, setNewRole] = useState<UserRole>("receptionist");
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadAll() {
    try {
      const [prof, userList, auditList] = await Promise.all([
        clinicApi.getClinicProfile(),
        clinicApi.listUsers(),
        clinicApi.listAuditLogs(),
      ]);
      setProfile(prof);
      setUsers(userList);
      setLogs(auditList);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load settings.");
    }
  }

  useEffect(() => {
    void loadAll();
  }, []);

  async function handleSaveProfile() {
    if (!profile) return;
    setError(null);
    setBanner(null);
    try {
      const updated = await clinicApi.updateClinicProfile({
        display_name: profile.display_name,
        tagline: profile.tagline,
        phone: profile.phone,
        email: profile.email,
        address: profile.address,
        timezone: profile.timezone,
        google_review_url: profile.google_review_url,
      });
      setProfile(updated);
      setBanner("Clinic profile & settings persisted to PostgreSQL.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save profile.");
    }
  }

  async function handleCreateUser() {
    if (!newEmail.trim() || !newName.trim() || newPass.length < 6) return;
    setError(null);
    try {
      await clinicApi.registerUser({
        email: newEmail.trim(),
        full_name: newName.trim(),
        password: newPass,
        role: newRole,
      });
      setNewEmail("");
      setNewName("");
      setNewPass("");
      setBanner("New staff user created with salted scrypt password & RBAC role.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add user.");
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Clinic Settings, RBAC Users &amp; Security Audit</h1>
          <p>Multi-tenant clinic configuration, working hours, role-based access, and audit trail</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => void handleSaveProfile()}>
          <Save size={15} /> Save Clinic Profile
        </button>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {banner && <div className="success-banner">{banner}</div>}

      {profile && (
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
          <h3 className="card-title"><Building2 size={16} /> Business Profile ({profile.business_type})</h3>
          <div className="form-grid">
            <div className="field-group">
              <label>Clinic / Business Name</label>
              <input className="input" value={profile.display_name} onChange={(e) => setProfile({ ...profile, display_name: e.target.value })} />
            </div>
            <div className="field-group">
              <label>Phone</label>
              <input className="input" value={profile.phone ?? ""} onChange={(e) => setProfile({ ...profile, phone: e.target.value })} />
            </div>
            <div className="field-group">
              <label>Email</label>
              <input className="input" value={profile.email ?? ""} onChange={(e) => setProfile({ ...profile, email: e.target.value })} />
            </div>
            <div className="field-group">
              <label>Time Zone</label>
              <input className="input" value={profile.timezone} onChange={(e) => setProfile({ ...profile, timezone: e.target.value })} />
            </div>
          </div>
          <div className="form-grid">
            <div className="field-group">
              <label>Address / Branches</label>
              <input className="input" value={profile.address ?? ""} onChange={(e) => setProfile({ ...profile, address: e.target.value })} />
            </div>
            <div className="field-group">
              <label>Google Review Link (sent to 4–5★ patients)</label>
              <input className="input" value={profile.google_review_url ?? ""} onChange={(e) => setProfile({ ...profile, google_review_url: e.target.value })} />
            </div>
          </div>
        </div>
      )}

      <div className="card">
        <h3 className="card-title" style={{ marginBottom: "0.75rem" }}><UserPlus size={16} /> Staff Users &amp; RBAC Roles ({users.length})</h3>
        <div className="form-grid" style={{ marginBottom: "0.9rem" }}>
          <input className="input" placeholder="Full Name" value={newName} onChange={(e) => setNewName(e.target.value)} />
          <input className="input" placeholder="Email" value={newEmail} onChange={(e) => setNewEmail(e.target.value)} />
          <input className="input" type="password" placeholder="Password (min 6 chars)" value={newPass} onChange={(e) => setNewPass(e.target.value)} />
          <select className="select" value={newRole} onChange={(e) => setNewRole(e.target.value as UserRole)}>
            <option value="owner">Owner</option>
            <option value="admin">Admin</option>
            <option value="doctor">Doctor</option>
            <option value="receptionist">Receptionist</option>
            <option value="viewer">Viewer</option>
          </select>
          <button type="button" className="btn btn-primary" onClick={() => void handleCreateUser()}>
            Add Staff Account
          </button>
        </div>

        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Last Login</th></tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td><strong>{u.full_name}</strong></td>
                  <td>{u.email}</td>
                  <td><span className="pill blue">{u.role}</span></td>
                  <td><span className={`pill ${u.is_active ? "green" : "red"}`}>{u.is_active ? "Active" : "Disabled"}</span></td>
                  <td style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                    {u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "Never"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h3 className="card-title" style={{ marginBottom: "0.75rem" }}><Shield size={16} /> Security Audit Log</h3>
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Actor</th><th>Action</th><th>Resource</th><th>Timestamp</th></tr>
            </thead>
            <tbody>
              {logs.slice(0, 15).map((log) => (
                <tr key={log.id}>
                  <td>{log.actor_email}</td>
                  <td><code>{log.action}</code></td>
                  <td>{log.resource_type}</td>
                  <td style={{ fontSize: "0.77rem", color: "var(--text-muted)" }}>{new Date(log.created_at).toLocaleString()}</td>
                </tr>
              ))}
              {logs.length === 0 && <tr><td colSpan={4} className="muted-empty">No security events logged yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
