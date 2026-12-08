/** Root 12-Page Clinic Manager SaaS Dashboard with JWT Auth & Live Backend Status. */

import {
  BarChart3,
  Bell,
  Bot,
  Calendar,
  Database,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  Plug,
  Settings,
  Sparkles,
  Stethoscope,
  Users,
  Workflow,
} from "lucide-react";
import { useEffect, useState } from "react";
import { LoginScreen } from "./components/LoginScreen";
import { AIAgentPage } from "./pages/AIAgentPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { AppointmentsPage } from "./pages/AppointmentsPage";
import { CustomersCRMPage } from "./pages/CustomersCRMPage";
import { FollowUpsPage } from "./pages/FollowUpsPage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { KnowledgeBasePage } from "./pages/KnowledgeBasePage";
import { LiveConversationsPage } from "./pages/LiveConversationsPage";
import { OverviewPage } from "./pages/OverviewPage";
import { SettingsPage } from "./pages/SettingsPage";
import { StaffServicesPage } from "./pages/StaffServicesPage";
import { WorkflowsPage } from "./pages/WorkflowsPage";
import { clinicApi } from "./services/clinicApi";
import type { HealthResponseDTO } from "./types/api";
import type { UserDTO } from "./types/clinic";

type PageKey =
  | "overview"
  | "conversations"
  | "appointments"
  | "customers"
  | "staff"
  | "agent"
  | "knowledge"
  | "followups"
  | "workflows"
  | "analytics"
  | "integrations"
  | "settings";

const NAV_GROUPS: Array<{
  title: string;
  items: Array<{ key: PageKey; label: string; icon: typeof LayoutDashboard }>;
}> = [
  {
    title: "Operations",
    items: [
      { key: "overview", label: "Overview", icon: LayoutDashboard },
      { key: "conversations", label: "Live Conversations", icon: MessageSquare },
      { key: "appointments", label: "Appointments", icon: Calendar },
      { key: "customers", label: "Customers CRM", icon: Users },
    ],
  },
  {
    title: "Clinic & AI",
    items: [
      { key: "staff", label: "Doctors & Services", icon: Stethoscope },
      { key: "agent", label: "AI Agent (16 Tools)", icon: Bot },
      { key: "knowledge", label: "Knowledge Base", icon: Database },
      { key: "followups", label: "Follow-ups & Reviews", icon: Bell },
    ],
  },
  {
    title: "Automation & Admin",
    items: [
      { key: "workflows", label: "n8n Workflows (16)", icon: Workflow },
      { key: "analytics", label: "Analytics", icon: BarChart3 },
      { key: "integrations", label: "Integrations", icon: Plug },
      { key: "settings", label: "Settings & RBAC", icon: Settings },
    ],
  },
];

export function App() {
  const [user, setUser] = useState<UserDTO | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [activePage, setActivePage] = useState<PageKey>("overview");
  const [health, setHealth] = useState<HealthResponseDTO | null>(null);
  const [unreadCount, setUnreadCount] = useState(0);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  useEffect(() => {
    const token = clinicApi.getToken();
    if (!token) {
      setAuthChecked(true);
      return;
    }
    void clinicApi
      .getMe()
      .then((me) => setUser(me))
      .catch(() => clinicApi.setToken(null))
      .finally(() => setAuthChecked(true));
  }, []);

  useEffect(() => {
    if (!user) return;
    void clinicApi.getReadiness().then(setHealth).catch(() => setHealth(null));
    void clinicApi
      .listNotifications()
      .then((notes) => setUnreadCount(notes.filter((n) => !n.is_read).length))
      .catch(() => setUnreadCount(0));
  }, [user, activePage]);

  function handleLogout() {
    clinicApi.setToken(null);
    setUser(null);
  }

  function navigateTo(page: string) {
    setActivePage(page as PageKey);
    setSidebarOpen(false);
  }

  if (!authChecked) {
    return <div className="login-backdrop"><p className="muted-empty">Verifying clinic session...</p></div>;
  }

  if (!user) {
    return <LoginScreen onAuthenticated={setUser} />;
  }

  return (
    <div className="clinic-layout">
      <aside className={`clinic-sidebar ${sidebarOpen ? "open" : ""}`}>
        <div className="sidebar-brand">
          <div className="sidebar-logo">
            <Sparkles size={19} />
          </div>
          <div>
            <h2>OmniClinic AI</h2>
            <span>NileSmile Dental Clinic</span>
          </div>
        </div>

        {NAV_GROUPS.map((group) => (
          <div key={group.title}>
            <div className="sidebar-group-label">{group.title}</div>
            <nav className="sidebar-nav" aria-label={group.title}>
              {group.items.map((item) => {
                const Icon = item.icon;
                return (
                  <button
                    key={item.key}
                    type="button"
                    className={`nav-item ${activePage === item.key ? "active" : ""}`}
                    onClick={() => navigateTo(item.key)}
                  >
                    <Icon size={16} />
                    <span>{item.label}</span>
                    {item.key === "overview" && unreadCount > 0 && (
                      <span className="nav-badge">{unreadCount}</span>
                    )}
                  </button>
                );
              })}
            </nav>
          </div>
        ))}
      </aside>

      <div className="clinic-main-column">
        <header className="clinic-topbar">
          <div className="toolbar-row">
            <button
              type="button"
              className="btn btn-sm mobile-menu-btn"
              onClick={() => setSidebarOpen((v) => !v)}
            >
              <Menu size={16} /> Menu
            </button>
            <div className="status-strip" aria-label="Live backend services">
              {health ? (
                health.components.map((comp) => (
                  <span className="status-pill" key={comp.name}>
                    <span className={`pulse-dot ${comp.healthy ? "" : "off"}`} />
                    {comp.name === "database" && "PostgreSQL pgvector"}
                    {comp.name === "redis" && "Redis"}
                    {comp.name === "llm_provider" &&
                      (comp.detail.includes("gemini") ? "Gemini AI Live" : "Offline Mock AI")}
                  </span>
                ))
              ) : (
                <span className="status-pill"><span className="pulse-dot off" /> Connecting...</span>
              )}
            </div>
          </div>

          <div className="toolbar-row">
            <span className="status-pill">
              <strong>{user.full_name}</strong> · <span style={{ textTransform: "capitalize" }}>{user.role}</span>
            </span>
            <button type="button" className="btn btn-sm" onClick={handleLogout}>
              <LogOut size={14} /> Sign Out
            </button>
          </div>
        </header>

        <main className="clinic-content">
          {activePage === "overview" && <OverviewPage onNavigate={navigateTo} />}
          {activePage === "conversations" && <LiveConversationsPage currentUserName={user.full_name} />}
          {activePage === "appointments" && <AppointmentsPage />}
          {activePage === "customers" && <CustomersCRMPage />}
          {activePage === "staff" && <StaffServicesPage />}
          {activePage === "agent" && <AIAgentPage />}
          {activePage === "knowledge" && <KnowledgeBasePage />}
          {activePage === "followups" && <FollowUpsPage />}
          {activePage === "workflows" && <WorkflowsPage />}
          {activePage === "analytics" && <AnalyticsPage />}
          {activePage === "integrations" && <IntegrationsPage />}
          {activePage === "settings" && <SettingsPage />}
        </main>
      </div>
    </div>
  );
}
