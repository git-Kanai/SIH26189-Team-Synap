// Network Timeline, what the investigation knew, year by year. The slider
// rewinds the canvas to the network as known at the end of that year.

import type { CSSProperties } from "react";
import { useTimeline } from "../queries";
import * as a from "../state/actions";
import { useApp } from "../state/store";
import type { Timeline } from "../types";
import { DataTable, type Column } from "../ui/DataTable";
import { ErrorLine, Note, ScrollPage, SectionLabel } from "../ui/Page";

type Growth = Timeline["growth"][number];
type Succession = Timeline["succession"][number];

const GROWTH_COLUMNS: Column<Growth>[] = [
  { header: "Year", weight: 14, text: (g) => String(g.year), mono: true },
  { header: "People", weight: 16, text: (g) => String(g.nodes), mono: true, align: "right" },
  { header: "Links", weight: 15, text: (g) => String(g.edges), mono: true, align: "right" },
  { header: "New people", weight: 19, text: (g) => `+${g.new_nodes}`, mono: true, align: "right" },
  { header: "New links", weight: 19, text: (g) => `+${g.new_edges}`, mono: true, align: "right" },
  { header: "Groups", weight: 17, text: (g) => String(g.components), mono: true, align: "right" },
];

const SUCCESSION_COLUMNS: Column<Succession>[] = [
  { header: "Year", weight: 10, text: (e) => String(e.year), mono: true },
  { header: "Departed", weight: 22, text: (e) => e.departed },
  { header: "Successor", weight: 22, text: (e) => e.successor },
  { header: "What changed", weight: 46, text: (e) => e.summary },
];

export function TimelineView() {
  const timeline = useTimeline();
  const year = useApp((s) => s.year);
  const years = (timeline.data?.slices ?? []).map((s) => s.year);
  const last = years.length - 1;
  // The slider rests at the latest year, as the desktop's does.
  const index = year !== null && years.includes(year) ? years.indexOf(year) : Math.max(0, last);

  return (
    <ScrollPage className="timeline" about={
      "The network as it was known at the end of each year, built cumulatively. "
      + "Use the slider to rewind the graph; succession candidates below flag where "
      + "one person's brokerage rose as another dropped out of the picture."}>
      {timeline.isError && <ErrorLine error={timeline.error} />}
      <div className={`control-row year-control ${years.length > 1 ? "has-ticks" : ""}`}>
        <label htmlFor="timeline-year" className="cap">Show network as of:</label>
        <div className="year-slider grow">
          <input id="timeline-year" type="range" min={0} max={Math.max(0, last)}
            step={1} value={index} list="timeline-ticks" disabled={!years.length}
            style={{ "--fill": last > 0 ? `${(index / last) * 100}%` : "0%" } as CSSProperties}
            onChange={(e) => a.setYear(years[Number(e.target.value)] ?? null)} />
          <datalist id="timeline-ticks">
            {years.map((y, i) => <option key={y} value={i} />)}
          </datalist>
          {years.length > 1 && (
            <div className="year-ticks" aria-hidden="true">
              {years.map((y, i) => (
                <span key={y} className={i === index ? "on" : undefined}
                  style={{ left: `calc(5.5px + (100% - 11px) * ${i / last})` }}>{y}</span>
              ))}
            </div>
          )}
        </div>
        <b className="year-label mono">{years.length ? years[index] : "—"}</b>
        <button type="button" className="push" onClick={() => a.setYear(null)}>Show all years</button>
      </div>

      <SectionLabel>Growth by year</SectionLabel>
      <DataTable label="Growth by year" columns={GROWTH_COLUMNS} rows={timeline.data?.growth ?? []}
        rowKey={(g) => String(g.year)} empty="No years on record yet." />

      <SectionLabel>Possible role succession</SectionLabel>
      <Note>
        Reported only where someone left the picture, another person's brokerage rose in
        the same step, and the two shared contacts. A pattern to verify, not a conclusion.
      </Note>
      <DataTable label="Possible role succession" columns={SUCCESSION_COLUMNS}
        rows={timeline.data?.succession ?? []}
        rowKey={(e, i) => `${i}|${e.departed}`}
        empty="No possible role succession in the network as known." />
    </ScrollPage>
  );
}
