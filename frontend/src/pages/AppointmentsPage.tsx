/** Page 5: Appointments — Calendar Grid & List, Real-Time Slot Booking, Reschedule & Cancel. */

import { Calendar, Check, Clock, Plus, RefreshCw, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { clinicApi } from "../services/clinicApi";
import type {
  AppointmentDTO,
  AvailableSlotDTO,
  CustomerSummaryDTO,
  ServiceDTO,
  StaffDTO,
} from "../types/clinic";

function nextWorkdayISO(): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  if (d.getDay() === 5) d.setDate(d.getDate() + 1); // skip Friday
  return d.toISOString().slice(0, 10);
}

export function AppointmentsPage() {
  const [appointments, setAppointments] = useState<AppointmentDTO[]>([]);
  const [staff, setStaff] = useState<StaffDTO[]>([]);
  const [services, setServices] = useState<ServiceDTO[]>([]);
  const [customers, setCustomers] = useState<CustomerSummaryDTO[]>([]);
  const [viewMode, setViewMode] = useState<"list" | "calendar">("list");
  const [filterStaff, setFilterStaff] = useState("");
  const [filterStatus, setFilterStatus] = useState("");

  // Booking form state
  const [showBook, setShowBook] = useState(false);
  const [bookDate, setBookDate] = useState(nextWorkdayISO());
  const [bookCustomerId, setBookCustomerId] = useState("");
  const [bookServiceId, setBookServiceId] = useState("");
  const [bookStaffId, setBookStaffId] = useState("");
  const [slots, setSlots] = useState<AvailableSlotDTO[]>([]);
  const [selectedSlot, setSelectedSlot] = useState<AvailableSlotDTO | null>(null);
  const [bookNotes, setBookNotes] = useState("");
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadAll() {
    try {
      const [appts, docs, svcs, custs] = await Promise.all([
        clinicApi.listAppointments({
          staff_id: filterStaff || undefined,
          status: filterStatus || undefined,
        }),
        clinicApi.listStaff(),
        clinicApi.listServices(),
        clinicApi.listCustomers(),
      ]);
      setAppointments(appts);
      setStaff(docs);
      setServices(svcs);
      setCustomers(custs);
      if (!bookCustomerId && custs[0]) setBookCustomerId(custs[0].id);
      if (!bookServiceId && svcs[0]) setBookServiceId(svcs[0].id);
      if (!bookStaffId && docs[0]) setBookStaffId(docs[0].id);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load appointments.");
    }
  }

  useEffect(() => {
    void loadAll();
  }, [filterStaff, filterStatus]);

  async function loadAvailableSlots() {
    setError(null);
    try {
      const found = await clinicApi.checkAvailability(
        bookDate,
        bookServiceId || undefined,
        bookStaffId || undefined
      );
      setSlots(found);
      setSelectedSlot(found[0] ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to check availability.");
    }
  }

  async function handleBook() {
    if (!selectedSlot || !bookCustomerId) return;
    setError(null);
    setBanner(null);
    try {
      const created = await clinicApi.createAppointment({
        customer_id: bookCustomerId,
        staff_id: selectedSlot.staff_id,
        service_id: selectedSlot.service_id,
        start_time: selectedSlot.start_time_utc,
        notes: bookNotes.trim() || undefined,
      });
      setBanner(`Booked ${created.booking_code} for ${created.customer_name} with ${created.staff_name}. Reminder scheduled!`);
      setShowBook(false);
      setBookNotes("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Booking failed.");
    }
  }

  async function handleCancel(id: string) {
    const reason = window.prompt("Enter cancellation reason (stored in audit & owner alert):", "Patient requested cancellation");
    if (!reason || reason.trim().length < 3) return;
    try {
      await clinicApi.cancelAppointment(id, reason.trim());
      setBanner("Appointment cancelled and doctor slot freed.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to cancel.");
    }
  }

  async function handleReschedule(appt: AppointmentDTO) {
    const reason = window.prompt("Reason for rescheduling:", "Patient requested later slot");
    if (!reason || reason.trim().length < 3) return;
    const shifted = new Date(new Date(appt.start_time).getTime() + 60 * 60 * 1000).toISOString();
    try {
      await clinicApi.rescheduleAppointment(appt.id, shifted, reason.trim());
      setBanner(`Rescheduled ${appt.booking_code} +1 hour with conflict check.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reschedule conflict or error.");
    }
  }

  // Build 7-day calendar buckets starting today
  const weekDays = Array.from({ length: 7 }, (_, i) => {
    const d = new Date();
    d.setDate(d.getDate() + i);
    return d.toISOString().slice(0, 10);
  });

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Appointments &amp; Smart Booking</h1>
          <p>Real-time doctor availability, double-booking prevention, rescheduling &amp; automated reminders</p>
        </div>
        <div className="toolbar-row">
          <button type="button" className={`btn ${viewMode === "list" ? "btn-indigo" : ""}`} onClick={() => setViewMode("list")}>
            List View
          </button>
          <button type="button" className={`btn ${viewMode === "calendar" ? "btn-indigo" : ""}`} onClick={() => setViewMode("calendar")}>
            <Calendar size={14} /> 7-Day Calendar
          </button>
          <button type="button" className="btn btn-primary" onClick={() => { setShowBook((v) => !v); void loadAvailableSlots(); }}>
            <Plus size={15} /> New Appointment
          </button>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {banner && <div className="success-banner">{banner}</div>}

      {showBook && (
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
          <h3 className="card-title"><Clock size={16} /> Book Verified Slot (Double-Booking Protected)</h3>
          <div className="form-grid">
            <div className="field-group">
              <label>Patient</label>
              <select className="select" value={bookCustomerId} onChange={(e) => setBookCustomerId(e.target.value)}>
                {customers.map((c) => (
                  <option key={c.id} value={c.id}>{c.display_name ?? c.external_user_id}</option>
                ))}
              </select>
            </div>
            <div className="field-group">
              <label>Dental Service</label>
              <select className="select" value={bookServiceId} onChange={(e) => setBookServiceId(e.target.value)}>
                {services.filter((s) => s.is_active).map((s) => (
                  <option key={s.id} value={s.id}>{s.name} ({s.price_egp} EGP · {s.duration_minutes}m)</option>
                ))}
              </select>
            </div>
            <div className="field-group">
              <label>Doctor</label>
              <select className="select" value={bookStaffId} onChange={(e) => setBookStaffId(e.target.value)}>
                <option value="">Any Available Doctor</option>
                {staff.filter((d) => d.is_active).map((d) => (
                  <option key={d.id} value={d.id}>{d.name}</option>
                ))}
              </select>
            </div>
            <div className="field-group">
              <label>Date</label>
              <input type="date" className="input" value={bookDate} onChange={(e) => setBookDate(e.target.value)} />
            </div>
          </div>

          <div className="toolbar-row">
            <button type="button" className="btn btn-indigo btn-sm" onClick={() => void loadAvailableSlots()}>
              <RefreshCw size={13} /> Check Real-Time Open Slots
            </button>
            <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
              {slots.length} open slot(s) found for {bookDate} (Africa/Cairo)
            </span>
          </div>

          <div className="slot-grid">
            {slots.slice(0, 16).map((slot) => {
              const isSel = selectedSlot?.start_time_utc === slot.start_time_utc && selectedSlot?.staff_id === slot.staff_id;
              return (
                <button
                  key={`${slot.staff_id}-${slot.start_time_utc}`}
                  type="button"
                  className={`slot-chip ${isSel ? "selected" : ""}`}
                  onClick={() => setSelectedSlot(slot)}
                >
                  {slot.local_start_time} · {slot.staff_name.split(" ").slice(0, 2).join(" ")}
                </button>
              );
            })}
          </div>

          <div className="toolbar-row">
            <input
              className="input"
              style={{ flex: 1 }}
              placeholder="Optional visit notes..."
              value={bookNotes}
              onChange={(e) => setBookNotes(e.target.value)}
            />
            <button type="button" className="btn btn-primary" disabled={!selectedSlot} onClick={() => void handleBook()}>
              <Check size={15} /> Confirm Booking
            </button>
          </div>
        </div>
      )}

      <div className="toolbar-row">
        <select className="select" style={{ width: "210px" }} value={filterStaff} onChange={(e) => setFilterStaff(e.target.value)}>
          <option value="">All Doctors</option>
          {staff.map((d) => (
            <option key={d.id} value={d.id}>{d.name}</option>
          ))}
        </select>
        <select className="select" style={{ width: "170px" }} value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}>
          <option value="">All Statuses</option>
          <option value="pending">Pending</option>
          <option value="confirmed">Confirmed</option>
          <option value="completed">Completed</option>
          <option value="cancelled">Cancelled</option>
          <option value="no_show">No-show</option>
        </select>
      </div>

      {viewMode === "calendar" ? (
        <div className="calendar-grid">
          {weekDays.map((day) => {
            const dayEvents = appointments.filter((a) => a.start_time.slice(0, 10) === day && a.status !== "cancelled");
            return (
              <div className="calendar-cell" key={day}>
                <div className="calendar-cell-day">{day}</div>
                {dayEvents.map((ev) => (
                  <div className="calendar-event" key={ev.id} title={`${ev.booking_code}: ${ev.customer_name} — ${ev.service_name}`}>
                    {new Date(ev.start_time).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} {ev.customer_name}
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      ) : (
        <div className="card">
          <div className="data-table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Patient</th>
                  <th>Service</th>
                  <th>Doctor</th>
                  <th>Date &amp; Time</th>
                  <th>Price</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {appointments.map((a) => (
                  <tr key={a.id}>
                    <td><code>{a.booking_code}</code></td>
                    <td>{a.customer_name}</td>
                    <td>{a.service_name}</td>
                    <td>{a.staff_name}</td>
                    <td>{new Date(a.start_time).toLocaleString()}</td>
                    <td>{a.price_egp.toLocaleString()} EGP</td>
                    <td>
                      <span className={`pill ${a.status === "confirmed" || a.status === "completed" ? "green" : a.status === "cancelled" ? "red" : "amber"}`}>
                        {a.status}
                      </span>
                    </td>
                    <td>
                      <div className="toolbar-row">
                        {a.status === "confirmed" && (
                          <button type="button" className="btn btn-sm btn-primary" onClick={() => void clinicApi.updateAppointmentStatus(a.id, "completed").then(loadAll)}>
                            Complete
                          </button>
                        )}
                        {a.status === "pending" && (
                          <button type="button" className="btn btn-sm btn-primary" onClick={() => void clinicApi.updateAppointmentStatus(a.id, "confirmed").then(loadAll)}>
                            Confirm
                          </button>
                        )}
                        {(a.status === "pending" || a.status === "confirmed") && (
                          <>
                            <button type="button" className="btn btn-sm" onClick={() => void handleReschedule(a)}>
                              +1h Move
                            </button>
                            <button type="button" className="btn btn-sm btn-danger" onClick={() => void handleCancel(a.id)}>
                              <XCircle size={13} /> Cancel
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
