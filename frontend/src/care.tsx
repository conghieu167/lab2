import { useEffect, useRef, useState } from "react";
import { api, clinicUrl, graph, rows } from "./api";
import type { RecordData, User } from "./api";
import { Action, ComboBox, EntryForm, idOf, labelOf, PortalPanel, Result, useLoad } from "./components";
import type { Field } from "./components";

export function ListBlock({ title, path }: { title: string; path: string }) {
  const {data, error} = useLoad(path);
  return <section><h2>{title}</h2>{error ? <p role="alert">{error}</p> : data === undefined ? <p>Loading…</p> : <Result data={data} />}</section>;
}

export function PublicSite() {
  const doctors = useLoad("/public/doctors");
  const articles = useLoad("/public/articles");
  return <><section className="hero"><p className="eyebrow">MedFlow Clinic</p><h1>Your care, connected.</h1><p>Find a care team, explore health information, or sign in for your visit.</p><a className="button" href="/login">Sign in</a></section>
    <div className="grid"><ListBlock title="Clinic locations" path="/public/branches" /><ListBlock title="Departments" path="/public/departments" />
    <section><h2>Care team</h2>{rows(doctors.data).map(row => <Action key={idOf(row)} label={labelOf(row)} call={() => api(`/public/doctors/${row.slug}`)} />)}</section>
    <section><h2>Health articles</h2>{rows(articles.data).map(row => <Action key={idOf(row)} label={labelOf(row)} call={() => api(`/public/articles/${row.slug}`)} />)}</section>
    <ListBlock title="Available appointments" path="/public/slots" />
    <section><h2>Request a booking</h2><EntryForm label="Request appointment" fields={[["full_name","Full name"], ["email","Email","email"], ["requested_at","Requested appointment time","datetime-local"],["reason","Reason"]]} submit={body => api("/public/booking-requests", "POST", body)} /></section></div></>;
}

export function PatientPortal({ user }: { user: User }) {
  const appointments = useLoad("/patient/me/appointments");
  const allergies = useLoad("/patient/me/allergies");
  const patientId = user.patient_id ?? user.id;
  const summary = useLoad("/patient/me/summary");
  const summaryData = summary.data as RecordData | undefined;
  const edit = (label: string, path: string, fields: Field[], method = "POST", done?: () => void) => <EntryForm label={label} fields={fields} submit={body => api(path, method, body)} done={done} />;
  return <><h1>Patient dashboard</h1><div className="grid">
    <section><h2>My profile</h2>{summary.error && <p role="alert">{summary.error}</p>}<Result data={summaryData?.patient} /></section>
    <section><h2>My health records</h2>
      <Action label="View medical records" call={() => api(`/patients/${patientId}/records`)} />
      <Action label="View my prescriptions" call={() => api(`/patients/${patientId}/prescriptions`)} />
      <Action label="View insurance claim" call={() => api(`/insurance-claims/${summaryData?.claim_id ?? 6000 + patientId}`)} />
      {Boolean(summaryData?.report_id) && <a href={clinicUrl(`/api/v2/lab-orders/${summaryData?.report_id}/report.pdf`)} target="_blank" rel="noreferrer">Download lab report (PDF)</a>}
    </section>
    <section><h2>My appointments</h2>{rows(appointments.data).map(row => <article key={idOf(row)}><p>{String(row.scheduled_at ?? row.appointment_date ?? labelOf(row))} · {String(row.status ?? "")}</p><Action label="Cancel appointment" call={() => api(`/patient/me/appointments/${idOf(row)}/cancel`, "POST", {})} done={appointments.reload} />
      {row.mode === "telemed" && <a href={`/telemedicine?appointment=${idOf(row)}`}>Open telemedicine consultation</a>}</article>)}
    {edit("Book appointment", "/patient/me/appointments", [["doctor_id","Doctor ID","number"],["scheduled_at","Appointment time","datetime-local"],"reason"], "POST", appointments.reload)}</section>
    <section><h2>Allergies</h2><Result data={allergies.data} />{edit("Add allergy", "/patient/me/allergies", ["allergen","severity","reaction"], "POST", allergies.reload)}</section>
    <section><h2>Contact details</h2>{edit("Update contact details", "/patient/me/profile", [["phone","Phone","tel"],"address"], "PATCH")}</section>
    <section><h2>Consent preferences</h2><Action label="Accept telemedicine consent" call={() => api("/patient/me/consents", "PUT", { telemedicine: true })} /></section></div></>;
}

