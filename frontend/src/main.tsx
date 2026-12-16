import { createElement, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { api, clinicUrl, rows } from "./api";
import type { RecordData, User } from "./api";
import { Action, idOf, labelOf, PortalPanel, useLoad } from "./components";
import { Encounters, EmptyWorkflow, Intake, PatientPortal, Patients, PublicSite, Telemed, Triage } from "./care";
import { Appointments, Billing, Lab, Pharmacy, Settings } from "./operations";
import "./style.css";

const links: Record<string, [string, string][]> = {
  Patient: [["Patient dashboard", "/patient/dashboard"], ["Telemedicine", "/telemedicine"], ["My invoices", "/billing"]],
  Receptionist: [["Patients", "/clinic/patients"], ["New patient intake", "/clinic/intake"], ["Appointments", "/clinic/appointments"], ["Pending recalls", "/clinic/pending-recalls"], ["Referrals", "/clinic/referrals"], ["Billing", "/billing"], ["Clinic settings", "/admin/settings"]],
  Nurse: [["Triage", "/triage"], ["Telemedicine", "/telemedicine"], ["Pharmacy", "/pharmacy"]],
  Doctor: [["Encounters", "/doctor/encounters"], ["Telemedicine", "/doctor/telemed"], ["Pharmacy", "/pharmacy"], ["Referrals", "/clinic/referrals"], ["Clinic settings", "/admin/settings"]],
  LabTech: [["Laboratory", "/lab"]],
  Pharmacist: [["Pharmacy", "/pharmacy"]],
  ClinicAdmin: [["Clinic settings", "/admin/settings"], ["Billing", "/billing"], ["Patients", "/clinic/patients"], ["Pharmacy", "/pharmacy"]],
};
links.Specialist = links.Doctor.filter(([, href]) => href !== "/doctor/telemed" && href !== "/pharmacy");

function currentPath() { return window.location.pathname.replace(/\/$/, "") || "/"; }
function landing(user: User) { return links[user.role]?.[0][1] ?? "/"; }
function Login({ callback }: { callback: boolean }) {
  const [error, setError] = useState("");
  const [otp, setOtp] = useState(false);
  const [pending, setPending] = useState(false);
  useEffect(() => {
    if (!callback) return;
    const code = new URLSearchParams(window.location.search).get("code");
    if (!code) { setError("The sign-in callback is missing its authorization code."); return; }
    api<{user: User}>("/auth/sso-exchange", "POST", { code }).then(result => window.location.replace(landing(result.user)), e => setError(e.message));
  }, [callback]);
  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true); setError("");
    try {
      const body = Object.fromEntries(new FormData(event.currentTarget));
      const result = await api<{ user?: User; otp_required?: boolean }>("/auth/login", "POST", body);
      if (result.otp_required) { setOtp(true); return; }
      if (!result.user) throw new Error("Sign-in did not return a user.");
      window.location.assign(landing(result.user));
    } catch (e) { setError((e as Error).message); } finally { setPending(false); }
  }
  return <section className="login narrow"><h1>{callback ? "Completing sign-in" : "Sign in to MedFlow"}</h1>
    {error && <p role="alert">{error}</p>}
    {callback ? <a href="/login">Return to sign in</a> : <><form className="entry" onSubmit={login}>
      <label htmlFor="login-email">Email<input id="login-email" name="email" type="email" autoComplete="username" required /></label>
      <label htmlFor="login-password">Password<input id="login-password" name="password" type="password" autoComplete="current-password" required /></label>
      {otp && <label>Authenticator code<input name="otp" inputMode="numeric" autoComplete="one-time-code" required /></label>}
      <button type="submit" disabled={pending}>Sign in</button></form>
      <a className="button secondary" href={clinicUrl("/sso/authorize", { redirect_uri: clinicUrl("/sso-callback") }, 5002)}>Continue with MedFlow SSO</a></>}
  </section>;
}

const alertRoles = ["Nurse", "Doctor", "LabTech", "Pharmacist", "ClinicAdmin"];

