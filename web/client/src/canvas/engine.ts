// The canvas as an object: scene state, the view transform, selection,
// focus+context, pointer handling and the minimap.
//
// Deliberately not React. A pan is sixty state changes a second, and none of
// them are anything React needs to know about; the component that hosts this
// hands it data and listens for the few events that matter (selection,
// activation, the context menu). "The client owns the view."

import { G } from "../generated/geometry";
import type { Palette } from "../theme/palette";
import { typeColor } from "../theme/palette";
import type { GraphPayload } from "../types";
import { CardCache, type CardRequest } from "./cardCache";
import { EdgeLayer } from "./edgeLayer";
import {
  paintBackground, paintEdges, rgba,
  type EdgeDraw, type Emphasis, type Painter,
} from "./paint";
import {
  buildScene, cardRect, contentBounds, edgeKey, toLayout,
  type SceneEdge, type SceneNode,
} from "./scene";
import { DESKTOP_DPR, inflate, unionRect, ViewTransform, type Rect } from "./transform";

export type HoverTarget =
  | { kind: "node"; node: SceneNode }
  | { kind: "edge"; edge: SceneEdge }
  | null;

export interface EngineCallbacks {
  onSelectionChange?: (names: string[]) => void;
  /** A click (not a drag) on a card, the desktop's `_on_node_clicked`. */
  onActivate?: (name: string) => void;
  onContext?: (name: string, clientX: number, clientY: number) => void;
  onEdgeClick?: (u: string, v: string) => void;
  onView?: (lod: number) => void;
  onHover?: (target: HoverTarget, clientX: number, clientY: number) => void;
  /** A card was dragged; its layout position is now the client's to keep. */
  onPositionsChanged?: () => void;
}

/**
 * A press that travels further than this is a drag, not a click.
 *
 * The desktop measures CLICK_SLOP (3) in scene units, which at a typical
 * fitted zoom is about one device pixel, any tremor of the hand counts as a
 * drag and the click is lost. Measured on screen here, and the more forgiving
 * of the two is used.
 */
const CLICK_SLOP_CSS = 4;

/** How long the wheel must be still before a zoom gesture counts as over. */
const WHEEL_SETTLE_MS = 200;

/** `MiniMap.setFixedSize(208, 148)`, in the desktop's device pixels. */
const MINIMAP_W = Math.round(208 / DESKTOP_DPR);
const MINIMAP_H = Math.round(148 / DESKTOP_DPR);

interface DragBase {
  pointer: number;
  startX: number;
  startY: number;
  lastX: number;
  lastY: number;
  moved: boolean;
  additive: boolean;
}

type Drag =
  | (DragBase & { kind: "node"; node: string })
  | (DragBase & { kind: "edge"; edge: SceneEdge })
  | (DragBase & { kind: "pan" });

export class CanvasEngine {
  readonly t = new ViewTransform();

  private nodes: SceneNode[] = [];
  private byName = new Map<string, SceneNode>();
  private edges: SceneEdge[] = [];
  private adjacency = new Map<string, Set<string>>();

  private selection = new Set<string>();
  private focusSet = new Set<string>();
  private path: string[] = [];
  private pathSet = new Set<string>();
  private pathHops = new Set<string>();
  /** Which emphasis wins: the most recent of a path trace or a selection. */
  private mode: "focus" | "path" = "focus";

  private palette: Palette;
  private paletteVersion = 0;
  private readonly cards = new CardCache();
  private readonly edgeLayer = new EdgeLayer();
  /**
   * When the wheel last moved. While a wheel gesture is under way the edge
   * layer is stretched rather than redrawn; see `EdgeLayer.draw`.
   */
  private lastWheel = 0;
  private settleTimer = 0;
  /**
   * Bumped whenever anything an edge's pixels depend on changes, other than a
   * pan: positions, emphasis, data, palette.
   */
  private edgeVersion = 0;
  /** Cards being dragged; their edges are drawn live, the rest stay cached. */
  private movers = new Set<string>();
  /**
   * Per-frame time allowed for rasterising cards before a frame is shown. It
   * leaves room in a 16 ms frame for the blits and for the GPU uploads the
   * new bitmaps cost, which the budget itself cannot see.
   */
  private rasterBudgetMs = 5;
  private vw = 0;
  private vh = 0;
  private dpr = 1;
  private needsFit = true;
  private sceneRect: Rect | null = null;
  private frame = 0;
  private drag: Drag | null = null;
  private hover: HoverTarget = null;
  /**
   * Link Mode: a click on a card picks an endpoint, so cards stay put,
   * `_apply_link_mode_to_items` clears ItemIsMovable for the same reason.
   */
  private linkMode = false;
  private destroyed = false;

