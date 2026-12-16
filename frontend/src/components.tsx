import { useEffect, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { createPortal } from "react-dom";
import { api, graph, rows } from "./api";
import type { RecordData } from "./api";

export const idOf = (record?: RecordData) => Number(record?.id ?? 1);
export const labelOf = (r: RecordData) => String(r.full_name ?? r.display_name ?? r.name ?? r.generic_name ?? r.title ?? r.message ?? r.code ?? r.id ?? "Item");
export function useLoad(path?: string) {
  const [state, setState] = useState<{data?: unknown; error?: string}>({});
  const [version, setVersion] = useState(0);
  useEffect(() => {
    if (!path) return;
    let active = true;
    api(path).then(data => { if (active) setState({ data }); }, e => { if (active) setState({ error: e.message }); });
    return () => { active = false; };
  }, [path, version]);
  return { ...state, reload: () => setVersion(n => n + 1) };
}

export function Result({ data }: { data: unknown }) {
  if (data == null) return null;
  if (Array.isArray(data) && !data.length) return <p className="empty">No entries yet.</p>;
  if (Array.isArray(data)) return <ul className="records">{rows(data).map((r, i) => <li key={i}>{labelOf(r)} {r.status ? <small>{String(r.status)}</small> : null}</li>)}</ul>;
  if (typeof data !== "object") return <p>{String(data)}</p>;
  return <dl className="detail">{Object.entries(data).map(([k, v]) =>
    <div key={k}><dt>{k.replaceAll("_", " ")}</dt><dd>{v !== null && typeof v === "object" ? <Result data={v} /> : String(v ?? "—")}</dd></div>)}</dl>;
}

export function Action({ label, call, done }: { label: string; call: () => Promise<unknown>; done?: (data: unknown) => void }) {
  const [error, setError] = useState("");
  const [data, setData] = useState<unknown>();
  const [pending, setPending] = useState(false);
  return <div className="action"><button type="button" disabled={pending} onClick={async () => {
    setError(""); setPending(true);
    try { const result = await call(); setData(result); done?.(result); } catch (e) { setError((e as Error).message); }
    finally { setPending(false); }
  }}>{pending ? "Working…" : label}</button>
  {error && <p role="alert">{error}</p>}{data !== undefined && <Result data={data} />}</div>;
}

export type Field = string | [key: string, caption: string, type?: string];
export function EntryForm({ label, fields, submit, done }: { label: string; fields: Field[]; submit: (data: RecordData) => Promise<unknown>; done?: () => void }) {
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState(false);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setPending(true); setMessage("");
    const form = event.currentTarget;
    const entries = new FormData(form);
    const data = Object.fromEntries(fields.map(field => {
      const [key, , type] = typeof field === "string" ? [field] : field;
      return [key, type === "number" ? Number(entries.get(key)) : entries.get(key)];
    }));
    try { await submit(data); form.reset(); setMessage("Saved."); done?.(); }
    catch (e) { setMessage((e as Error).message); }
    finally { setPending(false); }
  }
  return <form onSubmit={save} className="entry">{fields.map(field => {
    const [key, caption, type] = typeof field === "string" ? [field, field.replaceAll("_", " "), "text"] : field;
    return <label key={key}>{caption}<input name={key} type={type} step={type === "number" ? "any" : undefined} required /></label>;
  })}<button type="submit" disabled={pending}>{label}</button>{message && <p role="status">{message}</p>}</form>;
}

export function PortalPanel({ title, children, close, drawer = false }: { title: string; children: ReactNode; close: () => void; drawer?: boolean }) {
  useEffect(() => {
    function escape(event: KeyboardEvent) { if (event.key === "Escape") close(); }
    document.addEventListener("keydown", escape);
    return () => document.removeEventListener("keydown", escape);
  }, [close]);
  return createPortal(<div className="backdrop" onClick={close}>
    <section role="dialog" aria-modal="true" aria-label={title} className={drawer ? "drawer" : "dialog"} onClick={e => e.stopPropagation()}>
      <header><h2>{title}</h2><button aria-label="Close" onClick={close}>×</button></header>
      <div className="panel-body">{children}</div>
    </section>
  </div>, document.body);
}

export function ComboBox({ label, path, onChoose }: { label: string; path: string; onChoose: (row: RecordData) => void }) {
  const [query, setQuery] = useState("");
  const [opened, setOpened] = useState(false);
  const [selected, setSelected] = useState(0);
  const { data } = useLoad(opened ? `${path}?q=${encodeURIComponent(query)}` : undefined);
  const options = rows(data).slice(0, 10);
  const listId = label.toLowerCase().replaceAll(" ", "-");
  function choose(row: RecordData) { setQuery(labelOf(row)); setOpened(false); onChoose(row); }
  return <div className="combobox"><label>{label}<input value={query} role="combobox" aria-expanded={opened} aria-controls={listId}
    aria-activedescendant={opened && options[selected] ? `${listId}-${selected}` : undefined}
    onChange={e => { setQuery(e.target.value); setOpened(true); setSelected(0); }}
    onFocus={() => setOpened(true)} onBlur={() => setOpened(false)} onKeyDown={e => {
      if (e.key === "Escape") setOpened(false);
      if (e.key === "ArrowDown") { e.preventDefault(); setOpened(true); setSelected(n => Math.max(0, Math.min(n + 1, options.length - 1))); }
      if (e.key === "ArrowUp") { e.preventDefault(); setSelected(n => Math.max(n - 1, 0)); }
      if (e.key === "Enter" && opened && options[selected]) { e.preventDefault(); choose(options[selected]); }
    }} /></label>
    {opened && <ul id={listId} role="listbox">{options.map((r, i) => <li id={`${listId}-${i}`} key={i} role="option" aria-selected={i === selected} onMouseDown={e => e.preventDefault()} onClick={() => choose(r)}>{labelOf(r)}</li>)}</ul>}
  </div>;
}

class ClinicQuickBar extends HTMLElement {
  private timer?: number;

  connectedCallback() {
    if (!this.shadowRoot) {
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = '<style>form{display:flex;gap:.4rem}input,button,select{padding:.55rem;border:1px solid #b7c8c9;border-radius:6px;background:white;color:#153b43}output{display:block;font: .8rem system-ui}</style><form role="search"><select aria-label="Search directory"><option value="formulary">Formulary</option><option value="patients">Patients</option></select><input type="search" aria-label="Search term" placeholder="Search"><button>Search</button></form><output></output>';
      const output = root.querySelector("output")!;
      root.querySelector("form")!.addEventListener("submit", async event => {
        event.preventDefault();
        const query = root.querySelector("input")!.value;
        try {
          const directory = root.querySelector("select")!.value;
          let matches: RecordData[];
          if (directory === "patients") {
            matches = rows(await api(`/patients?q=${encodeURIComponent(query)}&page_size=5`));
          } else {
            const result = await graph("SearchFormulary", { query });
            const value = (result as { data?: RecordData }).data;
            matches = rows(value?.searchFormulary);
          }
          output.textContent = matches.slice(0, 5).map(labelOf).join(", ") || "No matches.";
        } catch (e) { output.textContent = (e as Error).message; }
      });
    }
    this.timer = window.setInterval(() => void api("/telemetry/heartbeat").catch(() => {}), 12000);
  }
  disconnectedCallback() { window.clearInterval(this.timer); }
}

customElements.define("clinic-quick-bar", ClinicQuickBar);