function NotificationBell({ user }: { user: User }) {
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const hasAlerts = alertRoles.includes(user.role);
  const alerts = useLoad(open && hasAlerts ? "/clinical-alerts" : undefined);
  useEffect(() => {
    let cursor = 0;
    let active = true;
    async function poll() {
      try {
        const value = await api<RecordData>(`/notifications/poll?cursor=${cursor}`);
        if (!active) return;
        cursor = Number(value.next_cursor ?? value.cursor ?? cursor);
        setUnread(Number(value.unread ?? rows(value.items).length));
      } catch {}
    }
    void poll();
    const timer = window.setInterval(poll, 8000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);
  return <><button onClick={() => setOpen(true)} aria-label="Notifications">Notifications{unread > 0 ? ` (${unread})` : ""}</button>
    {open && <PortalPanel title="Clinical alerts" drawer close={() => setOpen(false)}>
      {alerts.error && <p role="alert">{alerts.error}</p>}
      {!hasAlerts || (alerts.data !== undefined && rows(alerts.data).length === 0) ? <p className="empty">No alerts to display.</p> :
      rows(alerts.data).map(r => <article key={idOf(r)}><h3>{labelOf(r)}</h3><p>{String(r.message ?? r.description ?? "")}</p>
        {["Nurse", "Doctor", "ClinicAdmin"].includes(user.role) && <Action label="Acknowledge" call={() => api(`/clinical-alerts/${idOf(r)}/ack`, "POST", {})} done={alerts.reload} />}</article>)}
    </PortalPanel>}</>;
}

function Workspace({ user, path }: { user: User; path: string }) {
  const admin = user.role === "ClinicAdmin";
  const doctor = ["Doctor", "Specialist"].includes(user.role);
  const destinations = links[user.role] ?? [];
  const encounter = path.match(/^\/doctor\/encounters\/(\d+)$/);
  if (path === "/patient/dashboard" && user.role === "Patient") return <PatientPortal user={user} />;
  if (path === "/clinic/patients" && (admin || user.role === "Receptionist")) return <Patients />;
  if (path === "/clinic/intake" && user.role === "Receptionist") return <Intake />;
  if (path === "/clinic/appointments" && user.role === "Receptionist") return <Appointments />;
  if (path === "/clinic/pending-recalls" && user.role === "Receptionist") return <EmptyWorkflow referral={false} />;
  if (path === "/clinic/referrals" && (doctor || user.role === "Receptionist")) return <EmptyWorkflow referral />;
  if (path === "/triage" && user.role === "Nurse") return <Triage />;
  if ((path === "/doctor/encounters" || encounter) && doctor) return <Encounters id={encounter ? Number(encounter[1]) : undefined} />;
  if (path === "/doctor/telemed" && user.role === "Doctor") return <Telemed patient={false} />;
  if (path === "/telemedicine" && ["Patient", "Nurse", "Doctor"].includes(user.role)) return <Telemed patient={user.role === "Patient"} />;
  if (path === "/lab" && user.role === "LabTech") return <Lab />;
  if (path === "/pharmacy" && ["ClinicAdmin", "Doctor", "Nurse", "Pharmacist"].includes(user.role)) return <Pharmacy user={user} />;
  if (path === "/billing" && ["ClinicAdmin", "Receptionist", "Patient"].includes(user.role)) return <Billing user={user} />;
  if (path === "/admin/settings" && (admin || doctor || user.role === "Receptionist")) return <Settings admin={admin} receptionist={user.role === "Receptionist"} />;
  return <><h1>Clinic workspace</h1><section>{destinations.map(([label, href]) => <p key={href}><a href={href}>{label}</a></p>)}</section></>;
}

function App() {
  const [path, setPath] = useState(currentPath);
  useEffect(() => {
    function synchronize() { setPath(currentPath()); }
    function navigate(e: MouseEvent) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const link = (e.target as HTMLElement).closest("a");
      if (!link || link.target || link.hasAttribute("download") || link.origin !== window.location.origin || link.pathname.startsWith("/api/") || link.hash) return;
      e.preventDefault();
      window.history.pushState({}, "", link.href);
      synchronize();
      window.scrollTo(0, 0);
    }
    window.addEventListener("popstate", synchronize);
    document.addEventListener("click", navigate);
    return () => { window.removeEventListener("popstate", synchronize); document.removeEventListener("click", navigate); };
  }, []);
  const auth = useLoad(path === "/sso-callback" || path === "/login" ? undefined : "/auth/me");
  const user = (auth.data as { user?: User } | undefined)?.user;
  const publicPage = path === "/";
  const loginPage = path === "/login" || path === "/sso-callback";
  const pending = !loginPage && !publicPage && !user && !auth.error;
  useEffect(() => {
    if (!publicPage && !loginPage && auth.error) window.location.replace("/login");
  }, [auth.error, loginPage, publicPage]);
  return <><header className="topbar"><a className="brand" href="/"><span aria-hidden="true">✚</span> MedFlow Clinic</a>
    {user ? <div className="account">{createElement("clinic-quick-bar")}<NotificationBell user={user} /><span>Signed in as {user.display_name} ({user.role})</span>
    <Action label="Sign out" call={() => api("/auth/logout", "POST", {})} done={() => window.location.assign("/")} /></div> : !loginPage && <a href="/login">Sign in</a>}</header>
    <div className={user ? "shell" : "public-shell"}>{user && <aside><nav aria-label="Workspace navigation">
      {(links[user.role] ?? []).map(([label, href]) => <a href={href} key={href} aria-current={path === href ? "page" : undefined}>{label}</a>)}
    </nav></aside>}<main id="main-content">{loginPage ? <Login callback={path === "/sso-callback"} /> : user ? <Workspace key={path} user={user} path={path} /> :
      publicPage ? <PublicSite /> : pending ? <p>Loading workspace…</p> : <p><a href="/login">Sign in to open the workspace</a></p>}</main></div></>;
}

const root = document.getElementById("root");
if (root) createRoot(root).render(<App />);