  private readonly ctx: CanvasRenderingContext2D;
  private readonly observer: ResizeObserver;
  private minimap: HTMLCanvasElement | null = null;
  private minimapFrame: { scale: number; ox: number; oy: number } | null = null;
  private minimapDrag: number | null = null;
  private readonly cleanups: (() => void)[] = [];

  constructor(
    private readonly host: HTMLElement,
    private readonly canvas: HTMLCanvasElement,
    palette: Palette,
    private readonly cb: EngineCallbacks = {},
  ) {
    this.palette = palette;
    const ctx = canvas.getContext("2d", { alpha: false });
    if (!ctx) throw new Error("Canvas 2D is not available in this browser");
    this.ctx = ctx;

    this.listen(canvas, "pointerdown", (e) => this.onPointerDown(e as PointerEvent));
    this.listen(canvas, "pointermove", (e) => this.onPointerMove(e as PointerEvent));
    this.listen(canvas, "pointerup", (e) => this.onPointerUp(e as PointerEvent));
    this.listen(canvas, "pointercancel", () => this.cancelDrag());
    this.listen(canvas, "pointerleave", (e) => this.setHover(null, e as PointerEvent));
    this.listen(canvas, "dblclick", (e) => {
      e.preventDefault();
      this.fit();
    });
    this.listen(canvas, "wheel", (e) => this.onWheel(e as WheelEvent), { passive: false });
    this.listen(canvas, "contextmenu", (e) => this.onContextMenu(e as MouseEvent));

    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(host);
    this.resize();
  }

  destroy(): void {
    this.destroyed = true;
    if (this.frame) cancelAnimationFrame(this.frame);
    if (this.settleTimer) window.clearTimeout(this.settleTimer);
    this.observer.disconnect();
    for (const off of this.cleanups) off();
  }

  private listen(target: EventTarget, type: string, fn: (e: Event) => void,
                 options?: AddEventListenerOptions): void {
    target.addEventListener(type, fn, options);
    this.cleanups.push(() => target.removeEventListener(type, fn, options));
  }

  // -------------------------------------------------------------------------
  // data in

  setPalette(p: Palette): void {
    if (p === this.palette) return;
    this.palette = p;
    this.paletteVersion += 1;
    this.edgeVersion += 1;
    this.invalidate();
  }

  /**
   * Replace the scene, `refresh_graph_view`.
   *
   * Two desktop behaviours are kept on purpose. The view refits on every
   * rebuild, because what is on screen is exactly what the projection now
   * contains and a stale zoom can hide the change. And the selection is
   * dropped, because the desktop recreates every card and a selection of
   * cards that no longer exist is a selection of nothing, while a traced
   * path survives, as `_highlight_path` re-applies it.
   */
  setGraph(payload: GraphPayload): void {
    const scene = buildScene(payload, this.ctx);
    this.nodes = scene.nodes;
    this.edges = scene.edges;
    this.byName = new Map(this.nodes.map((n) => [n.name, n]));
    this.adjacency = new Map(this.nodes.map((n) => [n.name, new Set<string>()]));
    for (const e of this.edges) {
      this.adjacency.get(e.u)?.add(e.v);
      this.adjacency.get(e.v)?.add(e.u);
    }
    this.updateSceneRect();
    this.fitMinimap();
    this.edgeVersion += 1;
    this.movers = new Set();
    const hadSelection = this.selection.size > 0;
    this.selection = new Set();
    this.focusSet = new Set();
    if (hadSelection) this.cb.onSelectionChange?.([]);
    this.setHover(null);
    this.needsFit = true;
    this.fit();
  }

  /** Emphasise a traced path, `_highlight_path`. An empty list clears it. */
  setPath(names: string[]): void {
    this.path = [...names];
    this.pathSet = new Set(names);
    this.pathHops = new Set();
    for (let i = 0; i + 1 < names.length; i++) this.pathHops.add(edgeKey(names[i], names[i + 1]));
    this.mode = names.length ? "path" : "focus";
    this.edgeVersion += 1;
    this.invalidate();
  }

  setLinkMode(on: boolean): void {
    this.linkMode = on;
    this.updateCursor();
  }

  // -------------------------------------------------------------------------
  // selection algebra, the rail's and the context menu's commands

  getSelection(): string[] {
    return [...this.selection];
  }

  select(names: Iterable<string>): void {
    const next = new Set<string>();
    for (const name of names) if (this.byName.has(name)) next.add(name);
    this.applySelection(next);
  }

  selectAll(): void {
    this.select(this.byName.keys());
  }

  invertSelection(): void {
    this.select([...this.byName.keys()].filter((n) => !this.selection.has(n)));
  }

