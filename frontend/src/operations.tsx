import { useState } from "react";
import { api, clinicUrl, graph, interactionPayload, rows } from "./api";
import type { RecordData, User } from "./api";
import { Action, EntryForm, idOf, labelOf, PortalPanel, Result, useLoad } from "./components";
import type { Field } from "./components";
import { ListBlock } from "./care";

function Mutation({ label, path, method = "POST", fields, reload }: { label: string; path: string; method?: string; fields: Field[]; reload?: () => void }) {
  return <EntryForm label={label} fields={fields} submit={data => api(path, method, data)} done={reload} />;
}

export function Lab() {
  const orders = useLoad("/lab-orders");
  const [order, setOrder] = useState<number>();
  return <><h1>Laboratory</h1><div className="grid">
    <section><h2>Test orders</h2>{rows(orders.data).map(r => <button key={idOf(r)} onClick={() => setOrder(idOf(r))}>Order {idOf(r)} · {String(r.status ?? "")}</button>)}</section>
    <ListBlock title="Test catalog" path="/lab-tests/catalog" /><ListBlock title="Analyzer status" path="/lab/analyzer-status" /></div>
    {order && <PortalPanel title={`Lab order ${order}`} close={() => setOrder(undefined)}>
      <Action label="Mark specimen collected" call={() => api(`/lab-orders/${order}/collect`, "PATCH", {})} done={orders.reload} />
      <Mutation label="Save results" path={`/lab-orders/${order}/results`} fields={["result","units"]} reload={orders.reload} />
      <Action label="Sign report" call={() => api(`/lab-orders/${order}/sign-report`, "POST", {})} done={orders.reload} />
      <a href={clinicUrl(`/api/v2/lab-orders/${order}/raw-export`)} target="_blank" rel="noreferrer">Download raw export</a>
    </PortalPanel>}</>;
}

function InteractionCheck({ medications }: { medications: ReturnType<typeof rows> }) {
  const [result, setResult] = useState<{ warnings: string[] }>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  return <section><h2>Medication interactions</h2>
    <form className="entry" onSubmit={async event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      setPending(true);
      setError("");
      setResult(undefined);
      try {
        const payload = interactionPayload(form.get("patient_id"), form.getAll("drug_ids"));
        setResult(await api<{ warnings: string[] }>("/prescriptions/check-interactions", "POST", payload));
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setPending(false);
      }
    }}>
      <label>Patient ID<input name="patient_id" type="number" min={1} step={1} required /></label>
      <label>Medications<select name="drug_ids" multiple size={6} required>
        {medications.map(drug => <option key={idOf(drug)} value={idOf(drug)}>{labelOf(drug)} · {String(drug.strength ?? "")}</option>)}
      </select></label>
      <button type="submit" disabled={pending || !medications.length}>Check interactions</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {result && <div aria-live="polite">{result.warnings.length
      ? <ul>{result.warnings.map(warning => <li key={warning}>{warning}</li>)}</ul>
      : <p>No interactions found for the selected medications.</p>}</div>}
  </section>;
}

export function Pharmacy({ user }: { user: User }) {
  const drugs = useLoad("/formulary");
  const prescriptions = useLoad(user.role === "Pharmacist" ? "/prescriptions" : undefined);
  const [drug, setDrug] = useState<number>();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const selected = rows(drugs.data).find(r => idOf(r) === drug);
  const pharmacist = user.role === "Pharmacist";
  return <><h1>Pharmacy</h1><div className="grid">
    <section><h2>Formulary</h2><ul className="records">{rows(drugs.data).map(r => <li key={idOf(r)}><button onClick={() => { setDrug(idOf(r)); setConfirmDelete(false); }}>{labelOf(r)}</button></li>)}</ul></section>
    {pharmacist && <><section><h2>Add drug</h2><Mutation label="Add Drug" path="/formulary" fields={[["sku","SKU"], ["generic_name","Generic name"], ["strength","Strength"], ["stock","Stock","number"]]} reload={drugs.reload} /></section>
      <section><h2>Prescriptions</h2>{rows(prescriptions.data).map(r => <article key={idOf(r)}><p>Prescription {idOf(r)} · {String(r.status ?? "")}</p>
      <Action label="Dispense" call={() => api(`/prescriptions/${idOf(r)}/dispense`, "POST", {})} done={prescriptions.reload} /></article>)}</section></>}
    <InteractionCheck medications={rows(drugs.data)} />
    {pharmacist && <ListBlock title="Controlled-substances audit" path="/admin/controlled-substances/audit" />}</div>
    {drug && <PortalPanel title={selected ? labelOf(selected) : "Formulary entry"} close={() => setDrug(undefined)}><Result data={selected} />
      {pharmacist && <><Mutation label="Update stock" path={`/formulary/${drug}/stock`} method="PATCH" fields={[[ "stock", "Stock", "number"]]} reload={drugs.reload} />
      {!confirmDelete ? <button className="danger" onClick={() => setConfirmDelete(true)}>Delete</button> :
        <div role="group" aria-label="Confirm deletion"><p>Delete this formulary entry? Protected entries cannot be removed.</p>
        <button onClick={() => setConfirmDelete(false)}>Cancel</button>
        <Action label="Confirm deletion" call={() => api(`/formulary/${drug}`, "DELETE")} done={() => { drugs.reload(); setDrug(undefined); }} /></div>}</>}
    </PortalPanel>}
  </>;
}

