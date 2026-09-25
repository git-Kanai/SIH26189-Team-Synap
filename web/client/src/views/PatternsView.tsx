// Suspicious Patterns, recommended actions, frequency spikes, financial
// outliers and structural bridges, one page that scrolls as a unit.

import { useBridges, usePatterns } from "../queries";
import * as a from "../state/actions";
import type { Bridge, Patterns, Recommendation } from "../types";
import { DataTable, type Column } from "../ui/DataTable";
import { pyFixed, pyFloat, pyGrouped } from "../ui/format";
import { ErrorLine, ScrollPage, SectionLabel } from "../ui/Page";

// Priority is a severity, drawn as a stripe and a small label rather than a
// coloured word: High is the one genuine alarm on the page, Medium borrows
// the single-source amber, Low stays quiet. Anything else reads as Low.
const PRIORITY_CLASS: Record<string, string> = {
  High: "sev-high", Medium: "sev-medium", Low: "sev-low",
};

type Spike = Patterns["frequency_spikes"][number];
type Outlier = Patterns["financial_outliers"][number];

const SPIKE_COLUMNS: Column<Spike>[] = [
  { header: "Pair", weight: 34, text: (f) => f.pair.join(" ↔ ") },
  { header: "Date", weight: 15, text: (f) => String(f.date), mono: true },
  { header: "Calls that day", weight: 17, text: (f) => String(f.count), mono: true, align: "right" },
  { header: "Baseline avg/day", weight: 20, text: (f) => pyFloat(f.baseline_mean), mono: true, align: "right" },
  { header: "Z-score", weight: 14, text: (f) => pyFloat(f.z_score), mono: true, align: "right" },
];

const OUTLIER_COLUMNS: Column<Outlier>[] = [
  { header: "From", weight: 24, text: (f) => f.from ?? "" },
  { header: "To", weight: 24, text: (f) => f.to ?? "" },
  { header: "Amount", weight: 16, text: (f) => pyGrouped(f.amount, 2), mono: true, align: "right" },
  { header: "Date", weight: 15, text: (f) => f.date ?? "Unknown", mono: true },
  { header: "Reason", weight: 21, text: (f) => f.reason },
];

const BRIDGE_COLUMNS: Column<Bridge>[] = [
  { header: "Entity", weight: 52, text: (b) => b.name },
  { header: "Connections", weight: 24, text: (b) => String(b.degree), mono: true, align: "right" },
  { header: "Betweenness", weight: 24, text: (b) => pyFixed(b.betweenness, 3), mono: true, align: "right" },
];

export function PatternsView() {
  const patterns = usePatterns();
  const bridges = useBridges();
  const p = patterns.data;
  const recs = p?.recommendations ?? [];

  return (
    <ScrollPage className="patterns" about={
      "Frequency spikes and financial outliers are computed from imported "
      + "CDR/financial sources (File > Import Data Source). Structural bridges "
      + "come from the current network graph."}>
      {patterns.isError && <ErrorLine error={patterns.error} />}

      {p && (
        <div className="pattern-tally" aria-label="Findings on this page">
          <Tally label="Recommendations" n={recs.length} />
          <Tally label="High priority" n={recs.filter((r) => r.priority === "High").length}
            className={recs.some((r) => r.priority === "High") ? "sev-high" : undefined} />
          <Tally label="Frequency spikes" n={p.frequency_spikes.length} />
          <Tally label="Financial outliers" n={p.financial_outliers.length} />
          {bridges.data && <Tally label="Structural bridges" n={bridges.data.length} />}
        </div>
      )}

      <SectionLabel>Recommended Actions</SectionLabel>
      <p className="sub-header">
        Synthesized from the signals below — each recommendation states the exact metric
        behind it. Rule-based heuristics, not a trained model (see note below).
      </p>
      {p && !recs.length && <p className="empty-note">No recommendations — nothing flagged yet.</p>}
      {recs.length > 0 && (
        <ol className="rec-list" aria-label="Recommended Actions">
          {recs.map((r, i) => <RecommendationCard key={`${i}|${r.title}`} rec={r} />)}
        </ol>
      )}

      <SectionLabel>Frequency Spikes</SectionLabel>
      <DataTable label="Frequency Spikes" columns={SPIKE_COLUMNS} rows={p?.frequency_spikes ?? []}
        rowKey={(f, i) => `${i}|${f.pair.join()}`}
        empty="No frequency spikes detected."
        onRowClick={(f) => a.openProfile(f.pair[0])} />

      <SectionLabel>Financial Outliers</SectionLabel>
      <DataTable label="Financial Outliers" columns={OUTLIER_COLUMNS} rows={p?.financial_outliers ?? []}
        rowKey={(f, i) => `${i}|${f.from}|${f.to}`}
        empty="No financial outliers detected."
        onRowClick={(f) => f.from && a.openProfile(f.from)} />

      <SectionLabel>Structural Bridges</SectionLabel>
      <p className="sub-header">
        Entities whose removal would split the network into disconnected pieces — often worth
        a closer look.
      </p>
      <DataTable label="Structural Bridges" columns={BRIDGE_COLUMNS} rows={bridges.data ?? []}
        rowKey={(b) => b.name}
        empty="No structural bridges in the current network."
        onRowClick={(b) => a.openProfile(b.name)} />
    </ScrollPage>
  );
}

function Tally({ n, label, className }: { n: number; label: string; className?: string }) {
  return (
    <span className={`tally ${className ?? ""}`}>
      <span className="cap">{label}</span>
      <b className="mono">{n}</b>
    </span>
  );
}

/**
 * One recommendation: severity, the issue, the metric behind it, and what to
 * do. A card rather than a four-column row, because three of the four are
 * sentences and a table gave each of them a quarter of the width.
 */
function RecommendationCard({ rec }: { rec: Recommendation }) {
  const sev = PRIORITY_CLASS[rec.priority] ?? "sev-low";
  const open = rec.entity ? () => a.openProfile(rec.entity!) : undefined;
  const body = (
    <>
      <span className="rec-head">
        <span className="sev-chip">{rec.priority}</span>
        <span className="rec-title">{rec.title}</span>
      </span>
      <span className="rec-line">
        <span className="cap">Why</span>
        <span className="rec-why">{rec.justification}</span>
      </span>
      <span className="rec-line">
        <span className="cap">Action</span>
        <span className="rec-action">{rec.action}</span>
      </span>
    </>
  );
  return (
    <li className={`rec-card ${sev}`}>
      {open ? (
        <button type="button" className="rec-body" onClick={open}
          title={`Open ${rec.entity}'s profile`}>{body}</button>
      ) : (
        <div className="rec-body">{body}</div>
      )}
    </li>
  );
}