  /** Grow the selection by one hop, the workhorse of graph selection. */
  selectNeighbours(): void {
    if (!this.selection.size) return;
    const grown = new Set(this.selection);
    for (const name of this.selection) for (const o of this.adjacency.get(name) ?? []) grown.add(o);
    this.select(grown);
  }

  /** Everything reachable from `name`, or from the current selection. */
  selectComponent(name?: string): void {
    const seeds = name ? [name] : [...this.selection];
    if (!seeds.length) return;
    const seen = new Set<string>(seeds);
    const stack = [...seeds];
    while (stack.length) {
      for (const o of this.adjacency.get(stack.pop()!) ?? []) {
        if (!seen.has(o)) {
          seen.add(o);
          stack.push(o);
        }
      }
    }
    this.select(seen);
  }

  selectDirectContacts(name: string): void {
    this.select([name, ...(this.adjacency.get(name) ?? [])]);
  }

  selectByRole(role: string): void {
    this.select(this.nodes.filter((n) => n.data.role === role).map((n) => n.name));
  }

  private applySelection(next: Set<string>, emit = true): void {
    this.selection = next;
    this.focusSet = new Set(next);
    for (const name of next) for (const o of this.adjacency.get(name) ?? []) this.focusSet.add(o);
    // A selection made after a path trace takes over the emphasis, exactly as
    // `_apply_focus_context` does when the scene's selection changes.
    this.mode = "focus";
    this.edgeVersion += 1;
    if (emit) this.cb.onSelectionChange?.([...next]);
    this.invalidate();
  }

  // -------------------------------------------------------------------------
  // the view

  get lod(): number {
    return this.t.lod;
  }

  /** Fit the whole network, or defer until there is a viewport to fit into. */
  fit(): void {
    const bounds = contentBounds(this.nodes);
    if (!bounds) {
      this.needsFit = false;
      this.invalidate();
      return;
    }
    if (this.vw <= 1 || this.vh <= 1) {
      this.needsFit = true;
      return;
    }
    this.t.fit(inflate(bounds, G.FIT_MARGIN), this.vw, this.vh);
    this.needsFit = false;
    this.clamp();
    this.viewChanged();
  }

  /** `fit_to_selection`: zoom to what is selected, or to everything. */
  fitSelection(): void {
    let rect: Rect | null = null;
    for (const name of this.selection) {
      const n = this.byName.get(name);
      if (!n) continue;
      rect = unionRect(rect, cardRect(n));
    }
    if (!rect) return this.fit();
    this.t.fit(inflate(rect, G.FIT_MARGIN), this.vw, this.vh);
    this.clamp();
    this.viewChanged();
  }

  zoomBy(factor: number): void {
    if (this.t.zoomAt(factor, this.vw / 2, this.vh / 2)) {
      this.clamp();
      this.viewChanged();
    }
  }

  resetZoom(): void {
    this.t.resetZoom(this.vw, this.vh);
    this.clamp();
    this.viewChanged();
  }

  /** Normalised positions of every card on screen, to pin on the next layout. */
  layoutPositions(): Record<string, [number, number]> {
    const out: Record<string, [number, number]> = {};
    for (const n of this.nodes) out[n.name] = toLayout(n.x, n.y);
    return out;
  }

  /** Where a card is on screen, in client coordinates, for menus and tests. */
  screenPoint(name: string): { x: number; y: number } | null {
    const n = this.byName.get(name);
    if (!n) return null;
    const r = this.canvas.getBoundingClientRect();
    return { x: r.left + this.t.sx(n.x), y: r.top + this.t.sy(n.y) };
  }

  /** State for automated checks. Not used by the app itself. */
  probe() {
    return {
      lod: this.t.lod,
      viewport: { w: this.vw, h: this.vh },
      selection: [...this.selection],
      mode: this.mode,
      path: [...this.path],
      rasters: this.cards.rasters,
      edgeRenders: this.edgeLayer.renders,
      nodes: this.nodes.map((n) => ({
        name: n.name, w: n.w, x: n.x, y: n.y,
        emphasis: this.nodeEmphasis(n.name),
        screen: this.screenPoint(n.name),
      })),
      edges: this.edges.map((e) => ({ u: e.u, v: e.v, emphasis: this.edgeEmphasis(e) })),
    };
  }

