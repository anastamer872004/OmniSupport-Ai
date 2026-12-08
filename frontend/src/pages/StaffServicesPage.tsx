/** Page 6: Doctors & Services — manage clinic specialists, schedules & service pricing. */

import { Plus, Stethoscope, Tag } from "lucide-react";
import { useEffect, useState } from "react";
import { clinicApi } from "../services/clinicApi";
import type { ServiceDTO, StaffDTO } from "../types/clinic";

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function StaffServicesPage() {
  const [staff, setStaff] = useState<StaffDTO[]>([]);
  const [services, setServices] = useState<ServiceDTO[]>([]);
  const [svcCode, setSvcCode] = useState("");
  const [svcName, setSvcName] = useState("");
  const [svcCat, setSvcCat] = useState("cosmetic");
  const [svcPrice, setSvcPrice] = useState("1500");
  const [svcDur, setSvcDur] = useState("45");
  const [docCode, setDocCode] = useState("");
  const [docName, setDocName] = useState("");
  const [docSpec, setDocSpec] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadAll() {
    try {
      const [docs, svcs] = await Promise.all([clinicApi.listStaff(), clinicApi.listServices()]);
      setStaff(docs);
      setServices(svcs);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load doctors & services.");
    }
  }

  useEffect(() => {
    void loadAll();
  }, []);

  async function handleAddService() {
    if (!svcCode.trim() || !svcName.trim()) return;
    try {
      await clinicApi.createService({
        code: svcCode.trim().toUpperCase(),
        name: svcName.trim(),
        category: svcCat,
        description: `${svcName.trim()} offered at NileSmile Dental Clinic.`,
        duration_minutes: Number(svcDur),
        price_egp: Number(svcPrice),
      });
      setSvcCode("");
      setSvcName("");
      setMsg("New service added to catalog & AI tools immediately.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create service.");
    }
  }

  async function handleAddDoctor() {
    if (!docCode.trim() || !docName.trim()) return;
    try {
      await clinicApi.createStaff({
        code: docCode.trim().toUpperCase(),
        name: docName.trim(),
        role_title: "Dental Specialist",
        specialty: docSpec.trim() || "General Dentistry",
      });
      setDocCode("");
      setDocName("");
      setDocSpec("");
      setMsg("Doctor added with default Sat–Thu 10:00–20:00 availability.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add doctor.");
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Doctors &amp; Dental Services</h1>
          <p>Changes sync live to PostgreSQL, real-time availability slots, and AI Agent tools</p>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {msg && <div className="success-banner">{msg}</div>}

      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title"><Stethoscope size={16} /> Clinic Doctors &amp; Specialists ({staff.length})</h3>
            <p className="card-desc">Active specialists available for patient bookings</p>
          </div>
        </div>

        <div className="form-grid" style={{ marginBottom: "1rem" }}>
          <input className="input" placeholder="Code (e.g. DR-HASSAN)" value={docCode} onChange={(e) => setDocCode(e.target.value)} />
          <input className="input" placeholder="Doctor Name" value={docName} onChange={(e) => setDocName(e.target.value)} />
          <input className="input" placeholder="Specialty (e.g. Oral Surgery)" value={docSpec} onChange={(e) => setDocSpec(e.target.value)} />
          <button type="button" className="btn btn-primary" onClick={() => void handleAddDoctor()}>
            <Plus size={14} /> Add Doctor
          </button>
        </div>

        <div className="grid-3">
          {staff.map((doc) => (
            <div key={doc.id} style={{ padding: "0.9rem", borderRadius: "12px", background: "var(--bg-inset)", border: "1px solid var(--border)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>{doc.name}</strong>
                <button
                  type="button"
                  className={`pill ${doc.is_active ? "green" : "slate"}`}
                  style={{ cursor: "pointer" }}
                  onClick={() => void clinicApi.updateStaff(doc.id, { is_active: !doc.is_active }).then(loadAll)}
                >
                  {doc.is_active ? "Active" : "Paused"}
                </button>
              </div>
              <div style={{ fontSize: "0.78rem", color: "#67e8f9", marginTop: "0.2rem" }}>{doc.specialty}</div>
              <p style={{ fontSize: "0.77rem", color: "var(--text-muted)", margin: "0.45rem 0" }}>{doc.bio ?? doc.role_title}</p>
              <div style={{ display: "flex", gap: "0.28rem", flexWrap: "wrap" }}>
                {doc.availability.filter((a) => a.is_active).map((a) => (
                  <span key={a.id} className="pill slate">{DAY_NAMES[a.day_of_week]} {a.start_time}-{a.end_time}</span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title"><Tag size={16} /> Dental Services &amp; Pricing Catalog ({services.length})</h3>
            <p className="card-desc">Transparent EGP pricing &amp; durations used by AI quoting and booking</p>
          </div>
        </div>

        <div className="form-grid" style={{ marginBottom: "1rem" }}>
          <input className="input" placeholder="Code (e.g. CROWN-ZIR)" value={svcCode} onChange={(e) => setSvcCode(e.target.value)} />
          <input className="input" placeholder="Service Name" value={svcName} onChange={(e) => setSvcName(e.target.value)} />
          <input className="input" placeholder="Category" value={svcCat} onChange={(e) => setSvcCat(e.target.value)} />
          <input className="input" type="number" placeholder="Price EGP" value={svcPrice} onChange={(e) => setSvcPrice(e.target.value)} />
          <input className="input" type="number" placeholder="Duration (min)" value={svcDur} onChange={(e) => setSvcDur(e.target.value)} />
          <button type="button" className="btn btn-primary" onClick={() => void handleAddService()}>
            <Plus size={14} /> Add Service
          </button>
        </div>

        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Code</th><th>Service</th><th>Category</th><th>Duration</th><th>Price (EGP)</th><th>Status</th></tr>
            </thead>
            <tbody>
              {services.map((s) => (
                <tr key={s.id}>
                  <td><code>{s.code}</code></td>
                  <td>
                    <strong>{s.name}</strong>
                    {s.name_ar && <div style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>{s.name_ar}</div>}
                  </td>
                  <td><span className="pill blue">{s.category}</span></td>
                  <td>{s.duration_minutes} min</td>
                  <td><strong>{s.price_egp.toLocaleString()} EGP</strong></td>
                  <td>
                    <button
                      type="button"
                      className={`pill ${s.is_active ? "green" : "slate"}`}
                      style={{ cursor: "pointer" }}
                      onClick={() => void clinicApi.updateService(s.id, { is_active: !s.is_active }).then(loadAll)}
                    >
                      {s.is_active ? "Active" : "Hidden"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