export function Patients() {
  const [page, setPage] = useState(1);
  const [branch, setBranch] = useState("");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<number>();
  const query = new URLSearchParams({ page: String(page), page_size: "10", limit: "10", q });
  if (branch) { query.set("branch_id", branch); query.set("branch", branch); }
  const list = useLoad(`/patients?${query}`);
  const branches = useLoad("/public/branches");
  const detail = useLoad(selected ? `/patients/${selected}` : undefined);
  const patients = rows(list.data);
  const visible = patients.length > 10 ? patients.slice((page - 1) * 10, page * 10) : patients;
  const total = Number((list.data as RecordData)?.total ?? patients.length);
  const more = total > page * 10 || (patients.length === 10 && !("total" in (Object(list.data))));
  return <><h1>Patients</h1><section><div className="toolbar"><label>Search patients<input type="search" value={q} onChange={e => { setQ(e.target.value); setPage(1); }} /></label>
    <label>Branch<select value={branch} onChange={e => { setBranch(e.target.value); setPage(1); }}><option value="">All branches</option>{rows(branches.data).map(r => <option key={idOf(r)} value={String(r.id)}>{labelOf(r)}</option>)}</select></label>
    <a href="/clinic/intake" className="button">New patient</a></div>
    {list.error && <p role="alert">{list.error}</p>}<table><thead><tr><th scope="col">Medical record</th><th scope="col">Patient</th><th scope="col">Date of birth</th><th scope="col">Branch</th></tr></thead>
    <tbody>{visible.map(r => <tr key={idOf(r)}><td>{String(r.mrn ?? r.code)}</td><td><button onClick={() => setSelected(idOf(r))}>{labelOf(r)}</button></td><td>{String(r.date_of_birth ?? r.dob ?? "—")}</td><td>{String(r.branch_name ?? r.branch_id ?? "—")}</td></tr>)}</tbody></table>
    {!visible.length && list.data !== undefined && <p className="empty">No matching patients.</p>}
    <div className="toolbar"><button disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page}</span><button disabled={!more} onClick={() => setPage(page + 1)}>Next</button></div></section>
    {selected && <PortalPanel title="Patient details" close={() => setSelected(undefined)}><Result data={detail.data} /><EntryForm label="Save contact details" fields={["phone", "address"]} submit={body => api(`/patients/${selected}`, "PATCH", body)} done={detail.reload} /></PortalPanel>}</>;
}