  /**
   * Redraw cost, measured synchronously so the numbers are the renderer's own
   * and not the frame scheduler's. For checks.
   *
   * `panMs` is a warm frame, every card already rasterised, while the view
   * moves, which is what dragging and panning cost. `rasterMs` is what it
   * costs to rasterise every visible card from nothing, which a zoom spreads
   * over several frames rather than paying at once.
   */
  benchmark(frames = 60): {
    panMs: number; worstPanMs: number; rasterMs: number; firstBlitMs: number; cardsDrawn: number;
  } {
    const cardsDrawn = this.visibleRequests().length;
    const force = () => (this.ctx.getImageData(0, 0, 1, 1), undefined);
    const budget = this.rasterBudgetMs;

    this.cards.clear();
    this.rasterBudgetMs = Infinity;
    let start = performance.now();
    this.draw();
    force();
    const rasterMs = performance.now() - start;
    this.rasterBudgetMs = budget;

    // One untimed frame first: the bitmaps just rasterised are uploaded to the
    // GPU on their first blit, which is a one-off cost of the cold path above,
    // not of panning.
    this.draw();
    force();
    const firstBlitMs = performance.now() - start - rasterMs;

    const times: number[] = [];
    for (let i = 0; i < frames; i++) {
      this.t.ox += i % 2 ? 1 : -1; // a pan: nothing may be skipped as unchanged
      start = performance.now();
      this.draw();
      if (i % 10 === 9) force();
      times.push(performance.now() - start);
    }
    force();
    return {
      panMs: times.reduce((s, x) => s + x, 0) / times.length,
      worstPanMs: Math.max(...times),
      rasterMs,
      firstBlitMs,
      cardsDrawn,
    };
  }

  private viewChanged(): void {
    this.cb.onView?.(this.t.lod);
    this.invalidate();
  }

  /** `_update_scene_rect`: the cards plus a wide empty margin to pan into. */
  private updateSceneRect(): void {
    const bounds = contentBounds(this.nodes);
    if (!bounds) {
      this.sceneRect = null;
      return;
    }
    this.sceneRect = inflate(bounds, Math.max(G.SCENE_PAD, bounds.w, bounds.h));
  }

  private clamp(): void {
    if (this.sceneRect && this.vw > 1) this.t.clampTo(this.sceneRect, this.vw, this.vh);
  }

  private resize(): void {
    const rect = this.host.getBoundingClientRect();
    const w = Math.max(1, Math.floor(rect.width));
    const h = Math.max(1, Math.floor(rect.height));
    const dpr = window.devicePixelRatio || 1;
    if (w === this.vw && h === this.vh && dpr === this.dpr) return;

    // Qt's resize anchor is the view centre: a resize leaves the zoom and the
    // point in the middle alone, unless a fit is still owed.
    const centre = this.vw > 1 ? this.t.toWorld(this.vw / 2, this.vh / 2) : null;
    this.vw = w;
    this.vh = h;
    this.dpr = dpr;
    this.canvas.width = Math.round(w * dpr);
    this.canvas.height = Math.round(h * dpr);
    this.canvas.style.width = `${w}px`;
    this.canvas.style.height = `${h}px`;
    this.sizeMinimap();
    if (this.needsFit) this.fit();
    else if (centre) {
      this.t.centerOn(centre[0], centre[1], w, h);
      this.clamp();
    }
    this.cb.onView?.(this.t.lod);
    this.draw(); // synchronously, or the resized canvas flashes blank
  }

  // -------------------------------------------------------------------------
  // emphasis

  private nodeEmphasis(name: string): Emphasis {
    if (this.mode === "path" && this.path.length) return this.pathSet.has(name) ? "focus" : "dim";
    if (!this.selection.size) return "normal";
    return this.focusSet.has(name) ? "focus" : "dim";
  }

  private edgeEmphasis(e: SceneEdge): Emphasis {
    if (this.mode === "path" && this.path.length) {
      return this.pathHops.has(edgeKey(e.u, e.v)) ? "focus" : "dim";
    }
    if (!this.selection.size) return "normal";
    if (this.selection.has(e.u) || this.selection.has(e.v)) return "focus";
    if (this.focusSet.has(e.u) && this.focusSet.has(e.v)) return "normal";
    return "dim";
  }

  /** Paint order: everything else, then the selection on top. */
  private drawOrder(): SceneNode[] {
    if (!this.selection.size) return this.nodes;
    return [
      ...this.nodes.filter((n) => !this.selection.has(n.name)),
      ...this.nodes.filter((n) => this.selection.has(n.name)),
    ];
  }

  // -------------------------------------------------------------------------
  // drawing

