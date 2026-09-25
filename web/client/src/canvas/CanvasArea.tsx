// The canvas and its furniture: tool rail, explore banner, legend, zoom badge,
// minimap, context menu and tooltips, graph_view.py's GraphViewMixin, minus
// the parts that are data rather than view.

import { useEffect, useLayoutEffect, useRef, useState, type MutableRefObject } from "react";
import { EDGE_PEN, type Tier } from "../generated/geometry";
import type { Palette } from "../theme/palette";
import { LAYOUTS, type LayoutKind } from "../generated/layouts";
import { Icon } from "../Icon";
import type { TabKind } from "../state/store";
import type { Explore, GraphPayload } from "../types";
import { CanvasEngine, sameTarget, type HoverTarget } from "./engine";
import { DESKTOP_DPR } from "./transform";

export interface CanvasAreaProps {
  payload: GraphPayload | undefined;
  palette: Palette;
  busy: boolean;
  emptyMessage: string | null;
  layout: LayoutKind;
  onLayout: (kind: LayoutKind) => void;
  explore: Explore | null;
  onExplore: (next: Explore | null) => void;
  path: string[];
  pathSource: string | null;
  onSetPathSource: (name: string) => void;
  onTraceTo: (name: string) => void;
  onClearPath: () => void;
  onSelectionChange: (names: string[]) => void;
  onActivate: (name: string) => void;
  onEdgeClick: (u: string, v: string) => void;
  onPositionsChanged: () => void;
  onOpenProfile: (name: string) => void;
  onShowIn: (kind: TabKind) => void;
  onSetPhoto: (name: string) => void;
  engineRef: MutableRefObject<CanvasEngine | null>;
}

/** The context menu's pivots into analyses that already know the entity. */
const PIVOTS: { label: string; glyph: string; kind: TabKind }[] = [
  { label: "Evidence ledger", glyph: "ledger", kind: "evidence" },
  { label: "Identity resolution", glyph: "merge", kind: "resolution" },
  { label: "Disruption analysis", glyph: "target", kind: "disruption" },
  { label: "Predicted links", glyph: "leads", kind: "leads" },
  { label: "Movement", glyph: "movement", kind: "movement" },
];

interface MenuState {
  name: string;
  x: number;
  y: number;
}

interface Tip {
  lines: string[];
  x: number;
  y: number;
}

const TOOLTIP_DELAY_MS = 450;

/** The canvas's own tooltip, gestures first, since nothing else says them. */
const CANVAS_HINT =
  "Scroll to zoom · drag empty space to pan · drag a card to move it\n" +
  "Right-click a card for expansion, selection and path tools\n" +
  "Double-click to refit · click a link to open its evidence";

function tooltipFor(target: HoverTarget): string[] | null {
  if (!target) return null;
  if (target.kind === "node") {
    const n = target.node;
    const lines = [n.name, `Type: ${n.type}`];
    if (n.subtitle) lines.push(n.subtitle);
    if (n.aliasCount > 1) lines.push(`Resolved from ${n.aliasCount} records (see Identity Resolution)`);
    return lines;
  }
  const { u, v, data } = target.edge;
  const lines = [`${u} — ${v}`];
  if (data.tier === "hypothesis") {
    lines.push("Predicted link — no evidence on record");
  } else {
    lines.push(data.relation ?? "linked");
    lines.push(`Confidence ${(data.confidence ?? 0).toFixed(2)} from ${data.source_count ?? 0} source(s)`);
  }
  lines.push("Click to see the evidence");
  return lines;
}

/**
 * A legend swatch drawn with the canvas's own pen for that tier, width,
 * dash pattern and square caps, so the key cannot disagree with the lines
 * it explains. Text glyphs like "━━" were the desktop's approximation, and
 * in a browser they overran their own label.
 */
function LegendLine({ tier, color }: { tier: Tier; color: string }) {
  const pen = EDGE_PEN[tier];
  const w = Math.max(pen.width / DESKTOP_DPR, 1.25);
  const dash = pen.dash === "dash" ? `${4 * w} ${2 * w}` : pen.dash === "dot" ? `${w} ${2 * w}` : undefined;
  return (
    <svg className="swatch" width="20" height="10" aria-hidden="true">
      <line x1={w} y1={5} x2={20 - w} y2={5} stroke={color} strokeWidth={w}
        strokeDasharray={dash} strokeLinecap="square" />
    </svg>
  );
}

