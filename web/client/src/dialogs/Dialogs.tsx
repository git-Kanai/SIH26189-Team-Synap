// Every dialog, mounted from one place so only one is ever open, the web's
// equivalent of `dialog.exec_()`.

import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import * as api from "../api";
import { Icon } from "../Icon";
import { useAiStatus, useCases, useProviders, useSourceTypes } from "../queries";
import { queryClient } from "../queryClient";
import * as a from "../state/actions";
import { useApp, type DialogSpec } from "../state/store";
import type { AiStatus, CasePerson, CaseRecord, ReportLine, SourceRecord } from "../types";
import { Dialog, FormRow } from "../ui/Dialog";

/** Each dialog closes itself, not whichever dialog happens to be on top. */
const CloseContext = createContext<() => void>(() => a.closeDialog());
const useClose = () => useContext(CloseContext);

const keys = new WeakMap<DialogSpec, number>();
let keySeq = 0;

export function Dialogs() {
  const dialogs = useApp((s) => s.dialogs);
  return (
    <>
      {dialogs.map((d) => {
        if (!keys.has(d)) keys.set(d, ++keySeq);
        return (
          <CloseContext.Provider key={keys.get(d)} value={() => a.closeDialog(d)}>
            {render(d)}
          </CloseContext.Provider>
        );
      })}
    </>
  );
}

function render(dialog: DialogSpec) {
  switch (dialog.kind) {
    case "case": return <CaseDialog spec={dialog} />;
    case "person": return <PersonDialog />;
    case "import": return <ImportDialog file={dialog.file} />;
    case "ai": return <AiDialog after={dialog.after} />;
    case "link": return <LinkDialog u={dialog.u} v={dialog.v} />;
    case "report": return <ReportDialog />;
    case "about": return <AboutDialog />;
    case "confirm": return <ConfirmDialog spec={dialog} />;
    case "message": return <MessageDialog title={dialog.title} text={dialog.text} />;
  }
}

/**
 * A `FormRow` whose label carries the desktop's "*", kept in the label's
 * text, drawn quietly, and left out of the accessible name in favour of
 * `aria-required` on the field.
 */
function RequiredRow({ label, htmlFor, children }: { label: string; htmlFor: string; children: ReactNode }) {
  return (
    <>
      <label className="form-label" htmlFor={htmlFor}>
        {label}<span className="required-mark" aria-hidden="true">*</span>
      </label>
      <div className="form-field">{children}</div>
    </>
  );
}

/** A field-column row with nothing in the label column. */
function FieldRow({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <>
      <span className="form-label" aria-hidden="true" />
      <div className={`form-field ${className ?? ""}`}>{children}</div>
    </>
  );
}

function Footer({ ok, onCancel, okDisabled }: { ok: string; onCancel: () => void; okDisabled?: boolean }) {
  return (
    <>
      <button type="submit" className="push primary" disabled={okDisabled}>{ok}</button>
      <button type="button" className="push" onClick={onCancel}>Cancel</button>
    </>
  );
}

// ---------------------------------------------------------------------------
// messages

function MessageDialog({ title, text }: { title: string; text: string }) {
  const close = useClose();
  return (
    <Dialog title={title} width={420} onClose={close} onSubmit={close} className="message-dialog"
      footer={<button type="submit" className="push primary">OK</button>}>
      <p className="message-text">{text}</p>
    </Dialog>
  );
}

function ConfirmDialog({ spec }: { spec: Extract<DialogSpec, { kind: "confirm" }> }) {
  const close = useClose();
  const cancel = () => {
    close();
    spec.onCancel?.();
  };
  return (
    <Dialog title={spec.title} width={420} onClose={cancel} className="message-dialog confirm-dialog"
      onSubmit={() => {
        close();
        spec.onOk();
      }}
      footer={<>
        <button type="submit" className="push primary">{spec.ok}</button>
        <button type="button" className="push" onClick={cancel}>No</button>
      </>}>
      <p className="message-text">{spec.text}</p>
    </Dialog>
  );
}