  invalidate = (): void => {
    if (this.frame || this.destroyed) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      this.draw();
    });
  };

  private painter(ctx: CanvasRenderingContext2D, t: ViewTransform, dpr: number): Painter {
    return { ctx, t, dpr, p: this.palette, invalidate: this.invalidate };
  }

  private draw(): void {
    if (this.destroyed) return;
    if ((window.devicePixelRatio || 1) !== this.dpr) {
      this.resize();
      return;
    }
    const pt = this.painter(this.ctx, this.t, this.dpr);
    paintBackground(pt, this.vw, this.vh);

    const moving = this.movers.size > 0;
    // Measured: drawing the edges straight to the canvas every frame halves
    // the frame rate of a pan at 25x (p90 35-40 ms against 17.7), so the
    // cached layer stays even though a zoom has to redraw it.
    const wheeling = performance.now() - this.lastWheel < WHEEL_SETTLE_MS;
    this.edgeLayer.draw(this.ctx, this.t, this.dpr, this.vw, this.vh, this.edgeVersion,
      (layer, lt) => {
        const lp: Painter = {
          ...pt, ctx: layer, t: lt,
          width: layer.canvas.width / this.dpr, height: layer.canvas.height / this.dpr,
        };
        // Only what the layer can show: the viewport and its margin.
        const [x0, y0] = lt.toWorld(0, 0);
        const [x1, y1] = lt.toWorld(this.vw * 2 + 1, this.vh * 2 + 1);
        paintEdges(lp, this.edgeDraws((e) => !(moving && this.touchesMover(e)), x0, y0, x1, y1));
      }, wheeling);
    if (wheeling) this.settleAfterWheel();
    if (moving) {
      const [x0, y0] = this.t.toWorld(0, 0);
      const [x1, y1] = this.t.toWorld(this.vw, this.vh);
      paintEdges({ ...pt, width: this.vw, height: this.vh },
                 this.edgeDraws((e) => this.touchesMover(e), x0, y0, x1, y1));
    }

    const pending = this.cards.draw({
      ctx: this.ctx,
      t: this.t,
      dpr: this.dpr,
      palette: this.palette,
      paletteVersion: this.paletteVersion,
      invalidate: this.invalidate,
      budgetMs: this.rasterBudgetMs,
      gesture: wheeling,
    }, this.visibleRequests());
    this.ctx.setTransform(1, 0, 0, 1, 0, 0);
    this.ctx.globalAlpha = 1;
    this.drawMinimap();
    if (pending) this.invalidate();
  }

  /** Redraw once the wheel has been still long enough to count as stopped. */
  private settleAfterWheel(): void {
    if (this.settleTimer) return;
    const wait = Math.max(0, this.lastWheel + WHEEL_SETTLE_MS - performance.now()) + 1;
    this.settleTimer = window.setTimeout(() => {
      this.settleTimer = 0;
      this.invalidate();
    }, wait);
  }

  private touchesMover(e: SceneEdge): boolean {
    return this.movers.has(e.u) || this.movers.has(e.v);
  }

  /** Edges passing `keep` whose bounding box meets the world rect. */
  private edgeDraws(keep: (e: SceneEdge) => boolean,
                    x0: number, y0: number, x1: number, y1: number): EdgeDraw[] {
    const out: EdgeDraw[] = [];
    for (const edge of this.edges) {
      if (!keep(edge)) continue;
      const a = this.byName.get(edge.u);
      const b = this.byName.get(edge.v);
      if (!a || !b) continue;
      if (Math.max(a.x, b.x) < x0 || Math.min(a.x, b.x) > x1 ||
          Math.max(a.y, b.y) < y0 || Math.min(a.y, b.y) > y1) continue;
      out.push({ a, b, edge, emphasis: this.edgeEmphasis(edge) });
    }
    return out;
  }

  /**
   * Cards to draw this frame, in paint order. Cards entirely off screen are
   * skipped: zoomed in to read, most of a large network is outside the view.
   */
  private visibleRequests(): CardRequest[] {
    const view = inflate(this.t.visible(this.vw, this.vh), 16);
    const out: CardRequest[] = [];
    for (const n of this.drawOrder()) {
      const r = cardRect(n);
      if (r.x > view.x + view.w || r.x + r.w < view.x ||
          r.y > view.y + view.h || r.y + r.h < view.y) continue;
      out.push({
        node: n,
        selected: this.selection.has(n.name),
        alpha: this.nodeEmphasis(n.name) === "dim" ? G.DIM_OPACITY : 1,
      });
    }
    return out;
  }

  // -------------------------------------------------------------------------
  // hit testing

  private local(e: MouseEvent): [number, number] {
    const r = this.canvas.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  }

  private hitNode(sx: number, sy: number): SceneNode | null {
    const [wx, wy] = this.t.toWorld(sx, sy);
    const order = this.drawOrder();
    for (let i = order.length - 1; i >= 0; i--) {
      const r = cardRect(order[i]);
      if (wx >= r.x && wx <= r.x + r.w && wy >= r.y && wy <= r.y + r.h) return order[i];
    }
    return null;
  }

  /**
   * A hairline is nearly impossible to click, so the pickable area is a
   * fattened stroke, `EdgeItem.shape()` uses 12 scene units. That is two
   * pixels at a fitted zoom, so a floor in screen pixels keeps it clickable.
   */
  private hitEdge(sx: number, sy: number): SceneEdge | null {
    const tolerance = Math.max(6 * this.t.scale, 4);
    let best: SceneEdge | null = null;
    let bestDist = tolerance;
    for (const e of this.edges) {
      const a = this.byName.get(e.u);
      const b = this.byName.get(e.v);
      if (!a || !b) continue;
      const d = segmentDistance(sx, sy, this.t.sx(a.x), this.t.sy(a.y),
                                this.t.sx(b.x), this.t.sy(b.y));
      if (d <= bestDist) {
        best = e;
        bestDist = d;
      }
    }
    return best;
  }

  private updateCursor(): void {
    const k = this.drag?.kind;
    this.canvas.style.cursor = k === "pan" ? "grabbing"
      : k === "node" ? (this.linkMode ? "crosshair" : "move")
      : this.hover?.kind === "edge" ? "pointer"
      : this.hover?.kind === "node" ? (this.linkMode ? "crosshair" : "default")
      : "grab";
  }

  /**
   * Track what is under the pointer. Re-announced while it stays on the same
   * target so a tooltip can follow the pointer; announced once when it leaves.
   */
  private setHover(target: HoverTarget, e?: MouseEvent): void {
    const changed = !sameTarget(this.hover, target);
    this.hover = target;
    this.updateCursor();
    if (changed || target) this.cb.onHover?.(target, e?.clientX ?? 0, e?.clientY ?? 0);
  }

  // -------------------------------------------------------------------------
  // pointer

  private onPointerDown(e: PointerEvent): void {
    if (e.button !== 0) return;
    this.canvas.focus({ preventScroll: true });
    const [sx, sy] = this.local(e);
    const base: DragBase = {
      pointer: e.pointerId, startX: sx, startY: sy, lastX: sx, lastY: sy,
      moved: false, additive: e.ctrlKey || e.metaKey,
    };
    const node = this.hitNode(sx, sy);
    if (node) {
      // Qt's item selection: Ctrl toggles; a press on an unselected card
      // makes it the selection; a press on a selected card keeps the group,
      // so the whole selection can be dragged together.
      if (base.additive) {
        const next = new Set(this.selection);
        if (next.has(node.name)) next.delete(node.name);
        else next.add(node.name);
        this.applySelection(next);
      } else if (!this.selection.has(node.name)) {
        this.applySelection(new Set([node.name]));
      }
      this.drag = { ...base, kind: "node", node: node.name };
    } else {
      const edge = this.hitEdge(sx, sy);
      this.drag = edge ? { ...base, kind: "edge", edge } : { ...base, kind: "pan" };
    }
    this.canvas.setPointerCapture(e.pointerId);
    // No tooltip while something is being pressed or dragged.
    this.hover = null;
    this.updateCursor();
    this.cb.onHover?.(null, 0, 0);
  }

  private onPointerMove(e: PointerEvent): void {
    const [sx, sy] = this.local(e);
    const drag = this.drag;
    if (!drag || drag.pointer !== e.pointerId) {
      const node = this.hitNode(sx, sy);
      const target: HoverTarget = node ? { kind: "node", node }
        : (() => { const edge = this.hitEdge(sx, sy); return edge ? { kind: "edge", edge } : null; })();
      this.setHover(target, e);
      return;
    }
    if (Math.hypot(sx - drag.startX, sy - drag.startY) >= CLICK_SLOP_CSS) drag.moved = true;
    const dx = sx - drag.lastX;
    const dy = sy - drag.lastY;
    drag.lastX = sx;
    drag.lastY = sy;

    if (drag.kind === "node") {
      if (this.linkMode) return;
      // Cards move immediately, as ItemIsMovable does; click-versus-drag is
      // decided on release.
      const movers = this.selection.has(drag.node) ? this.selection : new Set([drag.node]);
      if (this.movers.size === 0) {
        // Everything not attached to what is moving stays in the cached layer.
        this.movers = new Set(movers);
        this.edgeVersion += 1;
      }
      for (const name of movers) {
        const n = this.byName.get(name);
        if (n) {
          n.x += dx / this.t.scale;
          n.y += dy / this.t.scale;
        }
      }
      this.invalidate();
    } else if (drag.kind === "pan") {
      this.t.ox += dx;
      this.t.oy += dy;
      this.clamp();
      this.viewChanged();
    }
    this.updateCursor();
  }

  private onPointerUp(e: PointerEvent): void {
    const drag = this.drag;
    if (!drag || drag.pointer !== e.pointerId) return;
    this.drag = null;
    if (this.canvas.hasPointerCapture(e.pointerId)) this.canvas.releasePointerCapture(e.pointerId);

    if (this.movers.size) {
      this.movers = new Set();
      this.edgeVersion += 1;
      this.invalidate();
    }
    if (drag.kind === "node") {
      if (this.linkMode) {
        // Picking an endpoint, however much the hand wobbled.
        this.cb.onActivate?.(drag.node);
      } else if (!drag.moved) {
        // A plain click on one card of a group selects just that card.
        if (!drag.additive && this.selection.size > 1) this.applySelection(new Set([drag.node]));
        this.cb.onActivate?.(drag.node);
      } else {
        this.updateSceneRect();
        this.cb.onPositionsChanged?.();
      }
    } else if (drag.kind === "edge") {
      if (!drag.moved) this.cb.onEdgeClick?.(drag.edge.u, drag.edge.v);
    } else if (!drag.moved && !drag.additive && this.selection.size) {
      // Clearing on a click rather than on the press is a deliberate
      // departure from Qt: panning to look around a focused card should not
      // throw the focus away.
      this.applySelection(new Set());
    }
    const [sx, sy] = this.local(e);
    const node = this.hitNode(sx, sy);
    this.setHover(node ? { kind: "node", node } : null, e);
  }

  private cancelDrag(): void {
    this.drag = null;
    if (this.movers.size) {
      this.movers = new Set();
      this.edgeVersion += 1;
      this.invalidate();
    }
    this.setHover(null);
  }

  private onWheel(e: WheelEvent): void {
    e.preventDefault();
    const [sx, sy] = this.local(e);
    const notches = wheelNotches(e);
    if (notches === 0) return;
    this.lastWheel = performance.now();
    if (this.t.zoomAt(Math.pow(1.2, notches), sx, sy)) {
      this.clamp();
      this.viewChanged();
    }
  }

  /**
   * Right-click is where per-entity work lives. An unselected card is
   * selected first, so the menu's actions and the visible focus always agree
   * about their subject.
   */
  private onContextMenu(e: MouseEvent): void {
    e.preventDefault();
    const [sx, sy] = this.local(e);
    const node = this.hitNode(sx, sy);
    if (!node) return;
    if (!this.selection.has(node.name)) this.applySelection(new Set([node.name]));
    this.cb.onHover?.(null, 0, 0);
    this.cb.onContext?.(node.name, e.clientX, e.clientY);
  }

  // -------------------------------------------------------------------------
  // minimap

  /**
   * The whole network with the current view marked on it. Interaction is
   * deliberately only "put the main view here": a minimap that could select
   * or drag would be a second, worse canvas.
   */
  attachMinimap(canvas: HTMLCanvasElement | null): void {
    this.minimap = canvas;
    if (!canvas) return;
    this.sizeMinimap();
    const navigate = (e: PointerEvent) => {
      const f = this.minimapFrame;
      if (!f) return;
      const r = canvas.getBoundingClientRect();
      const wx = (e.clientX - r.left - f.ox) / f.scale;
      const wy = (e.clientY - r.top - f.oy) / f.scale;
      this.t.centerOn(wx, wy, this.vw, this.vh);
      this.clamp();
      this.viewChanged();
    };
    this.listen(canvas, "pointerdown", (e) => {
      const pe = e as PointerEvent;
      if (pe.button !== 0) return;
      this.minimapDrag = pe.pointerId;
      canvas.setPointerCapture(pe.pointerId);
      navigate(pe);
    });
    this.listen(canvas, "pointermove", (e) => {
      const pe = e as PointerEvent;
      if (this.minimapDrag === pe.pointerId) navigate(pe);
    });
    const stop = (e: Event) => {
      const pe = e as PointerEvent;
      if (this.minimapDrag === pe.pointerId) this.minimapDrag = null;
    };
    this.listen(canvas, "pointerup", stop);
    this.listen(canvas, "pointercancel", stop);
    this.listen(canvas, "wheel", (e) => e.preventDefault(), { passive: false });
    this.fitMinimap();
    this.invalidate();
  }

  private sizeMinimap(): void {
    const canvas = this.minimap;
    if (!canvas) return;
    canvas.width = Math.round(MINIMAP_W * this.dpr);
    canvas.height = Math.round(MINIMAP_H * this.dpr);
    canvas.style.width = `${MINIMAP_W}px`;
    canvas.style.height = `${MINIMAP_H}px`;
  }

  /**
   * Fitted when the scene is rebuilt, not on every frame, the desktop refits
   * on refresh, so dragging a card outward does not make the thumbnail
   * breathe while you drag.
   */
  private fitMinimap(): void {
    const bounds = contentBounds(this.nodes);
    if (!bounds) {
      this.minimapFrame = null;
      return;
    }
    const r = inflate(bounds, Math.max(bounds.w, bounds.h) * 0.04);
    const scale = Math.min(MINIMAP_W / r.w, MINIMAP_H / r.h);
    this.minimapFrame = {
      scale,
      ox: MINIMAP_W / 2 - (r.x + r.w / 2) * scale,
      oy: MINIMAP_H / 2 - (r.y + r.h / 2) * scale,
    };
  }

  private drawMinimap(): void {
    const canvas = this.minimap;
    const f = this.minimapFrame;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const dpr = canvas.width / MINIMAP_W;
    const p = this.palette;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.globalAlpha = 1;
    ctx.fillStyle = p.CANVAS_BG;
    ctx.fillRect(0, 0, MINIMAP_W, MINIMAP_H);
    if (!f) return;
    const mx = (x: number) => x * f.scale + f.ox;
    const my = (y: number) => y * f.scale + f.oy;

    ctx.lineWidth = 1 / dpr;
    ctx.strokeStyle = p.EDGE_SINGLE;
    ctx.beginPath();
    for (const e of this.edges) {
      const a = this.byName.get(e.u);
      const b = this.byName.get(e.v);
      if (!a || !b) continue;
      ctx.moveTo(mx(a.x), my(a.y));
      ctx.lineTo(mx(b.x), my(b.y));
    }
    ctx.stroke();

    // At a few pixels a card is its ground, its photo block and its spine;
    // anything finer is below what the thumbnail can show.
    for (const n of this.nodes) {
      const r = cardRect(n);
      const x = mx(r.x), y = my(r.y), w = r.w * f.scale, h = r.h * f.scale;
      ctx.globalAlpha = this.nodeEmphasis(n.name) === "dim" ? G.DIM_OPACITY : 1;
      ctx.fillStyle = this.selection.has(n.name) ? p.ACCENT : p.CARD_MID;
      ctx.fillRect(x, y, w, h);
      ctx.fillStyle = this.selection.has(n.name) ? p.ACCENT : p.PHOTO_TOP;
      ctx.fillRect(x, y, w, h * (G.PHOTO_H / G.NODE_H));
      ctx.fillStyle = typeColor(p, n.type);
      ctx.fillRect(x, y, Math.max(1 / dpr, G.SPINE_W * f.scale), h);
    }
    ctx.globalAlpha = 1;

    // Dim everything outside the main view, then outline it: "you are here".
    const v = this.t.visible(this.vw, this.vh);
    const vx = mx(v.x), vy = my(v.y), vw = v.w * f.scale, vh = v.h * f.scale;
    ctx.fillStyle = rgba(p.CANVAS_BG, 0.62);
    ctx.beginPath();
    ctx.rect(0, 0, MINIMAP_W, MINIMAP_H);
    ctx.rect(vx, vy, vw, vh);
    ctx.fill("evenodd");
    ctx.strokeStyle = p.ACCENT;
    ctx.lineWidth = 2 / DESKTOP_DPR;
    ctx.strokeRect(vx, vy, vw, vh);
  }
}