export function CanvasArea(props: CanvasAreaProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const minimapRef = useRef<HTMLCanvasElement>(null);
  const badgeRef = useRef<HTMLDivElement>(null);
  const latest = useRef(props);
  latest.current = props;

  const [menu, setMenu] = useState<MenuState | null>(null);
  const [tip, setTip] = useState<Tip | null>(null);
  const tipTimer = useRef<number | null>(null);
  const tipTarget = useRef<HoverTarget>(null);
  const tipPos = useRef({ x: 0, y: 0 });

  // -- the engine lives exactly as long as this component --------------------
  useLayoutEffect(() => {
    const host = hostRef.current!;
    const canvas = canvasRef.current!;
    const engine = new CanvasEngine(host, canvas, latest.current.palette, {
      onSelectionChange: (names) => latest.current.onSelectionChange(names),
      onActivate: (name) => latest.current.onActivate(name),
      onEdgeClick: (u, v) => latest.current.onEdgeClick(u, v),
      onPositionsChanged: () => latest.current.onPositionsChanged(),
      onContext: (name, x, y) => setMenu({ name, x, y }),
      onView: (lod) => {
        // Written straight to the DOM: this fires on every frame of a pan.
        if (badgeRef.current) badgeRef.current.textContent = `${Math.round(lod * 100)}%`;
      },
      onHover: (target, x, y) => {
        // Qt shows the view's own tooltip only over empty canvas; an item's
        // tooltip replaces it. A native title left on the canvas would race
        // the card tooltip, so it is switched with the hover target.
        canvas.title = target ? "" : CANVAS_HINT;
        tipPos.current = { x, y };
        if (target && sameTarget(target, tipTarget.current)) {
          // Still on the same card: follow the pointer, and leave any pending
          // timer alone, cancelling it here meant a tooltip only ever
          // appeared for someone holding the mouse perfectly still.
          setTip((t) => (t ? { ...t, x, y } : t));
          return;
        }
        if (tipTimer.current) window.clearTimeout(tipTimer.current);
        tipTimer.current = null;
        tipTarget.current = target;
        setTip(null);
        const lines = tooltipFor(target);
        if (!lines) return;
        tipTimer.current = window.setTimeout(
          () => setTip({ lines, ...tipPos.current }), TOOLTIP_DELAY_MS);
      },
    });
    engine.attachMinimap(minimapRef.current);
    latest.current.engineRef.current = engine;
    // Test hook: automated checks read state and set exact views through it.
    (window as unknown as { __canvas?: CanvasEngine }).__canvas = engine;
    return () => {
      if (tipTimer.current) window.clearTimeout(tipTimer.current);
      engine.destroy();
      latest.current.engineRef.current = null;
    };
  }, []);

  useEffect(() => {
    props.engineRef.current?.setPalette(props.palette);
  }, [props.palette, props.engineRef]);

  useEffect(() => {
    if (props.payload) props.engineRef.current?.setGraph(props.payload);
  }, [props.payload, props.engineRef]);

  useEffect(() => {
    props.engineRef.current?.setPath(props.path);
  }, [props.path, props.payload, props.engineRef]);

  // -- context menu dismissal -------------------------------------------------
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", onKey);
    window.addEventListener("resize", close);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", close);
    };
  }, [menu]);

  const engine = () => props.engineRef.current;
  const run = (fn: () => void) => () => {
    setMenu(null);
    fn();
  };

  const ego = props.payload?.ego ?? null;
  const menuNode = menu ? props.payload?.nodes.find((n) => n.name === menu.name) : undefined;

  return (
    <div className="canvas-area">
      {ego && (
        // A view that silently hides most of the network is a trap. This is
        // the only reason progressive disclosure is safe to offer at all.
        <div className="explore-bar" role="status">
          <span>
            Exploring from <b>{ego.root}</b> · {ego.depth === 1 ? "1 hop" : `${ego.depth} hops`} ·
            showing {ego.shown} of {ego.total} entities
          </span>
          <span className="spacer" />
          <button type="button" title="Show one hop less" disabled={ego.depth <= 1}
            onClick={() => props.onExplore({ root: ego.root, depth: ego.depth - 1 })}>− hop</button>
          <button type="button" title="Show one hop more" disabled={ego.depth >= 6}
            onClick={() => props.onExplore({ root: ego.root, depth: ego.depth + 1 })}>+ hop</button>
          <button type="button" title="Stop exploring and show everything"
            onClick={() => props.onExplore(null)}>Show whole network</button>
        </div>
      )}

      <div className="canvas-body">
        <div className="stage" ref={hostRef}>
          <canvas ref={canvasRef} className="network-canvas" tabIndex={0} title={CANVAS_HINT}
            aria-label="Network graph. Scroll to zoom, drag to pan, right-click a card for tools." />

          {props.emptyMessage && <div className="stage-empty">{props.emptyMessage}</div>}
          {props.busy && <div className="stage-busy" aria-live="polite">Updating…</div>}

        {/* Floating furniture, like the legend and the minimap: the stage runs
            edge to edge and the tools sit on it. */}
        <nav className="tool-rail" aria-label="Canvas tools">
          {LAYOUTS.map((l) => (
            <button key={l.kind} type="button" className="rail-button"
              aria-pressed={props.layout === l.kind} title={`${l.label}\n${l.tip}`}
              onClick={() => props.onLayout(l.kind)}>
              <Icon name={l.glyph} size={16} />
            </button>
          ))}
          <hr />
          <button type="button" className="rail-button" title="Fit the whole network in the view"
            onClick={() => engine()?.fit()}><Icon name="zoom_fit" size={16} /></button>
          <button type="button" className="rail-button" title="Zoom in"
            onClick={() => engine()?.zoomBy(1.2)}><Icon name="zoom_in" size={16} /></button>
          <button type="button" className="rail-button" title="Zoom out"
            onClick={() => engine()?.zoomBy(1 / 1.2)}><Icon name="zoom_out" size={16} /></button>
          <button type="button" className="rail-button" title="Reset zoom to 100%"
            onClick={() => engine()?.resetZoom()}><Icon name="zoom_actual" size={16} /></button>
          <hr />
          <button type="button" className="rail-button"
            title="Add every direct contact of the selection to the selection"
            onClick={() => engine()?.selectNeighbours()}><Icon name="select_neighbours" size={16} /></button>
          <button type="button" className="rail-button" title="Select everything that is not selected"
            onClick={() => engine()?.invertSelection()}><Icon name="select_invert" size={16} /></button>
          <button type="button" className="rail-button" title="Select every entity"
            onClick={() => engine()?.selectAll()}><Icon name="select_all" size={16} /></button>
        </nav>

          <div className="legend" title={
            "Line weight is evidence strength, not relationship type.\n" +
            "Solid = independent sources agree · dashed = one unverified claim ·\n" +
            "dotted = predicted from shared associates, not evidence.\n" +
            "A violet badge means that identity was resolved from several records."}>
            <div className="cap">Evidence</div>
            <div className="legend-row"><LegendLine tier="corroborated" color={props.palette.TIER_CORROBORATED} /> Corroborated</div>
            <div className="legend-row"><LegendLine tier="single_source" color={props.palette.TIER_SINGLE} /> Single source</div>
            <div className="legend-row"><LegendLine tier="hypothesis" color={props.palette.TIER_HYPOTHESIS} /> Hypothesis</div>
            <div className="legend-row">
              <svg className="swatch" width="20" height="10" aria-hidden="true">
                <rect x="6" y="0.5" width="9" height="9" rx="2" fill={props.palette.MERGE_BADGE} />
              </svg> Resolved identity
            </div>
          </div>

          <div className="overlay-right">
            <div ref={badgeRef} className="zoom-badge mono" aria-label="Zoom">100%</div>
            <canvas ref={minimapRef} className="minimap"
              title="Whole network. Click or drag to move the view." />
          </div>
        </div>
      </div>

      {tip && (
        <div className="canvas-tooltip" role="tooltip"
          style={{ left: tip.x + 14, top: tip.y + 18 }}>
          {tip.lines.map((line, i) => <div key={i} className={i === 0 ? "tip-title" : undefined}>{line}</div>)}
        </div>
      )}

      {menu && (
        <div className="context-menu" role="menu"
          style={{ left: Math.min(menu.x, window.innerWidth - 240), top: Math.max(0, Math.min(menu.y, window.innerHeight - 440)) }}
          onPointerDown={(e) => e.stopPropagation()}>
          <div className="menu-header">{menu.name}</div>
          <button role="menuitem" type="button" onClick={run(() => props.onOpenProfile(menu.name))}>
            <Icon name="case_open" /> Open full profile
          </button>
          <button role="menuitem" type="button"
            onClick={run(() => props.onExplore({ root: menu.name, depth: 1 }))}>
            <Icon name="expand_node" /> Explore from here
          </button>
          {props.explore && (
            <button role="menuitem" type="button" onClick={run(() => props.onExplore(null))}>
              <Icon name="zoom_fit" /> Show whole network
            </button>
          )}
          <div className="menu-section"><Icon name="select_neighbours" /> Select</div>
          <button role="menuitem" type="button" className="indent"
            onClick={run(() => engine()?.selectDirectContacts(menu.name))}>Direct contacts</button>
          <button role="menuitem" type="button" className="indent"
            onClick={run(() => engine()?.selectComponent(menu.name))}>Whole cluster</button>
          {menuNode?.role && (
            <button role="menuitem" type="button" className="indent"
              onClick={run(() => engine()?.selectByRole(menuNode.role!))}>
              Everyone classified “{menuNode.role}”
            </button>
          )}
          <hr />
          {props.pathSource && props.pathSource !== menu.name && (
            <button role="menuitem" type="button" onClick={run(() => props.onTraceTo(menu.name))}>
              <Icon name="path_between" /> Trace path from {props.pathSource}
            </button>
          )}
          <button role="menuitem" type="button" onClick={run(() => props.onSetPathSource(menu.name))}>
            <Icon name="path_between" /> Set as path source
          </button>
          {props.path.length > 0 && (
            <button role="menuitem" type="button" className="indent" onClick={run(props.onClearPath)}>
              Clear traced path
            </button>
          )}
          <hr />
          <div className="menu-section"><Icon name="ledger" /> Show in</div>
          {PIVOTS.map((p) => (
            <button key={p.kind} role="menuitem" type="button" className="indent"
              onClick={run(() => props.onShowIn(p.kind))}>
              {p.label}
            </button>
          ))}
          <hr />
          <button role="menuitem" type="button" className="indent"
            onClick={run(() => props.onSetPhoto(menu.name))}>Set photo…</button>
        </div>
      )}
    </div>
  );
}
