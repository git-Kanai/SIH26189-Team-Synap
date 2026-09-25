// Evidence Ledger, every link as a claim with a source, a method and a
// confidence. A click on a line in the canvas lands here, on that link.

import { useEffect, useRef, type ReactNode } from "react";
import { useLinkRows, usePairEvidence } from "../queries";
import * as a from "../state/actions";
import { setState, useApp } from "../state/store";
import type { LinkRow, PairEvidence } from "../types";
import { DataTable, type Column } from "../ui/DataTable";
import { pyFixed } from "../ui/format";
import { Button, ErrorLine, ScrollPage, SectionLabel } from "../ui/Page";

const TIER_LABEL: Record<string, string> = {
  corroborated: "Corroborated",
  single_source: "Single source",
  hypothesis: "Hypothesis",
};

/** The tier's class suffix, the same line style the canvas legend draws. */
const TIER_CLASS: Record<string, string> = {
  corroborated: "corroborated",
  single_source: "single",
  hypothesis: "hypothesis",
};

/** A status in its tier's colour, behind a swatch of the tier's line. */
function TierTag({ tier, children }: { tier: string; children: ReactNode }) {
  return (
    <span className={`tier-tag ${TIER_CLASS[tier] ?? "unknown"}`}>
      <i className="tier-line" aria-hidden="true" />
      <span>{children}</span>
    </span>
  );
}

const COLUMNS: Column<LinkRow>[] = [
  { header: "From", weight: 15, text: (r) => r.u },
  { header: "To", weight: 14, text: (r) => r.v },
  { header: "Relation", weight: 12, text: (r) => r.relation },
  { header: "Confidence", weight: 10, text: (r) => pyFixed(r.confidence, 2), mono: true, align: "right" },
  { header: "Status", weight: 21, text: (r) => r.status,
    render: (r) => <TierTag tier={r.tier}>{r.status}</TierTag> },
  { header: "Sources", weight: 28, text: (r) => r.sources, tip: (r) => r.source_keys.join("\n") },
];

function PairHead({ row, tier }: { row: LinkRow; tier?: string }) {
  return (
    <div className="ev-head">
      <div className="ev-pair">{`${row.u} — ${row.v}`}</div>
      {tier && <TierTag tier={tier}>{TIER_LABEL[tier] ?? tier}</TierTag>}
    </div>
  );
}

/** `_on_evidence_row_clicked`, laid out: the same sentences, in sections. */
function Detail({ row, evidence, error }: {
  row: LinkRow;
  evidence: PairEvidence | undefined;
  error: Error | null;
}) {
  if (row.tier === "hypothesis") {
    const shared = row.common_neighbors;
    return (
      <>
        <PairHead row={row} tier="hypothesis" />
        <p className="ev-warning">PREDICTED LINK — no evidence on record.</p>
        <p className="ev-text">
          {"This link does not exist in any source. It is inferred because the two "
            + `share ${shared.length} associates: ${shared.join(", ")}.`}
        </p>
        <p className="ev-text">Treat as a lead to investigate, not as a finding.</p>
      </>
    );
  }
  if (error) {
    return (
      <>
        <PairHead row={row} />
        <p className="ev-text error">{error.message}</p>
      </>
    );
  }
  if (!evidence) {
    return (
      <>
        <PairHead row={row} />
        <p className="ev-empty">Loading evidence…</p>
      </>
    );
  }
  const shown = evidence.assertions.slice(0, 40);
  return (
    <>
      <PairHead row={row} />
      <dl className="ev-figures">
        <div>
          <dt className="cap">Combined confidence</dt>
          <dd>
            <span className="mono ev-figure">{pyFixed(evidence.confidence, 2)}</span>
            <TierTag tier={evidence.tier}>{TIER_LABEL[evidence.tier] ?? evidence.tier}</TierTag>
          </dd>
        </div>
        <div>
          <dt className="cap">Independent sources</dt>
          <dd><span className="mono ev-figure">{evidence.sources.length}</span></dd>
        </div>
      </dl>
      <h4 className="cap ev-claims-label">Claims on record</h4>
      <ul className="ev-claims">
        {shown.map((c, i) => (
          <li key={i}>
            <div className="ev-claim">
              {c.predicate} — {c.source_ref}
              {c.locator && <span className="ev-locator"> ({c.locator})</span>}
            </div>
            <div className="ev-claim-meta">
              method: {c.method_label}, confidence{" "}
              <span className="mono">{pyFixed(c.confidence, 2)}</span>
              {c.verification !== "unverified" && (
                <span className={`ev-verdict ${c.verification}`}>{c.verification}</span>
              )}
            </div>
          </li>
        ))}
      </ul>
      {evidence.assertions.length > 40 && (
        <p className="ev-more">... and {evidence.assertions.length - 40} more claims</p>
      )}
      <p className="ev-foot">
        Confidence combines sources with a noisy-OR: repeated rows within one file count
        once, but independent sources reinforce each other.
      </p>
    </>
  );
}

export function EvidenceView() {
  const rows = useLinkRows();
  const pair = useApp((s) => s.evidencePair);
  const list = rows.data ?? [];
  const index = pair ? list.findIndex((r) =>
    (r.u === pair[0] && r.v === pair[1]) || (r.u === pair[1] && r.v === pair[0])) : -1;
  const row = index >= 0 ? list[index] : undefined;
  const evidence = usePairEvidence(
    row && row.tier !== "hypothesis" ? row.u : null,
    row && row.tier !== "hypothesis" ? row.v : null);
  const tableRef = useRef<HTMLDivElement>(null);

  // A link picked on the canvas is brought into view.
  useEffect(() => {
    if (index < 0) return;
    tableRef.current?.querySelector(`tbody tr:nth-child(${index + 1})`)
      ?.scrollIntoView({ block: "nearest" });
  }, [index]);

  const verify = (state: string) => {
    if (!pair) {
      a.messageBox("Evidence", "Select a link first.");
      return;
    }
    void a.verifyLink(pair[0], pair[1], state);
  };

  return (
    <ScrollPage className="evidence-view" about={
      "Every link in the network is a claim with a source, a method and a confidence — "
      + "not a bare fact. Corroborated links are supported by two or more independent "
      + "sources; single-source links rest on one unverified claim. Select a link to see "
      + "exactly which document or record produced it."}>
      {rows.isError && <ErrorLine error={rows.error} />}
      <SectionLabel>All links</SectionLabel>
      <div ref={tableRef}>
        <DataTable label="All links" columns={COLUMNS} rows={list}
          rowKey={(r) => `${r.u}|${r.v}`}
          empty={rows.data ? "No links in the current view." : undefined}
          selected={index >= 0 ? index : null}
          onSelect={(i) => setState({ evidencePair: [list[i].u, list[i].v] })} />
      </div>
      <SectionLabel>Evidence for selected link</SectionLabel>
      <div className="ev-card">
        <div className="evidence-detail" aria-live="polite">
          {row
            ? <Detail row={row} evidence={evidence.data}
                error={evidence.isError ? evidence.error : null} />
            : <p className="ev-empty">Select a link above to see its evidence.</p>}
        </div>
        <div className="ev-actions">
          <Button onClick={() => verify("confirmed")}>Mark verified</Button>
          <Button onClick={() => verify("rejected")}>Mark disproved</Button>
          <Button onClick={() => verify("unverified")}>Clear verification</Button>
        </div>
      </div>
    </ScrollPage>
  );
}
