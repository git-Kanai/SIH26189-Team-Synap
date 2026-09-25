// Network Disruption, Borgatti's key-player sets.

import type { CSSProperties } from "react";
import { useDisruption, useDisruptionSummary } from "../queries";
import * as a from "../state/actions";
import { useApp } from "../state/store";
import type { Disruption } from "../types";
import { DataTable, type Column } from "../ui/DataTable";
import { pyFixed, pyPercent } from "../ui/format";
import { Callout, ErrorLine, Note, ScrollPage, SectionLabel } from "../ui/Page";

type Step = NonNullable<Disruption["steps"]>[number];
type Reach = NonNullable<Disruption["reach"]>[number];

const REACH_COLUMNS: Column<Reach>[] = [
  { header: "#", weight: 7, text: (s) => String(s.rank), mono: true },
  { header: "Watch", weight: 31, text: (s) => s.node },
  { header: "New people reached", weight: 32, text: (s) => String(s.new_reach), mono: true, align: "right" },
  { header: "Cumulative coverage", weight: 30, text: (s) => pyPercent(s.coverage), mono: true, align: "right" },
];

const clamp01 = (x: number) => Math.max(0, Math.min(1, x));

/**
 * One arrest in the removal sequence. The bar is the fragmentation scale,
 * 0 to 1: the faint part is where the arrests before this one left it, the
 * solid part is what this one adds.
 */
function StepCard({ step, largestBefore, prior, active }: {
  step: Step;
  largestBefore: number | undefined;
  prior: number | undefined;
  active: boolean;
}) {
  const start = clamp01(prior ?? 0);
  const bar = {
    "--prior": `${start * 100}%`,
    "--gain": `${(clamp01(start + step.gain) - start) * 100}%`,
  } as CSSProperties;
  return (
    <li>
      <button type="button" className={`step ${active ? "active" : ""}`}
        title={`Open ${step.node}'s profile`}
        onClick={() => a.openProfile(step.node)}>
        <span className="step-hd">
          <span className="step-rk mono">{String(step.rank).padStart(2, "0")}</span>
          <span className="step-who">{step.node}</span>
        </span>
        <span className="step-res">
          <b className="mono">{step.components_after}</b> groups after · largest group{" "}
          <b className="mono">
            {largestBefore !== undefined && `${largestBefore} → `}
            {step.largest_component_after}
          </b>
        </span>
        <span className="step-gain">
          <span className="cap">Fragmentation gain</span>
          <b className="mono">+{pyFixed(step.gain, 3)}</b>
        </span>
        <span className="step-bar" style={bar} aria-hidden="true"><i /></span>
      </button>
    </li>
  );
}

export function DisruptionView() {
  const k = useApp((s) => s.k);
  const disruption = useDisruption();
  const summary = useDisruptionSummary();
  const steps = disruption.data?.steps ?? [];
  const baseline = disruption.data?.baseline;

  // Where each step starts from: the baseline for the first arrest, the
  // previous step's result for every one after it.
  let largest = baseline?.largest_component;
  let fragmentation = baseline?.fragmentation;
  const cards = steps.map((step, i) => {
    const card = (
      <StepCard key={`${step.rank}|${step.node}`} step={step} active={i === 0}
        largestBefore={largest} prior={fragmentation} />
    );
    largest = step.largest_component_after;
    fragmentation = fragmentation !== undefined ? fragmentation + step.gain : undefined;
    return card;
  });

  return (
    <ScrollPage className="disruption" about={
      "Which arrests actually break this network. This is the Key Player Problem "
      + "(Borgatti): the best set of people to remove is usually not the top individuals "
      + "by centrality, because the second-most-central person often sits on the same "
      + "paths as the first. Solved greedily, maximising fragmentation at each step."}>
      {disruption.isError && <ErrorLine error={disruption.error} />}
      <div className="control-row kpp-control">
        <label htmlFor="kpp-size" className="cap">Target set size</label>
        <input id="kpp-size" className="spin" type="number" min={1} max={10} value={k}
          onChange={(e) => {
            const value = Number(e.target.value);
            if (Number.isFinite(value) && value >= 1) a.setK(value);
          }} />
      </div>
      <Callout>{summary.data?.text ?? ""}</Callout>

      <SectionLabel>Removal sequence (KPP-Neg)</SectionLabel>
      <Note>Each step shows what that arrest buys on top of the ones before it.</Note>
      <ol className="step-list" aria-label="Removal sequence">{cards}</ol>

      <SectionLabel>Maximum reach (KPP-Pos)</SectionLabel>
      <Note>
        Who to place under surveillance to observe the most of the network through direct contact.
      </Note>
      <DataTable label="Maximum reach" columns={REACH_COLUMNS}
        rows={steps.length ? disruption.data?.reach ?? [] : []}
        empty={disruption.data ? "No reach set to show." : undefined}
        rowKey={(s) => `${s.rank}|${s.node}`} />
    </ScrollPage>
  );
}
