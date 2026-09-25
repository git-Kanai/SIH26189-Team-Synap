// Movement & Meetings, what the tower data says about who was where.
//
// A co-location is two people, one tower, a few minutes apart, so the detail
// is drawn at that resolution: a minute-scale strip with exactly those two
// pings, labelled in place. Geography stays text, because a tower covers a
// neighbourhood and a dot on a map would claim a precision the data lacks.

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { DESKTOP_DPR } from "../canvas/transform";
import { DOT_RADIUS, ENTITY_PALETTE, STRIP } from "../generated/movement";
import { useMovement } from "../queries";
import type { Encounter, Ping } from "../types";
import { DataTable, type Column } from "../ui/DataTable";
import { clockTime, crc32, dayMonthYear, minuteStamp, naiveSeconds, pyFixed } from "../ui/format";
import { ErrorLine, ScrollPage } from "../ui/Page";

/** `entity_color`: stable per person, by CRC-32 rather than a salted hash. */
export function entityColor(name: string): string {
  return ENTITY_PALETTE[crc32(name ?? "") % ENTITY_PALETTE.length];
}

/** A name with its strip colour beside it, the colour is a key, not the text. */
function person(name: string) {
  return (
    <>
      <i className="person-dot" style={{ background: entityColor(name) }} aria-hidden="true" />
      {name}
    </>
  );
}

const ENCOUNTER_COLUMNS: Column<Encounter>[] = [
  { header: "Person A", weight: 22, text: (e) => e.a, render: (e) => person(e.a) },
  { header: "Person B", weight: 22, text: (e) => e.b, render: (e) => person(e.b) },
  { header: "When", weight: 21, text: (e) => minuteStamp(e.time_a), mono: true },
  { header: "Apart", weight: 11, text: (e) => `${pyFixed(e.distance_km * 1000, 0)} m`, mono: true, align: "right" },
  { header: "Time gap", weight: 11, text: (e) => `${pyFixed(e.gap_minutes, 0)} min`, mono: true, align: "right" },
  { header: "Tower", weight: 13, text: (e) => String(e.tower_id || "unknown"), mono: true },
];

const PING_COLUMNS: Column<Ping>[] = [
  { header: "Person", weight: 26, text: (p) => p.entity, render: (p) => person(p.entity) },
  { header: "When", weight: 26, text: (p) => minuteStamp(p.time), mono: true },
  { header: "Tower", weight: 18, text: (p) => String(p.tower_id || "unknown"), mono: true },
  { header: "Source", weight: 30, text: (p) => p.source_file, mono: true },
];

export function MovementView() {
  const movement = useMovement();
  const [picked, setPicked] = useState<number | null>(0);
  const data = movement.data;
  const encounters = data?.notable ?? [];
  const pings = [...(data?.pings ?? [])].sort((x, y) => (x.time < y.time ? -1 : x.time > y.time ? 1 : 0));

  // A fresh result selects its first meeting, as the desktop's populate does.
  useEffect(() => setPicked(data?.notable.length ? 0 : null), [data]);

  let hint: string | null = null;
  if (data && !data.pings.length) {
    hint = "No phone location data has been imported yet, so there is nothing to place "
      + "on a timeline. Import a CDR source whose file includes tower_id, tower_lat "
      + "and tower_lon columns — information/cdr_tower_sample.csv is a worked "
      + "example — via File → Import Data Source.";
  } else if (data && !encounters.length) {
    hint = `${data.pings.length} located call(s) found, but no undocumented meetings: everyone `
      + "who shared a tower already has a call, transaction or shared case linking "
      + "them, so their being in the same place is already explained.";
  }

  return (
    <ScrollPage className="movement" about={
      "Where phone records place people, and who was in the same place at the same "
      + "time. A tower covers a neighbourhood, so “same tower” means nearby, "
      + "not a precise spot — and only the caller of each record is located, never "
      + "the person they rang."}>
      {movement.isError && <ErrorLine error={movement.error} />}
      {hint && <div className="movement-hint">{hint}</div>}
      <h3 className="bold-label">Possible undocumented meetings</h3>
      <p className="explain">
        Two people placed near each other with no call, transaction or shared case linking
        them. Select one to see it in detail.
      </p>
      <DataTable label="Possible undocumented meetings" dense columns={ENCOUNTER_COLUMNS}
        rows={encounters} rowKey={(e, i) => `${i}|${e.a}|${e.b}`}
        empty={data ? "No possible undocumented meetings." : undefined}
        height={220} minHeight={140} selected={picked} onSelect={setPicked} />
      {encounters.length > 0 && (
        <EncounterStrip event={picked !== null ? encounters[picked] ?? null : null} />
      )}
      <h3 className="bold-label spaced">All located phone activity</h3>
      <DataTable label="All located phone activity" dense columns={PING_COLUMNS}
        rows={pings} rowKey={(p, i) => `${i}|${p.entity}|${p.time}`}
        empty={data ? "No located phone activity on record." : undefined}
        height={260} minHeight={180} />
    </ScrollPage>
  );
}

// ---------------------------------------------------------------------------

