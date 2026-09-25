// Overview, the case file's state on one page, each finding with a way to
// the analysis behind it. Every sentence is worded in core.casefile.

import type { ReactNode } from "react";
import { useOverviewFacts } from "../queries";
import * as a from "../state/actions";
import { Button, ErrorLine, ScrollPage } from "../ui/Page";

/**
 * The two figures that count links by evidence tier carry that tier's mark,
 * as they do in the status bar. Matched on the label the API sends; a label
 * that stops matching simply loses the mark.
 */
function tierOf(label: string): string | null {
  if (/corroborated/i.test(label)) return "corroborated";
  if (/single[- ]source/i.test(label)) return "single";
  return null;
}

function Finding({ label, text, children }: {
  label: string;
  text: string | undefined;
  children?: ReactNode;
}) {
  return (
    <section className="finding-card">
      <h3 className="cap">{label}</h3>
      <p className="finding">{text}</p>
      {children && <div className="finding-action">{children}</div>}
    </section>
  );
}

export function OverviewView() {
  const facts = useOverviewFacts();
  const f = facts.data;
  return (
    <ScrollPage className="overview" about={
      "A snapshot of the case file's current state. Use the buttons to jump straight "
      + "to the analysis behind any figure."}>
      {facts.isError && <ErrorLine error={facts.error} />}
      <div className="stat-row">
        {(f?.cards ?? []).map((card) => {
          const tier = tierOf(card.label);
          return (
            <div key={card.label} className="stat-card">
              <div className="stat-head">
                <span className="stat-value mono">{card.value}</span>
                {tier && <i className={`stat-tier ${tier}`} aria-hidden="true" />}
              </div>
              <div className="stat-label cap">{card.label}</div>
            </div>
          );
        })}
      </div>

      <div className="finding-grid">
        <Finding label="Identity resolution" text={f?.resolution}>
          <Button onClick={() => a.openTab("resolution")}>Open Identity Resolution</Button>
        </Finding>
        <Finding label="Top disruption targets" text={f?.disruption}>
          <Button onClick={() => a.openTab("disruption")}>Open Network Disruption</Button>
        </Finding>
        <Finding label="Low-visibility brokers" text={f?.brokers} />
        <Finding label="Investigative leads" text={f?.leads}>
          <Button onClick={() => a.openTab("leads")}>Open Investigative Leads</Button>
        </Finding>
      </div>

      <div className="report-button">
        <Button primary onClick={() => a.openDialog({ kind: "report" })}>
          Generate full case report...
        </Button>
      </div>
    </ScrollPage>
  );
}