/**
 * One wheel notch is one 1.2x step, as on the desktop.
 *
 * What a notch reports is not stable: Chrome on Windows gives 100 at 100%
 * scaling and 66.7 at 150%, other platforms give 120 or 150, and a line- or
 * page-mode event gives 1 or 3. Scaling the zoom by the raw number made one
 * notch mean 1.2x on one machine and 1.13x on the next. So anything that looks
 * like a wheel click is exactly one step; only the small, continuous deltas a
 * precision touchpad sends are applied proportionally, which is what keeps a
 * two-finger zoom smooth rather than jumping a whole step per event.
 */
export function wheelNotches(e: { deltaY: number; deltaMode: number }): number {
  if (e.deltaY === 0) return 0;
  if (e.deltaMode !== 0 || Math.abs(e.deltaY) >= 50) return -Math.sign(e.deltaY);
  return -e.deltaY / 50;
}

export function sameTarget(a: HoverTarget, b: HoverTarget): boolean {
  if (a === null || b === null) return a === b;
  if (a.kind === "node" && b.kind === "node") return a.node === b.node;
  if (a.kind === "edge" && b.kind === "edge") return a.edge === b.edge;
  return false;
}

function segmentDistance(px: number, py: number, ax: number, ay: number,
                         bx: number, by: number): number {
  const dx = bx - ax;
  const dy = by - ay;
  const len2 = dx * dx + dy * dy;
  const k = len2 === 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len2));
  return Math.hypot(px - (ax + k * dx), py - (ay + k * dy));
}
