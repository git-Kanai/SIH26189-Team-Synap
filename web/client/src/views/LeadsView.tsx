// Investigative Leads, connections the data implies but does not record.
// Hypotheses to check, never findings.

import { useEffect, useState } from "react";
import { useLeads } from "../queries";
import * as a from "../state/actions";
import { useApp } from "../state/store";
import type { Lead } from "../types";
import { DataTable, type Column } from "../ui/DataTable";
import { pyFixed, pyPercent } from "../ui/format";
import { Button, ErrorLine, Note, ScrollPage } from "../ui/Page";

const COLUMNS: Column<Lead>[] = [
  { header: "Person A", weight: 21, text: (l) => l.u },
  { header: "Person B", weight: 21, text: (l) => l.v },
  { header: "Shared associates", weight: 30, text: (l) => l.common_neighbors.join(", ") },
  { header: "Strength", weight: 14, text: (l) => pyFixed(l.adamic_adar, 2), mono: true, align: "right" },
  { header: "Overlap", weight: 14, text: (l) => pyPercent(l.jaccard), mono: true, align: "right" },
];

export function LeadsView() {
  const leads = useLeads();
  const shown = useApp((s) => s.projection.hypotheses);
  const [picked, setPicked] = useState<number | null>(null);
  useEffect(() => setPicked(null), [leads.data]);

  return (
    <ScrollPage className="leads" about={
      "Connections the data implies but does not record. Scored with Adamic-Adar, "
      + "which weights each shared associate by how connected that associate is — "
      + "sharing an obscure contact is far more telling than both knowing someone "
      + "everyone knows. These are hypotheses to check, never findings."}>
      {leads.isError && <ErrorLine error={leads.error} />}
      <div className="leads-bar">
        {/* The same lens as the menu row's Predicted switch. */}
        <label className="lens-chip lens-toggle leads-toggle"
          title="Overlay links predicted from shared associates">
          <i className="hyp-line" aria-hidden="true" />
          <span>Show predicted links on the graph</span>
          <input type="checkbox" className="switch" checked={shown}
            onChange={a.toggleHypotheses} />
        </label>
      </div>
      <DataTable label="Investigative leads" columns={COLUMNS} rows={leads.data ?? []}
        rowKey={(l) => `${l.u}|${l.v}`} selected={picked} onSelect={setPicked}
        empty={leads.data ? "No investigative leads in the current view." : undefined}
        onRowClick={(l) => a.inspect(l.u)} />
      <div className="confirm-row">
        <Button onClick={() => {
          const lead = picked !== null ? leads.data?.[picked] : undefined;
          if (!lead) {
            a.messageBox("Leads", "Select a lead first.");
            return;
          }
          void a.confirmLead(lead);
        }}>Confirm as a real link</Button>
        <Note>
          Confirming a lead records it as an analyst-asserted link, which is evidence you
          created — it is logged in the evidence ledger as such.
        </Note>
      </div>
    </ScrollPage>
  );
}
