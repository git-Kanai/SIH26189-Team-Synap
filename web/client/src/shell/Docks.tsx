// The dockable panels: the Entity Inspector on the right, and the Entities
// list and Analysis Log sharing the bottom slot.

import { Fragment, useEffect, useMemo, useReducer } from "react";
import { entityGlyph } from "../generated/icons";
import { Icon } from "../Icon";
import { useEntities, useEntity, useNodes, useOverview } from "../queries";
import * as a from "../state/actions";
import { setState, useApp, type PanelKey } from "../state/store";
import type { AssociateRow, EntityRow, NodeRow, ProfileRow } from "../types";
import { DataTable, type Column } from "../ui/DataTable";
import { pyFixed } from "../ui/format";
import { PhotoFrame } from "../ui/PhotoFrame";
import { typeVar } from "./Navigator";

/** A dock's header: its caption in small capitals, and a close button. */
export function DockTitle({ title, panel }: { title: string; panel: PanelKey }) {
  return (
    <div className="dock-title">
      <span className="cap">{title}</span>
      <span className="spacer" />
      <button type="button" className="dock-button" title="Close" aria-label={`Close ${title}`}
        onClick={() => a.togglePanel(panel, false)}>
        <Icon name="close" size={10} />
      </button>
    </div>
  );
}

function useNodeIndex(): Map<string, NodeRow> {
  const nodes = useNodes();
  return useMemo(() => new Map((nodes.data ?? []).map((n) => [n.name, n])), [nodes.data]);
}

type PropertyRow = Extract<ProfileRow, { kind: "row" }>;

/** The engine's property rows, grouped under their section headings. */
function groupRows(rows: ProfileRow[]): { title: string; rows: PropertyRow[] }[] {
  const groups: { title: string; rows: PropertyRow[] }[] = [];
  for (const row of rows) {
    if (row.kind === "section") groups.push({ title: row.title, rows: [] });
    else if (groups.length) groups[groups.length - 1].rows.push(row);
    else groups.push({ title: "", rows: [row] });
  }
  return groups.filter((g) => g.rows.length);
}

const TIER_INK: Record<string, string> = {
  corroborated: "var(--tier-corroborated)",
  single_source: "var(--tier-single)",
  hypothesis: "var(--tier-hypothesis)",
};

// ---------------------------------------------------------------------------

/**
 * Who this is, where they sit in the network and who they are tied to,
 * around thirty facts, every one already derived by the engine, set as
 * label/value groups rather than prose.
 */
export function InspectorDock() {
  const name = useApp((s) => s.inspected);
  const entity = useEntity(name);
  const nodes = useNodeIndex();
  const node = name ? nodes.get(name) : undefined;
  const d = name ? entity.data?.details : undefined;
  const roleLine = d ? [node?.role, d.roles.join(" / ")].filter(Boolean).join(" · ") : "";

  return (
    <aside className="dock inspector" aria-label="Entity Inspector">
      <DockTitle title="Entity Inspector" panel="inspector" />
      <div className="inspector-body">
        {!name ? (
          <div className="subject empty">
            <div className="photo-frame empty small" style={{ width: 46, height: 58 }} />
            <div className="subject-id">
              <div className="subject-name">No entity selected</div>
              <div className="subject-role">Click a card on the canvas, or a row below.</div>
            </div>
          </div>
        ) : (
          <div className="subject">
            <PhotoFrame name={name} hasPhoto={!!node?.has_photo} version={node?.photo_version}
              width={46} height={58} />
            <div className="subject-id">
              <div className="subject-name">{name}</div>
              {roleLine && <div className="subject-role">{roleLine}</div>}
              {d && (
                <div className="chips">
                  {d.firs.map((fir) => (
                    <button key={fir} type="button" className="chip" title={`Open FIR ${fir}`}
                      onClick={() => a.showCase(fir)}>FIR {fir}</button>
                  ))}
                  {d.is_bridge && <span className="chip warn">Structural bridge</span>}
                  {d.risk === "High" && <span className="chip warn">High risk</span>}
                </div>
              )}
              <div className="subject-actions">
                <button type="button" className="link-button" onClick={() => a.openProfile(name)}>
                  Full profile
                </button>
                <button type="button" className="link-button" onClick={() => void a.setPhotoFor(name)}>
                  Set photo
                </button>
              </div>
            </div>
          </div>
        )}
        {entity.isError && <p className="error-line">{entity.error.message}</p>}
        {name && entity.data && (
          <>
            {groupRows(entity.data.rows).map((g, i) => (
              <section key={i} className="kv-group" aria-label={g.title || "Properties"}>
                {g.title && <h3 className="cap">{g.title}</h3>}
                <dl className="kv">
                  {g.rows.map((row, j) => (
                    <Fragment key={j}>
                      <dt title={row.label}>{row.label}</dt>
                      <dd className={row.mono ? "mono" : undefined} title={row.value}>{row.value}</dd>
                    </Fragment>
                  ))}
                </dl>
              </section>
            ))}
            <Associates rows={entity.data.associates ?? []} />
          </>
        )}
      </div>
    </aside>
  );
}

