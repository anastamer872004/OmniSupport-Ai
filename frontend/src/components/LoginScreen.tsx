/** JWT Authentication Login Screen with demo clinic credentials for instant testing. */

import { KeyRound, Lock, Sparkles } from "lucide-react";
import { type FormEvent, useState } from "react";
import { clinicApi } from "../services/clinicApi";
import type { UserDTO } from "../types/clinic";

export function LoginScreen({ onAuthenticated }: { onAuthenticated: (user: UserDTO) => void }) {
  const [email, setEmail] = useState("owner@nilesmile.clinic");
  const [password, setPassword] = useState("ClinicAdmin123!");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await clinicApi.login(email.trim(), password);
      clinicApi.setToken(res.access_token);
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-backdrop">
      <form className="login-card" onSubmit={(e) => void handleSubmit(e)}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
          <div className="sidebar-logo">
            <Sparkles size={20} />
          </div>
          <div>
            <h1 style={{ margin: 0, fontSize: "1.18rem" }}>OmniClinic AI</h1>
            <p style={{ margin: 0, fontSize: "0.78rem", color: "var(--text-muted)" }}>
              NileSmile Dental Clinic · Multi-Tenant Manager
            </p>
          </div>
        </div>

        {error && <div className="error-banner">{error}</div>}

        <div className="field-group">
          <label>Staff Email</label>
          <input
            type="email"
            className="input"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <div className="field-group">
          <label>Password</label>
          <input
            type="password"
            className="input"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>

        <button type="submit" className="btn btn-primary" disabled={loading}>
          <Lock size={15} /> {loading ? "Signing in..." : "Sign In to Clinic Dashboard"}
        </button>

        <div
          style={{
            padding: "0.7rem",
            borderRadius: "10px",
            background: "var(--bg-inset)",
            border: "1px solid var(--border)",
            fontSize: "0.76rem",
            color: "var(--text-muted)",
          }}
        >
          <div style={{ fontWeight: 600, color: "var(--text-secondary)", marginBottom: "0.3rem" }}>
            <KeyRound size={12} style={{ verticalAlign: "middle" }} /> Demo Clinic Accounts (RBAC):
          </div>
          <div>Owner: <code>owner@nilesmile.clinic</code> / <code>ClinicAdmin123!</code></div>
          <div>Reception: <code>reception@nilesmile.clinic</code> / <code>Reception123!</code></div>
          <div>Doctor: <code>doctor@nilesmile.clinic</code> / <code>Doctor123!</code></div>
        </div>
      </form>
    </div>
  );
}