/** `EncounterStrip.layout_for`, in desktop pixels. */
export function stripLayout(event: Encounter, width: number) {
  const x0 = STRIP.GUTTER;
  const x1 = Math.max(x0 + 40, width - STRIP.RIGHT_PAD);
  let start = naiveSeconds(event.time_a);
  let end = naiveSeconds(event.time_b);
  if (end < start) [start, end] = [end, start];
  // Identical timestamps would give a zero-width axis; a minute floor also
  // stops a 30-second gap rendering as two touching dots.
  const span = Math.max(end - start, 60);
  const pad = span * 0.35;
  const axisStart = start - pad;
  const axisSpan = span + 2 * pad;
  const xFor = (t: number) => x0 + ((t - axisStart) / axisSpan) * (x1 - x0);
  const rows = [[event.a, event.time_a], [event.b, event.time_b]].map(([name, when], i) => ({
    name,
    color: entityColor(name),
    y: STRIP.TOP + i * STRIP.ROW_GAP,
    x: xFor(naiveSeconds(when)),
    time: clockTime(when),
  }));
  return {
    x0, x1, rows,
    bracket: {
      x0: Math.min(...rows.map((r) => r.x)),
      x1: Math.max(...rows.map((r) => r.x)),
      y: STRIP.TOP + rows.length * STRIP.ROW_GAP - 6,
      label: `${pyFixed(event.gap_minutes, 0)} min apart  ·  ${pyFixed(event.distance_km * 1000, 0)} m apart`,
    },
    header: `Tower ${event.tower_id || "unknown"}  ·  ${dayMonthYear(event.time_a)}`,
  };
}

/** The label's box is at least 140 wide, centred on the bracket once wider. */
function bracketCentre(x0: number, x1: number): number {
  return x0 - 60 + Math.max(140, x1 - x0 + 120) / 2;
}

// 9pt at 144 DPI, in desktop pixels, the strip's own units.
const PT9 = 18;

// The drawn band of the strip, in the same units: from just above the first
// row's dot to just below the bracket's label. The header that used to sit
// above it is HTML now, so the band starts where the rows do.
const VIEW_TOP = 28;
const VIEW_HEIGHT = 132;

function EncounterStrip({ event }: { event: Encounter | null }) {
  const host = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);

  useLayoutEffect(() => {
    const el = host.current;
    if (!el) return;
    // The layout is the desktop's, in desktop pixels; one CSS pixel is
    // DESKTOP_DPR of them.
    const measure = () => setWidth(Math.max(1, el.clientWidth * DESKTOP_DPR));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const layout = event ? stripLayout(event, width) : null;

  return (
    <div ref={host} className="encounter-strip">
      {!layout && (
        <p className="strip-hint">Select a meeting above to see exactly what happened.</p>
      )}
      {layout && (
        <>
          <div className="strip-head">
            <span className="cap">Selected meeting</span>
            <span className="strip-title">{layout.header}</span>
          </div>
          <svg viewBox={`0 ${VIEW_TOP} ${width} ${VIEW_HEIGHT}`} width="100%"
            height={VIEW_HEIGHT / DESKTOP_DPR} role="img"
            aria-label={`${layout.header}. ${layout.bracket.label}`}>
            {layout.rows.map((row) => (
              <g key={row.name + row.y}>
                <line x1={Math.trunc(layout.x0)} y1={Math.trunc(row.y)} x2={Math.trunc(layout.x1)}
                  y2={Math.trunc(row.y)} className="strip-track" strokeDasharray="4 3" />
                <text x={STRIP.GUTTER - 10} y={row.y} textAnchor="end" dominantBaseline="central"
                  fontSize={PT9} className="strip-text">{row.name}</text>
                <circle cx={row.x} cy={row.y} r={DOT_RADIUS} fill={row.color} className="strip-dot" />
                <text x={row.x + 12} y={row.y} dominantBaseline="central" fontSize={PT9}
                  className="strip-sub">{row.time}</text>
              </g>
            ))}
            <g className="strip-bracket" strokeWidth={1.6} fill="none">
              <line x1={Math.trunc(layout.bracket.x0)} y1={Math.trunc(layout.rows[0].y)}
                x2={Math.trunc(layout.bracket.x0)} y2={Math.trunc(layout.bracket.y)} />
              <line x1={Math.trunc(layout.bracket.x1)} y1={Math.trunc(layout.rows[0].y)}
                x2={Math.trunc(layout.bracket.x1)} y2={Math.trunc(layout.bracket.y)} />
              <line x1={Math.trunc(layout.bracket.x0)} y1={Math.trunc(layout.bracket.y)}
                x2={Math.trunc(layout.bracket.x1)} y2={Math.trunc(layout.bracket.y)} />
            </g>
            <text x={bracketCentre(layout.bracket.x0, layout.bracket.x1)} y={layout.bracket.y + 14}
              textAnchor="middle" dominantBaseline="central" fontSize={PT9}
              className="strip-bracket-label" style={{ whiteSpace: "pre" }}>
              {layout.bracket.label}
            </text>
          </svg>
        </>
      )}
    </div>
  );
}