export function Intake() {
  const [step, setStep] = useState(0);
  const [values, setValues] = useState<RecordData>({});
  const [error, setError] = useState("");
  const [complete, setComplete] = useState(false);
  const [pending, setPending] = useState(false);
  const steps = ["Demographics", "Insurance", "Review & Submit"];
  return <><h1>New patient intake</h1><section className="narrow"><ol className="steps">{steps.map((title, i) => <li key={title} aria-current={i === step ? "step" : undefined}>{title}</li>)}</ol>
    {complete ? <p role="status">Patient registered. <a href="/clinic/patients">View patients</a></p> : <form className="entry" key={step} onSubmit={async e => {
      e.preventDefault(); setError("");
      const data = { ...values, ...Object.fromEntries(new FormData(e.currentTarget)) };
      setValues(data);
      if (step < 2) { setStep(step + 1); return; }
      setPending(true);
      try { await api("/patients", "POST", { ...data, dob: data.date_of_birth, insurance: [data.insurance_provider, data.policy_number].filter(Boolean).join(" · "), branch_id: Number(data.branch_id) }); setComplete(true); }
      catch (e) { setError((e as Error).message); } finally { setPending(false); }
    }}>
      {step === 0 && <><label>Full name<input name="full_name" defaultValue={String(values.full_name ?? "")} required /></label>
      <label>Date of birth<input name="date_of_birth" type="date" defaultValue={String(values.date_of_birth ?? "")} required /></label>
      <label>Branch<select name="branch_id" defaultValue={String(values.branch_id ?? "1")}><option value="1">Downtown</option><option value="2">Westside</option></select></label></>}
      {step === 1 && <><label>Insurance provider<input name="insurance_provider" defaultValue={String(values.insurance_provider ?? "")} /></label>
      <label>Policy number<input name="policy_number" defaultValue={String(values.policy_number ?? "")} /></label></>}
      {step === 2 && <Result data={values} />}
      {error && <p role="alert">{error}</p>}<div className="toolbar">{step > 0 && <button type="button" onClick={() => setStep(step - 1)}>Back</button>}
      <button type="submit" disabled={pending}>{step < 2 ? "Continue" : "Register patient"}</button></div></form>}</section></>;
}

export function EmptyWorkflow({ referral }: { referral: boolean }) {
  const path = referral ? "/referrals" : "/recalls";
  const state = useLoad(path);
  const title = referral ? "Referrals" : "Pending recalls";
  return <><h1>{title}</h1><section>{state.error ? <p role="alert">{state.error}</p> : state.data === undefined ? <p>Loading…</p> : !rows(state.data).length ? <p className="empty">No {referral ? "referrals" : "pending recalls"} yet.</p> : <Result data={state.data} />}
    {<EntryForm label={referral ? "Create referral" : "Create recall"} fields={[[ "patient_id", "Patient ID", "number"], ["reason","Reason"], referral ? ["specialty","Specialty"] : ["due_date","Due date","date"]]} submit={data => api(path, "POST", data)} done={state.reload} />}</section></>;
}

export function Triage() {
  const queue = useLoad("/triage/queue");
  const [live, setLive] = useState("Connecting");
  const [id, setId] = useState(1);
  useEffect(() => {
    const stream = new EventSource(clinicUrl("/api/v2/stream/triage-queue"), { withCredentials: true });
    stream.onopen = () => setLive("Live");
    stream.onerror = () => setLive("Reconnecting");
    stream.addEventListener("queue", () => queue.reload());
    return () => stream.close();
  }, []);
  return <><h1>Triage queue</h1><section><p role="status"><span className="dot" /> {live}</p>
    {queue.error && <p role="alert">{queue.error}</p>}
    {rows(queue.data).map(r => <button key={idOf(r)} onClick={() => setId(Number(r.encounter_id ?? r.id))}>{labelOf(r)}</button>)}
    <label>Encounter ID<input type="number" min={1} value={id} onChange={e => setId(Number(e.target.value))} /></label></section>
    <div className="grid"><ListBlock title="Recent vitals" path={`/encounters/${id}/vitals`} />
    <section><h2>Record vitals</h2><EntryForm label="Save vitals" fields={[[ "pulse", "Heart rate", "number"], ["systolic","Systolic pressure","number"], ["diastolic","Diastolic pressure","number"]]} submit={body => api(`/encounters/${id}/vitals`, "POST", body)} /></section>
    <section><h2>Immunizations</h2><EntryForm label="Record immunization" fields={[[ "patient_id", "Patient ID", "number"], ["vaccine","Vaccine"], ["administered_at","Administered at","datetime-local"]]} submit={({patient_id, ...body}) => api(`/patients/${patient_id}/immunizations`, "POST", body)} /><Action label="View immunizations" call={() => api(`/patients/${id}/immunizations`)} /></section></div></>;
}