export function Billing({ user }: { user: User }) {
  const invoices = useLoad("/invoices");
  const [invoice, setInvoice] = useState<number>();
  const detail = useLoad(invoice ? `/invoices/${invoice}` : undefined);
  const current = detail.data as RecordData | undefined;
  const selected = current?.id === invoice ? current : undefined;
  const patient = user.role === "Patient";
  const staff = user.role === "ClinicAdmin" || user.role === "Receptionist";

  function refresh() { detail.reload(); invoices.reload(); }

  return <><h1>{patient ? "My invoices" : "Billing"}</h1><div className="grid">
    <section><h2>Invoices</h2>
      {invoices.error && <p role="alert">{invoices.error}</p>}
      {Array.isArray(invoices.data) && !rows(invoices.data).length && <p className="empty">No invoices yet.</p>}
      {rows(invoices.data).map(r => <button key={idOf(r)} onClick={() => setInvoice(idOf(r))}>Invoice {idOf(r)} · {String(r.status ?? "")}</button>)}
    </section>
    {staff && <>
      <section><h2>Create invoice</h2><Mutation label="Create invoice" path="/invoices" fields={[[ "patient_id", "Patient ID", "number"], ["amount_cents", "Amount (cents)", "number"], "description"]} reload={invoices.reload} /></section>
      <section><h2>Insurance claims</h2><Mutation label="Create claim" path="/insurance-claims" fields={[[ "patient_id", "Patient ID", "number"], ["invoice_id", "Invoice ID", "number"], ["amount_cents","Amount (cents)","number"], ["provider","Insurance provider"]]} />
        {user.role === "ClinicAdmin" && <EntryForm label="Update claim status" fields={[[ "claim_id", "Claim ID", "number"], "status"]} submit={({ claim_id, ...body }) => api(`/insurance-claims/${claim_id}/status`, "PATCH", body)} />}
      </section>
    </>}</div>
    {invoice !== undefined && <PortalPanel title={`Invoice ${invoice}`} close={() => setInvoice(undefined)}>
      {detail.error && <p role="alert">{detail.error}</p>}
      <Result data={selected} />
      {selected?.status === "unpaid" && <Action label={patient ? "Pay invoice" : "Record payment"} call={() => api(`/invoices/${invoice}/pay`, "POST", {})} done={refresh} />}
      {staff && selected?.status === "paid" && (Number(selected.is_seeded) === 0
        ? <Action label="Request refund" call={() => api(`/invoices/${invoice}/refund`, "POST", {})} done={refresh} />
        : <p>This invoice is protected from refunds.</p>)}
    </PortalPanel>}
  </>;
}



export function Appointments() {
  return <><h1>Appointment desk</h1><div className="grid">
    <section><h2>New appointment</h2><Mutation label="Schedule appointment" path="/appointments" fields={[[ "patient_id", "Patient ID", "number"], ["doctor_id", "Doctor ID", "number"], ["scheduled_at","Appointment time","datetime-local"], "reason"]} /></section>
    <section><h2>Check in or reschedule</h2>
    <EntryForm label="Check in" fields={[[ "appointment_id", "Appointment ID", "number"]]} submit={({appointment_id}) => api(`/appointments/${appointment_id}/check-in`, "POST", {})} />
    <EntryForm label="Reschedule" fields={[[ "appointment_id", "Appointment ID", "number"], ["scheduled_at","Appointment time","datetime-local"]]} submit={({appointment_id, ...body}) => api(`/appointments/${appointment_id}/reschedule`, "PATCH", body)} /></section>
  </div></>;
}

export function Settings({ admin, receptionist }: { admin: boolean; receptionist: boolean }) {
  const [section, setSection] = useState("");
  const [tab, setTab] = useState("Preferences");
  const [setup, setSetup] = useState(false);
  return <><h1>Clinic settings</h1><div className="grid">
    {admin && <><ListBlock title="Branch configuration" path="/admin/branch-config" /><ListBlock title="Audit logs" path="/admin/audit-logs" />
      <section><h2>User access</h2><ListBlock title="Users" path="/admin/users" /><EntryForm label="Update user role" fields={[[ "user_id", "User ID", "number"], "role"]} submit={({user_id, ...body}) => api(`/admin/users/${user_id}/role`, "PATCH", body)} /></section></>}
    <section><h2>Workspace settings</h2><button onClick={() => setSection("Workspace settings")}>Open settings</button>
    {(admin || receptionist) && <Action label="Export EHR" call={() => api("/admin/export-ehr", "POST", {})} />}
    {admin && <button className="danger" onClick={() => setSection("Danger Zone")}>Danger Zone</button>}</section></div>
    {section && <PortalPanel title={section} close={() => { setSection(""); setSetup(false); }}>
      {section === "Danger Zone" ? <><p>These actions can affect clinic operations and require authorization.</p>
        <Action label="Purge archived records" call={() => api("/admin/purge-archived-records", "POST", {})} />
        <Action label="Dispatch test webhook" call={() => api("/admin/webhooks/dispatch-test", "POST", {})} />
        <Action label="Send emergency broadcast" call={() => api("/admin/emergency-broadcast", "POST", {})} /></> : <>
      <div role="tablist" aria-label="Settings tabs">{["Preferences","Security"].map(t => <button role="tab" key={t} aria-selected={tab === t} onClick={() => setTab(t)}>{t}</button>)}</div>
      <div role="tabpanel" aria-label={tab}>{tab === "Preferences" ? (admin && <Action label="View clinic metrics" call={() => graph("GetClinicMetrics")} />) :
        <button onClick={() => setSetup(true)}>Verify 2FA Setup</button>}</div></>}
    </PortalPanel>}
    {setup && <PortalPanel title="Verify 2FA Setup" close={() => setSetup(false)}><p>Lab verification code <strong>246810</strong></p><Mutation label="Verify code" path="/auth/otp/verify" fields={[[ "code", "Verification code" ]]} /></PortalPanel>}
  </>;
}

