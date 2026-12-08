/** JWT Authentication Login Screen for clinic staff (RBAC). */

import { Lock, Sparkles } from "lucide-react";
import { type FormEvent, useState } from "react";
import { clinicApi } from "../services/clinicApi";
import type { UserDTO } from "../types/clinic";

export function LoginScreen({ onAuthenticated }: { onAuthenticated: (user: UserDTO) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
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
            placeholder="name@clinic.com"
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
            placeholder="Enter your password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>

        <button type="submit" className="btn btn-primary" disabled={loading}>
          <Lock size={15} /> {loading ? "Signing in..." : "Sign In to Clinic Dashboard"}
        </button>
      </form>
    </div>
  );
}