function Associates({ rows }: { rows: AssociateRow[] }) {
  if (!rows.length) return null;
  const shown = rows.slice(0, 8);
  return (
    <section className="kv-group" aria-label="Associates">
      <h3 className="cap">Associates · strongest first</h3>
      <ul className="assoc">
        {shown.map((r) => {
          const sources = `${r.sources} source${r.sources === 1 ? "" : "s"}`;
          const events = r.events > 1 ? `, ${r.events} events` : "";
          return (
            <li key={r.name}>
              <button type="button" className="assoc-row" title={`Inspect ${r.name}`}
                onClick={() => {
                  a.inspect(r.name);
                  a.selectOnCanvas([r.name]);
                }}>
                <span className="assoc-name">{r.name}</span>
                <span className="assoc-conf mono" style={{ color: TIER_INK[r.tier] ?? "var(--subtext)" }}>
                  {pyFixed(r.confidence, 2)}
                </span>
                <span className="assoc-meta">{r.relation} · {sources}{events}</span>
              </button>
            </li>
          );
        })}
      </ul>
      {rows.length > shown.length && (
        <p className="assoc-more">and {rows.length - shown.length} more in the full profile</p>
      )}
    </section>
  );
}

// ---------------------------------------------------------------------------

export function BottomDock() {
  const panels = useApp((s) => s.panels);
  const tab = useApp((s) => s.bottomTab);
  const both = panels.entities && panels.log;
  const current: "entities" | "log" = both ? tab : panels.entities ? "entities" : "log";

  return (
    <section className="dock bottom" aria-label="Entities and Analysis Log">
      <div className="dock-tabs" role="tablist" aria-label="Bottom panels">
        {panels.entities && (
          <button type="button" role="tab" aria-selected={current === "entities"}
            onClick={() => setState({ bottomTab: "entities" })}>Entities</button>
        )}
        {panels.log && (
          <button type="button" role="tab" aria-selected={current === "log"}
            onClick={() => setState({ bottomTab: "log" })}>Analysis Log</button>
        )}
        <span className="spacer" />
        <button type="button" className="dock-button" title="Close"
          aria-label={`Close ${current === "entities" ? "Entities" : "Analysis Log"}`}
          onClick={() => a.togglePanel(current, false)}>
          <Icon name="close" size={10} />
        </button>
      </div>
      <div className="dock-body">
        {current === "entities" ? <EntityList /> : <AnalysisLog />}
      </div>
    </section>
  );
}

function EntityList() {
  const rows = useEntities();
  const nodes = useNodeIndex();
  const columns = useMemo((): Column<EntityRow>[] => [
    {
      header: "Entity", weight: 40, text: (r) => r.name,
      // Typed by what the graph says the entity IS, not by its role in a case.
      render: (r) => {
        const type = nodes.get(r.name)?.node_type ?? "person";
        return (
          <span className="with-glyph">
            <span style={{ color: typeVar(type) }}><Icon name={entityGlyph(type)} size={12} /></span>
            {r.name}
          </span>
        );
      },
    },
    { header: "Type", weight: 20, text: (r) => r.role },
    { header: "Linked Case(s)", weight: 40, text: (r) => r.source, mono: true },
  ], [nodes]);
  return (
    <DataTable label="Entities" dense height="fill" columns={columns}
      rows={rows.data ?? []} rowKey={(r, i) => `${r.name}|${i}`}
      onRowClick={(r) => a.inspect(r.name)}
      onRowDoubleClick={(r) => a.openProfile(r.name)} />
  );
}

const LOG_COLUMNS: Column<{ step: string; detail: string }>[] = [
  { header: "Step", weight: 26, text: (r) => r.step, cellStyle: () => ({ color: "var(--text-faint)" }) },
  { header: "Result", weight: 74, text: (r) => r.detail },
];

function AnalysisLog() {
  const overview = useOverview();
  const [, bump] = useReducer((x: number) => x + 1, 0);
  useEffect(() => a.onActivity(bump), []);
  const rows = [...(overview.data?.run_log ?? []), ...a.activityLog];
  return (
    <DataTable label="Analysis Log" dense height="fill" columns={LOG_COLUMNS}
      rows={rows} rowKey={(r, i) => `${i}|${r.step}`} />
  );
}
