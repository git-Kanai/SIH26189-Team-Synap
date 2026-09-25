// The subject dossier, the printable per-person page (profile_view.py).
//
// It is a document, not a panel: paper-white in both themes, document type,
// nothing on it that would not belong in a printed annexure. Absence of
// evidence is printed, not omitted, a section that silently disappears
// cannot be told apart from a search nobody ran. And every claim names its
// source, method and confidence.

import { useRef, type ReactNode } from "react";
import { S } from "../generated/style";
import { MAX_LOG_ROWS, METHOD_SHORT, PAPER, PAPER_RISK, PAPER_TIER } from "../generated/paper";
import { useDossier, useNodes } from "../queries";
import * as a from "../state/actions";
import type { Dossier } from "../types";
import { pyDateTime, pyFixed, pyFloat, pyGrouped, pySigned } from "../ui/format";
import { Button, ErrorLine, Loading } from "../ui/Page";
import { PhotoFrame } from "../ui/PhotoFrame";

// -- formatting, as profile_view has it ---------------------------------------

/** `subject.seconds_or_none`: missing, not zero, when it will not parse. */
function secondsOrNone(value: unknown): number | null {
  if (value === null || value === undefined || typeof value === "boolean") return null;
  if (typeof value === "string" && value.trim() === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? Math.trunc(n) : null;
}

function fmtDuration(value: unknown): string {
  const total = secondsOrNone(value);
  if (total === null) return "—";
  if (total < 60) return `${total}s`;
  return `${Math.floor(total / 60)}m ${String(total % 60).padStart(2, "0")}s`;
}

function fmtAmount(amount: unknown): string {
  if (amount === null || amount === undefined || (typeof amount === "string" && !amount.trim())) return "—";
  const n = Number(amount);
  return Number.isFinite(n) ? `₹${pyGrouped(n, 0)}` : "—";
}

/** Python's `str()` of a value that may be None. */
function pyStr(value: unknown): string {
  return value === null || value === undefined ? "None" : String(value);
}

/**
 * Band the number by its own value, not by the pair's tier, colouring by
 * tier put two 0.95 rows in different colours.
 */
function confidenceColour(value: number): string {
  if (value >= 0.9) return PAPER_TIER.corroborated;
  if (value >= 0.5) return PAPER_TIER.single_source;
  return PAPER_TIER.hypothesis;
}

// -- paper furniture ------------------------------------------------------------

function Heading({ text, note }: { text: string; note?: string | null }) {
  return (
    <div className="paper-heading">
      <div className="paper-heading-row">
        <h2>{text.toUpperCase()}</h2>
        {note && <span className="paper-heading-note">{note}</span>}
      </div>
      <div className="paper-rule" />
    </div>
  );
}

function Fields({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="paper-fields">
      {rows.map(([label, value]) => (
        <div key={label} className="paper-field">
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/**
 * `mono` marks the columns that hold identifiers and figures, timestamps,
 * durations, amounts, cell ids, file names, which are set in the mono face
 * with tabular digits so a column of them lines up.
 */
function PaperTable({ headers, rows, aligns, widths, mono }: {
  headers: string[];
  rows: ReactNode[][];
  aligns?: ("left" | "right")[];
  widths?: number[];
  mono?: boolean[];
}) {
  return (
    <table className="paper-table">
      {widths && (
        <colgroup>{widths.map((w, i) => <col key={i} style={{ width: `${w}%` }} />)}</colgroup>
      )}
      <thead>
        <tr>
          {headers.map((h, i) => (
            <th key={h} style={{ textAlign: aligns?.[i] ?? "left" }}>{h.toUpperCase()}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, r) => (
          <tr key={r} style={r % 2 ? { background: PAPER.ZEBRA } : undefined}>
            {row.map((cell, i) => (
              <td key={i} className={mono?.[i] ? "paper-num" : undefined}
                style={{ textAlign: aligns?.[i] ?? "left" }}>{cell}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function PaperNote({ children }: { children: ReactNode }) {
  return <p className="paper-note">{children}</p>;
}

function Stat({ value, caption, colour, figure = false }: {
  value: ReactNode;
  caption: string;
  colour?: string;
  /** A count rather than a word: set in the mono face. */
  figure?: boolean;
}) {
  return (
    <div className="paper-stat">
      <div className="paper-stat-caption">{caption.toUpperCase()}</div>
      <div className={`paper-stat-value ${figure ? "paper-num" : ""}`}
        style={colour ? { color: colour } : undefined}>{value}</div>
    </div>
  );
}

const B = ({ children }: { children: ReactNode }) => <span className="paper-strong">{children}</span>;
/** An identifier or a figure inside running text. */
const N = ({ children }: { children: ReactNode }) => <span className="paper-num">{children}</span>;

/** Identifiers in the mono face; a stated absence ("Not on record") stays in words. */
function idList(values: string[], absent: string): ReactNode {
  return values.length ? <N>{values.join(", ")}</N> : absent;
}

/** The case file's phone field: a number, or a sentence saying there is none. */
function phoneText(value: string): ReactNode {
  return /^\+?[\d\s()-]+$/.test(value) ? <N>{value}</N> : value;
}

// -- the page -------------------------------------------------------------------

export function DossierView({ name }: { name: string }) {
  const dossier = useDossier(name);
  const nodes = useNodes();
  const page = useRef<HTMLDivElement>(null);
  const node = nodes.data?.find((n) => n.name === name);

  return (
    <div className="dossier">
      {/* Kept off the page, so it never prints. It is app chrome, not paper. */}
      <div className="dossier-bar">
        <span className="cap dossier-bar-label">Subject dossier</span>
        <span className="dossier-bar-hint">Print preview</span>
        <span className="spacer" />
        <Button icon="person_add" className="paper-button" onClick={() => void a.setPhotoFor(name)}>
          Set Photo
        </Button>
        <Button primary icon="print" className="paper-button"
          onClick={() => a.printElement(page.current)}>
          Print Profile
        </Button>
      </div>
      <div className="dossier-scroll">
        <div ref={page} className="paper-page profile-page">
          {dossier.isPending && <Loading what={`the dossier for ${name}`} />}
          {dossier.isError && <ErrorLine error={dossier.error} />}
          {dossier.data && (
            <DossierBody name={name} d={dossier.data}
              photo={<PhotoFrame name={name} hasPhoto={!!node?.has_photo} version={node?.photo_version}
                width={100} height={128} paper />} />
          )}
        </div>
      </div>
    </div>
  );
}

function DossierBody({ name, d, photo }: { name: string; d: Dossier; photo: ReactNode }) {
  const details = d.details;
  return (
    <>
      <Masthead name={name} d={d} photo={photo} />
      <Identity d={d} />
      <Heading text="Case involvement" />
      <Fields rows={[
        ["Linked FIR(s)", idList(details.firs, "Unlinked")],
        ["Sections of law", details.sections.join(", ")],
        ["Police station(s)", details.stations.join(", ")],
        ["District(s)", details.districts.join(", ")],
        ["Case notes", details.relation_notes.length ? details.relation_notes.join(", ") : "None on record"],
      ]} />
      <Flags d={d} />
      <Network d={d} />
      <Communications d={d} />
      <Financial d={d} />
      <Movement d={d} />
      <Evidence d={d} />
      {details.notes && (
        <>
          <Heading text="Additional notes" />
          <Fields rows={[["Notes", details.notes]]} />
        </>
      )}
      <p className="paper-footer">
        Generated by the Criminal Network Analysis workbench — synthetic/demo data only.
        Confidence values reflect how each claim was obtained, not a verdict; hypotheses are
        not evidence.
      </p>
    </>
  );
}

function Masthead({ name, d, photo }: { name: string; d: Dossier; photo: ReactNode }) {
  const details = d.details;
  const firText = details.firs.length ? details.firs.join(", ") : "Unlinked";
  const role = d.role.role || "Unclassified";
  // The risk level is a figure among figures: a full-width red slab once gave
  // one derived label more weight than everything measured on the page.
  return (
    <header className="paper-masthead">
      <div className="paper-masthead-top">
        <div className="paper-kicker">SUBJECT DOSSIER</div>
      </div>
      <div className="paper-masthead-body">
        {photo}
        <div className="paper-masthead-col">
          <h1 className="paper-title">{name}</h1>
          <div className="paper-subtitle">{`${details.roles.join(" / ")}  ·  FIR ${firText}`}</div>
          <div className="paper-rule light" />
          <div className="paper-stats">
            <Stat value={details.risk} caption="risk level" colour={PAPER_RISK[details.risk] ?? PAPER_RISK.Unclassified} />
            <Stat value={details.degree} caption="direct links" figure />
            <Stat value={d.assertions.length} caption="evidence items" figure />
            <Stat value={new Set(d.assertions.map((x) => x.source_ref)).size} caption="sources" figure />
            <Stat value={role} caption="network role" />
          </div>
          {details.is_bridge && (
            <div className="paper-bridge" style={{ color: PAPER_RISK.High, borderColor: PAPER_RISK.High }}>
              Structural bridge — removing this subject disconnects parts of the network.
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

function Identity({ d }: { d: Dossier }) {
  const e = d.entity;
  const details = d.details;
  const ids = (kind: string) => [...(e?.identifiers?.[kind] ?? [])].sort();
  const phones = ids("phone");
  const accounts = ids("account");
  const addresses = ids("address");
  let aliases = details.aliases;
  if (e) {
    const other = e.aliases.filter((x) => x !== e.canonical_name).sort();
    if (other.length) aliases = other.join(", ");
  }
  return (
    <>
      <Heading text="Identity" />
      <Fields rows={[
        ["Also recorded as", aliases],
        ["Phone number(s)", phones.length ? idList(phones, "") : phoneText(details.phone)],
        ["Account(s)", idList(accounts, "Not on record")],
        ["Address", addresses.length ? addresses.join(", ") : details.address],
        ["Appears in", idList(e ? [...e.source_refs].sort() : [], "—")],
      ]} />
    </>
  );
}

/**
 * The anomaly detectors' findings about this subject. They were only ever
 * visible aggregated across the whole network.
 */
function Flags({ d }: { d: Dossier }) {
  const roleFlags = d.role.flags ?? [];
  if (!d.spikes.length && !d.outliers.length && !roleFlags.length) return null;
  const rows: ReactNode[][] = [];
  for (const flag of roleFlags) rows.push([<B>Network role</B>, flag, "roles analysis"]);
  for (const s of d.spikes) {
    const other = s.pair.filter((p) => p !== d.subject);
    rows.push([
      <B>Call frequency spike</B>,
      `${s.count} calls with ${other[0] ?? "?"} on ${s.date} against a baseline of `
        + `${pyFloat(s.baseline_mean)} per day (z = ${pyFloat(s.z_score)})`,
      s.source_file ?? "",
    ]);
  }
  for (const o of d.outliers) {
    const outgoing = o.from === d.subject;
    rows.push([
      <B>Transaction outlier</B>,
      `${fmtAmount(o.amount)} ${outgoing ? "paid to" : "received from"} `
        + `${pyStr(outgoing ? o.to : o.from)} on ${pyStr(o.date)} — ${o.reason} `
        + `(Tukey fence ${fmtAmount(o.bound)})`,
      o.source_file ?? "",
    ]);
  }
  return (
    <>
      <Heading text="Flags and anomalies" note="detected automatically — each states the metric behind it" />
      <PaperTable headers={["Finding", "Detail", "Source"]} rows={rows} widths={[20, 58, 22]}
        mono={[false, false, true]} />
    </>
  );
}

function Network({ d }: { d: Dossier }) {
  const details = d.details;
  const role = d.role;
  const rows: [string, ReactNode][] = [
    ["Classified role", `${role.role ?? "Unclassified"} — ${role.role_description ?? "no classification available"}`],
    ["Direct connections", <N>{String(details.degree)}</N>],
    ["Betweenness centrality", <N>{pyFixed(details.betweenness, 3)}</N>],
    ["Eigenvector centrality", <N>{pyFixed(details.eigenvector, 3)}</N>],
    ["Community (Louvain)", <N>{pyStr(details.community)}</N>],
    ["Structural bridge", details.is_bridge ? "Yes — connects otherwise separate clusters" : "No"],
  ];
  if (role.covert_ratio !== null && role.covert_ratio !== undefined) {
    rows.push(["Covert ratio", <>
      <N>{pySigned(role.covert_ratio, 2)}</N>
      {" — brokerage percentile minus degree percentile. "
        + "A high value marks someone who sits on many paths while keeping few direct contacts."}
    </>]);
  }
  return (
    <>
      <Heading text="Network position" />
      <Fields rows={rows} />
      {d.associates.length === 0 ? (
        <PaperNote>No linked entities in the current graph projection.</PaperNote>
      ) : (
        <>
          <Heading text="Known associates" note={`${d.associates.length} direct link(s), strongest first`} />
          <PaperTable headers={["Associate", "Relationship", "Evidence", "Basis"]}
            widths={[24, 18, 32, 26]}
            rows={d.associates.map((item) => {
              const colour = PAPER_TIER[item.tier] ?? S.PAPER_MUTED;
              let tierText = item.tier.replaceAll("_", " ");
              if (item.verification === "confirmed") tierText += " · analyst-verified";
              return [
                <B>{item.name}</B>,
                item.relation,
                <>
                  <span className="paper-num" style={{ color: colour, fontWeight: 600 }}>{pyFixed(item.confidence, 2)}</span>
                  <span style={{ color: colour }}>{"  "}{tierText}</span>
                </>,
                `${item.sources} source(s), ${item.events} event(s)`,
              ];
            })} />
        </>
      )}
    </>
  );
}

function Communications({ d }: { d: Dossier }) {
  const calls = d.calls;
  if (!calls.length) {
    return (
      <>
        <Heading text="Communications" />
        <PaperNote>No call detail records on file for this subject.</PaperNote>
      </>
    );
  }
  const total = calls.reduce((s, c) => s + (secondsOrNone(c.duration_sec) ?? 0), 0);
  const stamps = calls.map((c) => c.timestamp).filter(Boolean).sort();
  const span = stamps.length ? `${stamps[0]} to ${stamps[stamps.length - 1]}` : "not recorded";
  const contacts = Object.entries(d.contacts);
  const shown = calls.slice(0, MAX_LOG_ROWS);
  return (
    <>
      <Heading text="Communications" note="from call detail records" />
      <Fields rows={[
        ["Calls on record", `${calls.length} across ${contacts.length} contact(s)`],
        ["Period covered", span],
        ["Total call time", fmtDuration(total)],
        ["Source file(s)", [...new Set(calls.map((c) => c.source_file))].sort().join(", ")],
      ]} />
      <PaperTable headers={["Contact", "Calls", "Total time", "First", "Last"]}
        aligns={["left", "right", "right", "left", "left"]} widths={[26, 9, 15, 25, 25]}
        mono={[false, true, true, true, true]}
        rows={[...contacts].sort((x, y) => y[1].calls - x[1].calls).map(([contact, s]) => [
          <B>{contact}</B>, String(s.calls), fmtDuration(s.seconds), s.first || "—", s.last || "—",
        ])} />
      <Heading text="Call log"
        note={calls.length > shown.length ? `most recent ${shown.length} of ${calls.length}` : `all ${calls.length}`} />
      <PaperTable headers={["Timestamp", "Direction", "Other party", "Duration", "Serving cell"]}
        aligns={["left", "left", "left", "right", "left"]} widths={[24, 14, 26, 13, 23]}
        mono={[true, false, false, true, true]}
        rows={shown.map((c) => [
          c.timestamp || "—",
          c.outgoing ? "outgoing" : "incoming",
          <B>{c.other}</B>,
          fmtDuration(c.duration_sec),
          c.tower_id ? String(c.tower_id) : "—",
        ])} />
    </>
  );
}

function Financial({ d }: { d: Dossier }) {
  const tx = d.transactions;
  if (!tx.length) {
    return (
      <>
        <Heading text="Financial activity" />
        <PaperNote>No financial records on file for this subject.</PaperNote>
      </>
    );
  }
  const parties = Object.values(d.counterparties);
  const sent = parties.reduce((s, p) => s + p.sent, 0);
  const received = parties.reduce((s, p) => s + p.received, 0);
  return (
    <>
      <Heading text="Financial activity" note="from transaction records" />
      <Fields rows={[
        ["Transactions on record", `${tx.length} with ${parties.length} counterparty(ies)`],
        ["Value out / in", `${fmtAmount(sent)} paid, ${fmtAmount(received)} received`],
        ["Source file(s)", [...new Set(tx.map((t) => t.source_file))].sort().join(", ")],
      ]} />
      <PaperTable headers={["Date", "Direction", "Counterparty", "Instrument", "Amount"]}
        aligns={["left", "left", "left", "left", "right"]} widths={[18, 13, 28, 21, 20]}
        mono={[true, false, false, false, true]}
        rows={tx.slice(0, MAX_LOG_ROWS).map((t) => [
          t.timestamp || "—",
          t.outgoing ? "paid" : "received",
          <B>{t.other}</B>,
          t.transaction_type || "—",
          <B>{fmtAmount(t.amount)}</B>,
        ])} />
      {tx.length > MAX_LOG_ROWS && (
        <PaperNote>{tx.length - MAX_LOG_ROWS} earlier transaction(s) not listed.</PaperNote>
      )}
    </>
  );
}

function Movement({ d }: { d: Dossier }) {
  const meetings = d.colocations;
  const notable = new Set(d.notable_pairs.map((p) => p.join(" ")));
  return (
    <>
      <Heading text="Movement and co-location" note="tower dumps — only the caller's own cell is located" />
      {!meetings.length ? (
        <PaperNote>No tower co-locations on file for this subject.</PaperNote>
      ) : (
        <>
          <PaperTable headers={["Time", "Also at this cell", "Tower", "Time apart", "Significance"]}
            aligns={["left", "left", "left", "right", "left"]} widths={[21, 24, 14, 12, 29]}
            mono={[true, false, true, true, false]}
            rows={meetings.slice(0, MAX_LOG_ROWS).map((m) => {
              const pair = [d.subject, m.other].sort().join(" ");
              return [
                pyDateTime(m.time_a) || "—",
                <B>{m.other}</B>,
                m.tower_id || "—",
                `${pyFixed(m.gap_minutes ?? 0, 0)} min`,
                notable.has(pair) ? <B>undocumented contact</B> : "corroborates a known link",
              ];
            })} />
          <PaperNote>
            Co-location places two handsets at one cell within a short window. It is proximity,
            not a meeting, and it is evidence only where the two parties have no documented
            contact already.
          </PaperNote>
        </>
      )}
    </>
  );
}

function Evidence({ d }: { d: Dossier }) {
  return (
    <>
      <Heading text="Evidence ledger" note={`${d.assertions.length} assertion(s), grouped by source and method`} />
      {!d.evidence.length ? (
        <PaperNote>No assertions recorded against this subject.</PaperNote>
      ) : (
        <>
          <PaperTable headers={["Concerning", "Claim", "Source", "Method", "Items", "Confidence"]}
            aligns={["left", "left", "left", "left", "right", "right"]}
            widths={[19, 15, 30, 18, 7, 11]}
            mono={[false, false, true, false, true, true]}
            rows={d.evidence.map((item) => {
              let window = "";
              if (item.first && item.last) {
                window = item.first === item.last ? item.first : `${item.first} – ${item.last}`;
              }
              let locator = item.locators.join(", ");
              if (item.count > item.locators.length && item.locators.length) locator += ", …";
              // Locator and period ride under the source as one grey line.
              const detail = [locator, window].filter(Boolean).join(" · ");
              return [
                <B>{item.other}</B>,
                item.predicate,
                <>
                  {item.source_ref}
                  {detail && <><br /><span className="paper-subline">{detail}</span></>}
                </>,
                METHOD_SHORT[item.method] ?? item.method_label,
                String(item.count),
                <span style={{ color: confidenceColour(item.confidence), fontWeight: 600 }}>
                  {pyFixed(item.confidence, 2)}
                </span>,
              ];
            })} />
          <PaperNote>
            Confidence is a property of the method, not of the subject: an analyst assertion
            scores 1.00, a CSV row 0.95, a case-file field 0.90, AI document extraction 0.70,
            free-text extraction 0.60, tower co-location 0.55 and an inference 0.35. Independent
            sources combine; repeated rows within one file do not.
          </PaperNote>
        </>
      )}
    </>
  );
}