export function Encounters({ id }: { id?: number }) {
  const state = useLoad(id ? `/encounters/${id}` : "/encounters");
  const imaging = useLoad(id ? "/imaging/studies" : undefined);
  const editor = useRef<HTMLDivElement>(null);
  const [patient, setPatient] = useState(1);
  const [modal, setModal] = useState("");
  const [tab, setTab] = useState("Schedule");
  const [frame, setFrame] = useState<number>();
  const [viewerStatus, setViewerStatus] = useState("");
  useEffect(() => {
    function receive(e: MessageEvent) {
      if (e.origin === new URL(clinicUrl("/", {}, 5002)).origin && e.source === document.querySelector("iframe")?.contentWindow) setViewerStatus("Imaging viewer connected");
    }
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, []);
  useEffect(() => {
    const row = state.data as RecordData | undefined;
    if (id && row?.patient_id) setPatient(Number(row.patient_id));
    if (id && typeof row?.soap === "string" && editor.current) editor.current.innerText = row.soap;
  }, [state.data, id]);
  if (!id) return <><h1>Encounters</h1><section>{state.error && <p role="alert">{state.error}</p>}{rows(state.data).map(r => <article key={idOf(r)}><a href={`/doctor/encounters/${idOf(r)}`}>Encounter {idOf(r)} · {String(r.status ?? labelOf(r))}</a></article>)}</section></>;
  return <><h1>Encounter {id}</h1><div className="grid"><section><h2>SOAP note</h2>
    <ComboBox label="Patient lookup" path="/patients" onChoose={r => setPatient(idOf(r))} />
    <ComboBox label="ICD-10 diagnosis" path="/catalog/icd10" onChoose={r => { if (editor.current) editor.current.innerText += `\nDiagnosis: ${r.code ?? labelOf(r)}`; }} />
    <div className="soap" ref={editor} contentEditable role="textbox" aria-label="SOAP note" aria-multiline="true" suppressContentEditableWarning />
    <Action label="Save SOAP note" call={() => api(`/encounters/${id}/soap`, "PUT", { soap: editor.current?.innerText ?? "", note: editor.current?.innerText ?? "" })} />
    <Action label="Sign & Close Encounter" call={() => api(`/encounters/${id}/sign-close`, "POST", {})} />
    <a href={clinicUrl(`/api/v2/encounters/${id}/certificate.pdf`)} target="_blank" rel="noreferrer">Download Certificate</a></section>
    <section><h2>Care actions</h2><button onClick={() => setModal("Clinical workspace")}>Clinical workspace</button>
    <EntryForm label="Order Lab" fields={[["test_code", "Lab test code"]]} submit={body => api("/lab-orders", "POST", { ...body, patient_id: patient, encounter_id: id })} />
    <EntryForm label="Prescribe" fields={[[ "drug_id", "Drug ID", "number"], ["dosage","Dosage"], ["quantity","Quantity","number"]]} submit={body => api("/prescriptions", "POST", { ...body, patient_id: patient, encounter_id: id })} />
    <EntryForm label="Create Clinical Task" fields={["title"]} submit={body => graph("CreateClinicalTask", { input: { ...body, patient_id: patient, encounter_id: id } })} /></section>
    <section><h2>Imaging studies</h2>{rows(imaging.data).map(r => <button key={idOf(r)} onClick={() => setFrame(idOf(r))}>{labelOf(r)}</button>)}
    {frame && <><iframe title="DICOM imaging viewer" src={clinicUrl(`/viewer/dicom/${frame}`, {}, 5002)} /><p role="status">{viewerStatus}</p></>}</section></div>
    {modal && <PortalPanel title={modal} close={() => setModal("")}>
      <div role="tablist" aria-label="Clinical workspace">{["Schedule", "Patient chart", "Task management"].map(t => <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}>{t}</button>)}</div>
      <div role="tabpanel" aria-label={tab}>{tab === "Schedule" ? <Action label="View doctor schedule" call={() => graph("GetDoctorSchedule", { doctorId: 1 })} /> : tab === "Patient chart" ? <>
        <Action label="Open patient chart" call={() => graph("GetPatientChart", { patientId: patient })} />
        <Action label="Load charts in batch" call={() => graph("BatchChartLookup", { patientId: patient })} /></> :
        <EntryForm label="Remove clinical task" fields={[[ "taskId", "Task ID", "number"]]} submit={body => graph("DeleteClinicalTask", body)} />}</div></PortalPanel>}
  </>;
}

