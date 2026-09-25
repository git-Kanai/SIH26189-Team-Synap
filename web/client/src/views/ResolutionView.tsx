// Identity Resolution, the review queue. Nothing merges until the analyst
// decides, and every decision can be undone.

import { useEffect, useState } from "react";
import * as api from "../api";
import { useCandidates, useResolved } from "../queries";
import * as a from "../state/actions";
import { getState } from "../state/store";
import type { MergeCandidate, ResolvedIdentity } from "../types";
import { DataTable, type Column } from "../ui/DataTable";
import { pyFixed, pyPercent } from "../ui/format";
import { Button, ErrorLine, Note, ScrollPage, SectionLabel } from "../ui/Page";

const CANDIDATE_COLUMNS: Column<MergeCandidate>[] = [
  { header: "Record A", weight: 20, text: (c) => c.name_a },
  { header: "Record B", weight: 20, text: (c) => c.name_b },
  { header: "Score", weight: 11, text: (c) => `${pyFixed(c.score, 1)} bits`, mono: true,
    align: "right", fitContent: true,
    cellStyle: (c) => (c.strength === "strong" ? { color: "var(--tier-corroborated)" } : undefined) },
  { header: "Likelihood", weight: 12, text: (c) => pyPercent(c.probability), mono: true,
    align: "right", fitContent: true },
  { header: "Evidence", weight: 37, text: (c) => c.reasons.join("; "),
    render: (c) => (
      <ul className="reason-list">
        {c.reasons.map((reason, i) => <li key={i}>{reason}</li>)}
      </ul>
    ) },
];

const RESOLVED_COLUMNS: Column<ResolvedIdentity>[] = [
  { header: "Identity", weight: 30, text: (r) => r.name },
  { header: "Merged from", weight: 35, text: (r) => r.merged_from.join(", ") },
  { header: "Identifiers", weight: 35, text: (r) => r.identifiers },
];

export function ResolutionView() {
  const candidates = useCandidates();
  const resolved = useResolved();
  const [picked, setPicked] = useState<number | null>(null);
  const [pickedResolved, setPickedResolved] = useState<number | null>(null);
  const [opinion, setOpinion] = useState<string | null>(null);
  const queue = candidates.data ?? [];
  const current = picked !== null ? queue[picked] : undefined;

  // A refreshed queue is a different list; a stale row index would act on
  // the wrong pair.
  useEffect(() => setPicked(null), [candidates.data]);
  useEffect(() => setPickedResolved(null), [resolved.data]);
  useEffect(() => {
    if (candidates.data && candidates.data.length === 0) {
      a.say("No duplicate identities proposed — every record looks distinct.", 4000);
    }
  }, [candidates.data]);

  const selected = (): MergeCandidate | null => {
    const c = picked !== null ? queue[picked] : undefined;
    if (!c) {
      a.messageBox("Identity Resolution", "Select a proposed merge first.");
      return null;
    }
    return c;
  };

  const secondOpinion = async () => {
    const c = selected();
    if (!c || !(await a.requireAi())) return;
    setOpinion("Asking the model for a second opinion...");
    const { projection, k } = getState();
    try {
      const v = await api.adjudicate(c, projection, k);
      setOpinion(`Verdict: ${v.verdict.replaceAll("_", " ")} `
        + `(model confidence ${pyPercent(v.confidence)})\n\n${v.reasoning}`);
    } catch (err) {
      setOpinion(`Could not complete the request.\n\n${err instanceof Error ? err.message : err}`);
    }
  };

  return (
    <ScrollPage className="resolution" about={
      "Records that may describe the same person. Scored by probabilistic record "
      + "linkage (Fellegi-Sunter) over names, phonetics and hard identifiers such as "
      + "shared phone numbers. Nothing is merged until you decide — and every decision "
      + "is reversible, because merges are stored separately from the source data."}>
      {candidates.isError && <ErrorLine error={candidates.error} />}
      <SectionLabel>Proposed merges</SectionLabel>
      <DataTable label="Proposed merges" columns={CANDIDATE_COLUMNS} rows={queue}
        rowKey={(c) => `${c.id_a}|${c.id_b}`} selected={picked} onSelect={setPicked}
        empty={candidates.data
          ? "No duplicate identities proposed — every record looks distinct." : undefined} />
      <div className="decision-bar">
        <div className="decision-target">
          <span className="cap">Selected proposal</span>
          {current
            ? <span className="decision-pair">{current.name_a} <i>and</i> {current.name_b}</span>
            : <span className="decision-pair none">No proposal selected</span>}
        </div>
        <div className="decision-actions">
          <Button onClick={() => {
            const c = selected();
            if (c) void a.decideMerge(c, "accepted");
          }}>Merge selected</Button>
          <Button onClick={() => {
            const c = selected();
            if (c) void a.decideMerge(c, "rejected");
          }}>Not the same person</Button>
          <span className="decision-rule" aria-hidden="true" />
          <Button onClick={() => void secondOpinion()}>Ask AI for a second opinion</Button>
        </div>
      </div>
      {opinion !== null && <pre className="text-browser ai-opinion">{opinion}</pre>}

      <SectionLabel>Resolved identities</SectionLabel>
      <Note>Records already merged into a single identity.</Note>
      <DataTable label="Resolved identities" columns={RESOLVED_COLUMNS} rows={resolved.data ?? []}
        rowKey={(r) => r.name} selected={pickedResolved} onSelect={setPickedResolved}
        empty={resolved.data ? "No records have been merged yet." : undefined} />
      <div className="button-row">
        <Button onClick={() => {
          const r = pickedResolved !== null ? resolved.data?.[pickedResolved] : undefined;
          if (!r) {
            a.messageBox("Identity Resolution", "Select a resolved identity first.");
            return;
          }
          void a.undoMerge(r.name);
        }}>Undo selected merge</Button>
      </div>
    </ScrollPage>
  );
}