function AboutDialog() {
  const close = useClose();
  return (
    <Dialog title="About" width={460} onClose={close} onSubmit={close}
      className="message-dialog about-dialog"
      footer={<button type="submit" className="push primary">OK</button>}>
      <div className="about-head">
        <span className="about-glyph" aria-hidden="true" />
        <h2 className="about-name">Criminal Network Analysis</h2>
      </div>
      <p className="message-text">
        Resolves identities across case files, call records and transactions, treats
        every link as an assertion with a source, a method and a confidence, and analyses the
        network that follows.
      </p>
      <p className="message-text about-note">
        A Smart India Hackathon prototype on synthetic data. Thresholds and linkage
        weights are hand-picked priors, not models calibrated on labelled cases.
      </p>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// cases

interface PersonRow {
  key: number;
  name: string;
  relation: string;
}

let rowSeq = 0;
const row = (p?: Partial<CasePerson>): PersonRow => ({
  key: ++rowSeq, name: String(p?.name ?? ""), relation: String(p?.relation ?? ""),
});

/** `CaseDialog.get_data()`. */
function collect(rows: PersonRow[]): CasePerson[] {
  return rows
    .map((r) => ({ name: r.name.trim(), relation: r.relation.trim() || "Unknown" }))
    .filter((p) => p.name);
}

function CaseDialog({ spec }: { spec: Extract<DialogSpec, { kind: "case" }> }) {
  const close = useClose();
  const cases = useCases();
  const source: Partial<CaseRecord> | null =
    spec.mode === "review" ? spec.draft
    : spec.mode === "edit" ? cases.data?.find((c) => c.fir_number === spec.fir) ?? null
    : null;
  const loading = spec.mode === "edit" && !source;
  if (loading) {
    return (
      <Dialog title="Edit Case" onClose={close} className="form-dialog case-dialog">
        <p className="hint">{cases.isError ? cases.error.message : "Loading the case…"}</p>
      </Dialog>
    );
  }
  return <CaseForm spec={spec} source={source} />;
}

function CaseForm({ spec, source }: {
  spec: Extract<DialogSpec, { kind: "case" }>;
  source: Partial<CaseRecord> | null;
}) {
  const close = useClose();
  const text = (v: unknown) => (typeof v === "string" ? v : v === undefined || v === null ? "" : String(v));
  const [fir, setFir] = useState(text(source?.fir_number));
  const [district, setDistrict] = useState(text(source?.district));
  const [station, setStation] = useState(text(source?.police_station));
  const [year, setYear] = useState(text(source?.year));
  const [sections, setSections] = useState((source?.sections_of_law ?? []).join(", "));
  const [complainant, setComplainant] = useState(text(source?.complainant?.name));
  const [address, setAddress] = useState(text(source?.complainant?.address));
  // A new case starts with one empty row of each, as the desktop's does.
  const [accused, setAccused] = useState<PersonRow[]>(
    source ? (source.accused ?? []).map(row) : [row()]);
  const [victims, setVictims] = useState<PersonRow[]>(
    source ? (source.victims ?? []).map(row) : [row()]);
  const [saving, setSaving] = useState(false);

  const title = spec.mode === "review" ? "Review Extracted Case — check before saving"
    : spec.mode === "edit" ? "Edit Case" : "New Case";

  const submit = async () => {
    if (saving) return;
    const record: CaseRecord = {
      // Keys the form has no field for, a date, a summary, are kept.
      ...(spec.mode === "edit" ? source as CaseRecord : {}),
      fir_number: fir.trim(),
      district: district.trim(),
      police_station: station.trim(),
      year: year.trim(),
      sections_of_law: sections.split(",").map((s) => s.trim()).filter(Boolean),
      complainant: { name: complainant.trim(), address: address.trim() },
      accused: collect(accused),
      victims: collect(victims),
    };
    setSaving(true);
    const mode = spec.mode === "review" ? { kind: "review" as const, sourceToken: spec.sourceToken }
      : spec.mode === "edit" ? { kind: "edit" as const, fir: spec.fir } : { kind: "new" as const };
    const saved = await a.saveCaseForm(record, mode);
    setSaving(false);
    if (saved) close();
  };

  const people = (label: string, rows: PersonRow[], set: (r: PersonRow[]) => void, add: string) => (
    <fieldset className="people-rows">
      <legend className="dialog-section cap">{label}</legend>
      {rows.map((r, i) => (
        <div key={r.key} className="person-row">
          <input className="line-edit name" placeholder="Name" aria-label={`${label} ${i + 1} name`}
            value={r.name}
            onChange={(e) => set(rows.map((x) => (x.key === r.key ? { ...x, name: e.target.value } : x)))} />
          <input className="line-edit relation" placeholder="Relation / notes"
            aria-label={`${label} ${i + 1} relation`} value={r.relation}
            onChange={(e) => set(rows.map((x) => (x.key === r.key ? { ...x, relation: e.target.value } : x)))} />
          <button type="button" className="push remove" title="Remove this row"
            aria-label={`Remove ${label.toLowerCase()} row ${i + 1}`}
            onClick={() => set(rows.filter((x) => x.key !== r.key))}><Icon name="close" size={12} /></button>
        </div>
      ))}
      <button type="button" className="push add-row" onClick={() => set([...rows, row()])}>{add}</button>
    </fieldset>
  );

  return (
    <Dialog title={title} width={500} onClose={close} onSubmit={() => void submit()}
      className="form-dialog case-dialog"
      footer={<Footer ok="OK" onCancel={close} okDisabled={saving} />}>
      <div className="form-grid">
        <RequiredRow label="FIR Number" htmlFor="case-fir">
          <input id="case-fir" className="line-edit" aria-required="true" value={fir}
            onChange={(e) => setFir(e.target.value)} />
        </RequiredRow>
        <FormRow label="District" htmlFor="case-district">
          <input id="case-district" className="line-edit" value={district}
            onChange={(e) => setDistrict(e.target.value)} />
        </FormRow>
        <FormRow label="Police Station" htmlFor="case-station">
          <input id="case-station" className="line-edit" value={station}
            onChange={(e) => setStation(e.target.value)} />
        </FormRow>
        <FormRow label="Year" htmlFor="case-year">
          <input id="case-year" className="line-edit" value={year} onChange={(e) => setYear(e.target.value)} />
        </FormRow>
        <FormRow label="Sections of law" htmlFor="case-sections">
          <input id="case-sections" className="line-edit" value={sections}
            placeholder="e.g. 420, 467, 468 IPC" onChange={(e) => setSections(e.target.value)} />
        </FormRow>
        <FormRow label="Complainant Name" htmlFor="case-complainant">
          <input id="case-complainant" className="line-edit" value={complainant}
            onChange={(e) => setComplainant(e.target.value)} />
        </FormRow>
        <FormRow label="Complainant Address" htmlFor="case-address">
          <input id="case-address" className="line-edit" value={address}
            onChange={(e) => setAddress(e.target.value)} />
        </FormRow>
      </div>
      {people("Accused", accused, setAccused, "+ Add Accused")}
      {people("Victims", victims, setVictims, "+ Add Victim")}
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// people and links

function PersonDialog() {
  const close = useClose();
  const cases = useCases();
  const [form, setForm] = useState({
    name: "", role: "Accused", fir: "", address: "", phone: "", aliases: "", notes: "",
  });
  const [saving, setSaving] = useState(false);
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = async () => {
    if (saving) return;
    setSaving(true);
    const ok = await a.addPerson({ ...form, fir: form.fir || null });
    setSaving(false);
    if (ok) close();
  };

  return (
    <Dialog title="Add Person" width={320} onClose={close} onSubmit={() => void submit()}
      className="form-dialog person-dialog"
      footer={<Footer ok="OK" onCancel={close} okDisabled={saving} />}>
      <div className="form-grid">
        <RequiredRow label="Name" htmlFor="person-name">
          <input id="person-name" className="line-edit" aria-required="true" value={form.name}
            onChange={set("name")} />
        </RequiredRow>
        <FormRow label="Role" htmlFor="person-role">
          <select id="person-role" className="combo" value={form.role} onChange={set("role")}>
            <option>Accused</option>
            <option>Victim</option>
          </select>
        </FormRow>
        <FormRow label="Linked FIR" htmlFor="person-fir">
          <select id="person-fir" className="combo" value={form.fir} onChange={set("fir")}>
            <option value="">Unlinked / no case</option>
            {(cases.data ?? []).map((c) => (
              <option key={c.fir_number} value={c.fir_number}>{c.fir_number}</option>
            ))}
          </select>
        </FormRow>
        <FormRow label="Address" htmlFor="person-address">
          <input id="person-address" className="line-edit" value={form.address} onChange={set("address")} />
        </FormRow>
        <FormRow label="Phone" htmlFor="person-phone">
          <input id="person-phone" className="line-edit" value={form.phone} onChange={set("phone")} />
        </FormRow>
        <FormRow label="Aliases" htmlFor="person-aliases">
          <input id="person-aliases" className="line-edit" value={form.aliases} onChange={set("aliases")} />
        </FormRow>
        <FormRow label="Notes / relation" htmlFor="person-notes">
          <input id="person-notes" className="line-edit" value={form.notes} onChange={set("notes")} />
        </FormRow>
      </div>
    </Dialog>
  );
}

/** `QInputDialog.getText(..., "Relation between u and v:", text="associate")`. */
function LinkDialog({ u, v }: { u: string; v: string }) {
  const close = useClose();
  const [relation, setRelation] = useState("associate");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => input.current?.select(), []);
  return (
    <Dialog title="Link Entities" width={360} onClose={close} className="form-dialog link-dialog"
      onSubmit={() => {
        close();
        void a.saveLink(u, v, relation);
      }}
      footer={<Footer ok="OK" onCancel={close} />}>
      <div className="field-stack">
        <label className="form-label block" htmlFor="link-relation">{`Relation between ${u} and ${v}:`}</label>
        <input ref={input} id="link-relation" className="line-edit" value={relation}
          onChange={(e) => setRelation(e.target.value)} />
      </div>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// import

/**
 * Import Data Source, pick a type, give a file or text, preview, and only
 * then add. Nothing reaches the network until "Add to Network".
 */
function ImportDialog({ file: dropped }: { file?: File }) {
  const close = useClose();
  const types = useSourceTypes();
  const list = types.data ?? [];
  const [key, setKey] = useState("");
  const current = list.find((t) => t.key === key) ?? list[0];
  const [file, setFile] = useState<File | null>(dropped ?? null);
  const [text, setText] = useState("");
  const [record, setRecord] = useState<SourceRecord | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  const reset = () => {
    setRecord(null);
    setStatus("");
  };

  const preview = async () => {
    if (!current) return;
    if (current.kind === "file" && !file) {
      a.messageBox("Import Data Source", "Choose a file first.");
      return;
    }
    if (current.kind === "text" && !text.trim()) {
      a.messageBox("Import Data Source", "Enter some text first.");
      return;
    }
    if (current.kind === "text" && !(await a.requireAi())) return;
    setBusy(true);
    setStatus(current.kind === "text" ? "Reading the text with the model…" : "Reading the file…");
    try {
      const result = current.kind === "file"
        ? await api.previewFile(current.key, file!)
        : await api.previewText(current.key, text.trim());
      const n = result.entities.length;
      const m = result.events.length;
      setRecord(result);
      setStatus(`Found ${n} entit${n === 1 ? "y" : "ies"} and ${m} relationship event`
        + `${m !== 1 ? "s" : ""} in ${result.source_file}. Click "Add to Network" to merge these in, `
        + "or Cancel to discard.");
    } catch (err) {
      setRecord(null);
      setStatus("");
      a.messageBox("Import Data Source", err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const commit = async () => {
    if (!record || !record.entities.length || busy) return;
    setBusy(true);
    const ok = await a.commitImport(record);
    setBusy(false);
    if (ok) close();
  };

  return (
    <Dialog title="Import Data Source" width={480} onClose={close}
      className="form-dialog import-dialog"
      onSubmit={() => void commit()}
      footer={<Footer ok="Add to Network" onCancel={close}
        okDisabled={!record || record.entities.length === 0 || busy} />}>
      <p className="sub-header dialog-lede">
        Pick a source type, provide the file or text, then Preview. Nothing is added to the
        network until you confirm.
      </p>
      <div className="form-grid">
        <FormRow label="Source type" htmlFor="import-type">
          <select id="import-type" className="combo" value={current?.key ?? ""}
            onChange={(e) => {
              setKey(e.target.value);
              reset();
            }}>
            {list.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
          </select>
        </FormRow>
        {current?.kind === "file" && (
          <FieldRow>
            <div className="file-row">
              <input className="line-edit grow" readOnly placeholder="No file selected"
                aria-label="Selected file" value={file?.name ?? ""} />
              <button type="button" className="push" onClick={async () => {
                const picked = await a.pickFile(".csv,text/csv");
                if (picked) {
                  setFile(picked);
                  reset();
                }
              }}>Browse...</button>
            </div>
          </FieldRow>
        )}
        {current?.kind === "text" && (
          <FieldRow>
            <textarea id="import-text" className="line-edit text-input" rows={4}
              aria-label="Witness statement or free-text notes"
              placeholder="Paste witness statement / free-text notes here..."
              value={text} onChange={(e) => {
                setText(e.target.value);
                reset();
              }} />
          </FieldRow>
        )}
        <FieldRow className="preview-row">
          <button type="button" className="push" disabled={busy} onClick={() => void preview()}>Preview</button>
        </FieldRow>
      </div>
      <p className={`preview-status${record ? " found" : ""}`} aria-live="polite">{status}</p>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// AI

/**
 * Provider, model and key, without leaving the app. The key is held in the
 * analysis server's memory for the session and written nowhere; provider and
 * model are remembered because they are not secret.
 */
function AiDialog({ after }: { after?: () => void }) {
  const close = useClose();
  const providers = useProviders();
  const status = useAiStatus();
  if (!providers.data || !status.data) {
    return (
      <Dialog title="AI Provider and Key" className="form-dialog ai-dialog" onClose={() => {
        close();
        after?.();
      }}>
        <p className="hint">
          {providers.isError ? providers.error.message : status.isError ? status.error.message : "Loading…"}
        </p>
      </Dialog>
    );
  }
  return <AiForm initial={status.data} after={after} />;
}

function AiForm({ initial, after }: { initial: AiStatus; after?: () => void }) {
  const dismiss = useClose();
  const providers = useProviders().data ?? [];
  const [provider, setProvider] = useState(initial.provider);
  const spec = providers.find((p) => p.key === provider) ?? providers[0];
  const [model, setModel] = useState(initial.model);
  const [baseUrl, setBaseUrl] = useState(initial.provider === "openai_compatible" ? initial.base_url : "");
  const [key, setKey] = useState("");
  const [show, setShow] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [live, setLive] = useState<AiStatus>(initial);
  const [busy, setBusy] = useState(false);
  const custom = spec.key === "openai_compatible";

  const close = () => {
    dismiss();
    void queryClient.invalidateQueries({ queryKey: ["ai-status"] });
    void queryClient.invalidateQueries({ queryKey: ["overview"] });
    after?.();
  };

  const form = (): api.AiForm => ({
    provider, model, api_key: key || null, base_url: custom ? baseUrl : null,
  });

  const notes: string[] = [];
  if (spec.notes) notes.push(spec.notes);
  if (!spec.supports_pdf && !spec.notes.includes("PDF")) {
    notes.push("Cannot read PDFs — FIR extraction needs an image with this provider.");
  }
  if (spec.key_url) notes.push(`Keys: ${spec.key_url}`);
  notes.push("Model names change often; the list is a starting point — "
    + "you can type any model your key can reach.");

  /** `_refresh_status`: where a key would come from if the field stays empty. */
  let where: string;
  if (spec.env_present) {
    where = `${spec.env_name} is set in the environment and will be used if you leave the key field empty.`;
  } else if (live.provider === provider && live.configured) {
    where = "A key is already held for this session.";
  } else {
    where = `No key yet. Paste one above, or set ${spec.env_var} before launching the server.`;
  }

  return (
    <Dialog title="AI Provider and Key" width={520} onClose={close} className="form-dialog ai-dialog"
      onSubmit={async () => {
        setBusy(true);
        try {
          const applied = await api.applyAiSettings(form());
          a.say(`AI: ${applied.status_text}.`, 6000);
          close();
        } catch (err) {
          setMessage(err instanceof Error ? err.message : String(err));
        } finally {
          setBusy(false);
        }
      }}
      footer={<Footer ok="Use this" onCancel={close} okDisabled={busy} />}>
      <p className="sub-header dialog-lede">
        The key is kept for this session only, in the analysis server's memory — it is never
        saved to disk. Your provider and model choice are remembered.
      </p>
      <div className="form-grid">
        <FormRow label="Provider" htmlFor="ai-provider">
          <select id="ai-provider" className="combo" value={provider} onChange={(e) => {
            const next = providers.find((p) => p.key === e.target.value) ?? spec;
            setProvider(next.key);
            setModel(next.default_model);
            setBaseUrl(next.key === "openai_compatible" ? next.base_url : "");
            setMessage(null);
          }}>
            {providers.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
          </select>
        </FormRow>
        <FormRow label="Model" htmlFor="ai-model">
          <input id="ai-model" className="line-edit" list="ai-models" value={model}
            onChange={(e) => setModel(e.target.value)} />
          <datalist id="ai-models">
            {spec.models.map((m) => <option key={m} value={m} />)}
          </datalist>
        </FormRow>
        {custom && (
          <FormRow label="Server URL" htmlFor="ai-base-url">
            <input id="ai-base-url" className="line-edit" value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)} />
          </FormRow>
        )}
        <FormRow label="API key" htmlFor="ai-key">
          <div className="key-row">
            <input id="ai-key" className="line-edit grow" type={show ? "text" : "password"}
              autoComplete="off" spellCheck={false} placeholder="Paste the API key"
              value={key} onChange={(e) => setKey(e.target.value)} />
            <button type="button" className="push show-key" aria-pressed={show}
              onClick={() => setShow((s) => !s)}>{show ? "Hide" : "Show"}</button>
          </div>
        </FormRow>
        <FieldRow>
          <p className="ai-notes">{notes.join("\n")}</p>
        </FieldRow>
      </div>
      <div className="ai-check">
        <div className="button-row">
          <button type="button" className="push" disabled={busy} onClick={async () => {
            setBusy(true);
            setMessage("Testing...");
            try {
              const result = await api.testAi(form());
              setLive(result.status);
              setMessage(result.message);
            } catch (err) {
              setMessage(err instanceof Error ? err.message : String(err));
            } finally {
              setBusy(false);
            }
          }}>Test connection</button>
          <button type="button" className="push" title="Drop the key from memory without closing the app."
            disabled={busy} onClick={async () => {
              setKey("");
              const now = await api.forgetAiKey();
              setLive(now);
              setMessage(now.configured ? null
                : "Key forgotten. AI features are switched off until a new key is entered.");
            }}>Forget key</button>
        </div>
        <p className="ai-status" aria-live="polite">{message ?? where}</p>
      </div>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// the case report

function Line({ line }: { line: ReportLine }) {
  return (
    <p className="report-line">
      {line.map(([text, bold], i) => (bold ? <b key={i}>{text}</b> : <span key={i}>{text}</span>))}
    </p>
  );
}

/**
 * The printable Case Intelligence Report, previewed before printing. Every
 * line is composed in core.casefile; this only lays it out.
 */
function ReportDialog() {
  const close = useClose();
  const projection = useApp((s) => s.projection);
  const k = useApp((s) => s.k);
  // Built afresh each time the dialog opens: "Generated" should mean now.
  const report = useQuery({
    queryKey: ["report", projection, k],
    queryFn: () => api.fetchReport(projection, k),
    refetchOnMount: "always",
  });
  const page = useRef<HTMLDivElement>(null);
  const r = report.data;
  return (
    <Dialog title="Case Report" width={720} onClose={close} className="report-dialog"
      onSubmit={() => a.printElement(page.current)}>
      <div className="report-bar">
        <span className="spacer" />
        <button type="submit" className="push accent">Print / Save as PDF</button>
        {/* Escape closed it, but nothing on screen said so. */}
        <button type="button" className="push report-close" onClick={close}>Close</button>
      </div>
      <div className="report-scroll">
        <div ref={page} className="paper-page report-page">
          {report.isError && <p className="error-line">{report.error.message}</p>}
          {!r && !report.isError && <p className="hint">Building the report…</p>}
          {r && (
            <>
              <h1 className="report-title">{r.title}</h1>
              <p className="report-generated">{r.generated}</p>
              {r.sections.map((s) => (
                <section key={s.title} className="report-section">
                  <h2>{s.title}</h2>
                  {s.lines.length
                    ? s.lines.map((line, i) => <Line key={i} line={line} />)
                    : <p className="report-line">Nothing to report.</p>}
                </section>
              ))}
              <p className="report-footer">{r.footer}</p>
            </>
          )}
        </div>
      </div>
    </Dialog>
  );
}