export function Telemed({ patient }: { patient: boolean }) {
  const ownAppointments = useLoad(patient ? "/patient/me/appointments" : undefined);
  const virtualAppointments = rows(ownAppointments.data).filter(row => row.mode === "telemed" && row.room_id);
  const initialAppointment = new URLSearchParams(window.location.search).get("appointment");
  const [appointment, setAppointment] = useState(initialAppointment ?? (patient ? "" : "1001"));
  const selected = appointment || String(virtualAppointments[0]?.id ?? "");
  const [status, setStatus] = useState("Disconnected");
  const [messages, setMessages] = useState<string[]>([]);
  const [connecting, setConnecting] = useState(false);
  const socket = useRef<WebSocket>(null);
  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; socket.current?.close(); };
  }, []);

  async function connect() {
    const appointmentId = Number(selected);
    if (!Number.isSafeInteger(appointmentId) || appointmentId <= 0) return;
    setConnecting(true);
    setStatus("Connecting");
    const previous = socket.current;
    socket.current = null;
    previous?.close();
    setMessages([]);
    try {
      const result = await api<{ room_id: string; token: string }>(`/telemed/${appointmentId}/token`, "POST", {});
      if (!active.current) return;
      const url = new URL(clinicUrl(`/ws/consult/${encodeURIComponent(result.room_id)}`));
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      url.searchParams.set("token", result.token);
      const ws = new WebSocket(url);
      socket.current = ws;
      ws.onopen = () => {
        if (socket.current !== ws) return;
        setStatus("Connected");
        setConnecting(false);
      };
      ws.onclose = () => {
        if (socket.current !== ws) return;
        setStatus(previous => previous === "Connection failed" ? previous : "Disconnected");
        setConnecting(false);
      };
      ws.onerror = () => {
        if (socket.current !== ws) return;
        setStatus("Connection failed");
        setConnecting(false);
      };
      ws.onmessage = e => {
        if (socket.current !== ws) return;
        const data = JSON.parse(String(e.data)) as { sender: string; message: string };
        setMessages(items => [...items, `${data.sender}: ${data.message}`]);
      };
    } catch (e) {
      if (!active.current) return;
      setStatus((e as Error).message);
      setConnecting(false);
    }
  }
  return <><h1>Telemedicine</h1><section>
    {patient ? <label>Telemedicine appointment<select value={selected} onChange={e => setAppointment(e.target.value)} disabled={connecting}>
      {!virtualAppointments.length && <option value="">No telemedicine appointments</option>}
      {virtualAppointments.map(row => <option key={idOf(row)} value={idOf(row)}>{String(row.code ?? idOf(row))} · {String(row.scheduled_at ?? "")}</option>)}
    </select></label> : <label>Appointment ID<input type="number" min={1} step={1} value={appointment} onChange={e => setAppointment(e.target.value)} disabled={connecting} /></label>}
    {ownAppointments.error && <p role="alert">{ownAppointments.error}</p>}
    <button onClick={() => void connect()} disabled={connecting || !selected || (patient && !virtualAppointments.some(row => idOf(row) === Number(selected)))}>Join consultation</button>
    <p role="status">{status}</p><ul aria-live="polite">{messages.map((m, i) => <li key={i}>{m}</li>)}</ul>
    <form className="entry" onSubmit={e => {
      e.preventDefault();
      const form = e.currentTarget;
      const message = String(new FormData(form).get("message")).trim();
      if (message && socket.current?.readyState === WebSocket.OPEN) { socket.current.send(message); form.reset(); }
    }}>
      <label>Message<input name="message" required /></label><button disabled={status !== "Connected"}>Send</button></form></section></>;
}
