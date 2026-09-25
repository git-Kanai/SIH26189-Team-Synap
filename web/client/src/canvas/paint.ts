// Drawing. A line-for-line transliteration of graph_view.py's NodeItem.paint,
// EdgeItem's pens and NetworkGraphView.drawBackground, read those beside this.

import { EDGE_PEN, G, type Tier } from "../generated/geometry";
import { tierColor, typeColor, type Palette } from "../theme/palette";
import { photoImage } from "./images";
import type { SceneEdge, SceneNode } from "./scene";
import { INITIALS_WEIGHT, initials, NAME_WEIGHT, SUB_SPACING, SUB_WEIGHT } from "./scene";
import {
  drawFittedName, drawTextVCentered, elide, fitZoomedOutName, font, spacingFor,
  type Ctx2D, type FittedName, type Spacing,
} from "./text";
import { DESKTOP_DPR, type ViewTransform } from "./transform";

export type Emphasis = "normal" | "focus" | "dim";

export interface Painter {
  ctx: Ctx2D;
  t: ViewTransform;
  dpr: number;
  p: Palette;
  /** The target's size in CSS pixels; edges are clipped to it. */
  width?: number;
  height?: number;
  /** Called when an image finishes loading, so the frame can be redrawn. */
  invalidate: () => void;
}

// ---------------------------------------------------------------------------
// helpers

export function rgba(hex: string, alpha: number): string {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.replace(/./g, "$&$&") : h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

/**
 * A Qt cosmetic pen is `px` device pixels wide whatever the zoom. In CSS that
 * is px / DESKTOP_DPR, with a floor of one physical pixel, so a low-DPI
 * screen gets a crisp hairline rather than a faint two-thirds of one.
 */
export function cosmeticCss(dpr: number, px: number): number {
  return Math.max(px / DESKTOP_DPR, 1 / dpr);
}

function roundRectPath(ctx: Ctx2D, x: number, y: number, w: number, h: number, r: number): void {
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, Math.max(0, Math.min(r, w / 2, h / 2)));
}

function tierPenColor(p: Palette, tier: Tier): string {
  switch (tier) {
    case "corroborated": return p.EDGE_CORROBORATED;
    case "hypothesis": return p.EDGE_HYPOTHESIS;
    default: return p.EDGE_SINGLE;
  }
}

// ---------------------------------------------------------------------------
// background

/**
 * A faint dot grid under the network, `drawBackground`. It gives panning a
 * sense of motion and reads as a working canvas; it fades out when zoomed far
 * enough out that it would compete with the cards. Up to 9,000 dots, so they
 * go out as one path rather than 9,000 separate fills.
 */
export function paintBackground(pt: Painter, vw: number, vh: number): void {
  const { ctx, t, dpr, p } = pt;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.globalAlpha = 1;
  ctx.fillStyle = p.CANVAS_BG;
  ctx.fillRect(0, 0, vw, vh);

  const lod = t.lod;
  if (lod < 0.45) return;
  const spacing = 28;
  const [wx0, wy0] = t.toWorld(0, 0);
  const [wx1, wy1] = t.toWorld(vw, vh);
  const left = Math.floor(wx0 / spacing) * spacing;
  const top = Math.floor(wy0 / spacing) * spacing;
  const cols = Math.ceil((wx1 - left) / spacing);
  const rows = Math.ceil((wy1 - top) / spacing);
  if (cols * rows >= 9000) return; // a pathological zoom-out

  const size = cosmeticCss(dpr, 1.8);
  const dots = new Path2D();
  for (let i = 0; i <= cols; i++) {
    const sx = t.sx(left + i * spacing) - size / 2;
    for (let j = 0; j <= rows; j++) dots.rect(sx, t.sy(top + j * spacing) - size / 2, size, size);
  }
  ctx.fillStyle = rgba(p.BORDER, Math.min(0.9, 0.45 + lod * 0.3));
  ctx.fill(dots);
}

// ---------------------------------------------------------------------------
// edges

export interface EdgeDraw {
  a: SceneNode;
  b: SceneNode;
  edge: SceneEdge;
  emphasis: Emphasis;
}

interface Pen {
  color: string;
  css: number;
  dash: number[];
}

/**
 * Line style is evidence, not relationship type, `edge_style`. Every edge
 * pen on the desktop is cosmetic: constant width at any zoom, dash pattern in
 * pen widths, square caps on every dash (which canvas also applies per dash).
 */
function edgePen(pt: Painter, e: SceneEdge, emphasis: Emphasis): Pen {
  const { p, dpr } = pt;
  const tier: Tier = e.data.tier ?? "single_source";
  const pen = EDGE_PEN[tier] ?? EDGE_PEN.single_source;
  let color = tierPenColor(p, tier);
  if (e.data.verification === "confirmed") color = p.EDGE_VERIFIED;
  let width = pen.width;
  let alpha = 1;
  if (emphasis === "dim") alpha = G.DIM_OPACITY;
  else if (emphasis === "focus") {
    // A line touching the selection keeps its tier and gains weight and full
    // saturation: the evidence stays legible exactly where the analyst looks.
    if (e.data.verification !== "confirmed") color = tierColor(p, tier);
    width += 1.0;
  }
  // The dash rhythm is set by the desktop's pen width, whatever width is
  // actually stroked: dashes are 4 pen-widths long and 2 apart.
  const rhythm = cosmeticCss(dpr, width);
  const dash = pen.dash === "dash" ? [4 * rhythm, 2 * rhythm]
             : pen.dash === "dot" ? [1 * rhythm, 2 * rhythm] : [];
  return { color: rgba(color, alpha), css: strokeWidth(dpr, width), dash };
}

/**
 * The width actually stroked. Skia draws a line of exactly one device pixel
 * through its hairline path and anything wider through a tessellator; at 25x
 * the demo data that was 5 ms against 39 ms solid, and 14 ms against 207 ms
 * dashed. So a pen that would come out under 1.5 device pixels is drawn at
 * exactly one, on the reference display that is the 1.3px single-source and
 * predicted pens, a difference below what the eye separates on a hairline.
 * Corroborated (2.2) and focused lines keep their full weight.
 */
function strokeWidth(dpr: number, px: number): number {
  const css = cosmeticCss(dpr, px);
  return css * dpr < 1.5 ? 1 / dpr : css;
}

/**
 * All edges, batched by pen and drawn in screen space.
 *
 * One stroke per distinct pen rather than one per edge: at 25x the demo data
 * there are 4,713 edges, and stroking each separately is 4,713 dash and
 * colour state changes per frame of a pan. The only visible difference is at
 * crossings of two *dimmed* edges, which the desktop darkens slightly by
 * compositing twice and a single stroke does not.
 *
 * Batches are drawn dim first, then normal, then focus, so a highlighted path
 * is never overdrawn by the faded network around it.
 */
export function paintEdges(pt: Painter, draws: EdgeDraw[]): void {
  if (!draws.length) return;
  const { ctx, t, dpr } = pt;
  const order: Emphasis[] = ["dim", "normal", "focus"];
  const batches = new Map<string, { pen: Pen; path: Path2D; rank: number }>();
  const pad = 8;
  const bounds = pt.width && pt.height
    ? { x0: -pad, y0: -pad, x1: pt.width + pad, y1: pt.height + pad } : null;
  for (const d of draws) {
    const pen = edgePen(pt, d.edge, d.emphasis);
    let x0 = t.sx(d.a.x), y0 = t.sy(d.a.y), x1 = t.sx(d.b.x), y1 = t.sy(d.b.y);
    if (bounds) {
      const clipped = clipSegment(x0, y0, x1, y1, bounds, pen.dash);
      if (!clipped) continue;
      [x0, y0, x1, y1] = clipped;
    }
    const key = `${d.emphasis}|${pen.color}|${pen.css}|${pen.dash.join(",")}`;
    let batch = batches.get(key);
    if (!batch) {
      batch = { pen, path: new Path2D(), rank: order.indexOf(d.emphasis) };
      batches.set(key, batch);
    }
    batch.path.moveTo(x0, y0);
    batch.path.lineTo(x1, y1);
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.globalAlpha = 1;
  ctx.lineCap = "square";
  for (const batch of [...batches.values()].sort((x, y) => x.rank - y.rank)) {
    ctx.lineWidth = batch.pen.css;
    ctx.setLineDash(batch.pen.dash);
    ctx.strokeStyle = batch.pen.color;
    ctx.stroke(batch.path);
  }
  ctx.setLineDash([]);
}

/**
 * Clip a segment to a rect (Liang-Barsky), in screen space.
 *
 * Canvas computes a dash pattern along a segment's whole length, including the
 * part outside the canvas. With a spread layout viewed at reading zoom, most of
 * a long edge is off screen, and dashing it made a zoom step's frame 87 ms.
 * Clipped, the work is proportional to what is visible.
 *
 * A clipped start is moved back to a whole number of dash periods from the
 * original start, so the pattern lines up with the unclipped line and does not
 * crawl each time the edge layer is redrawn at a new pan.
 */
function clipSegment(
  x0: number, y0: number, x1: number, y1: number,
  r: { x0: number; y0: number; x1: number; y1: number }, dash: number[],
): [number, number, number, number] | null {
  const dx = x1 - x0;
  const dy = y1 - y0;
  let t0 = 0;
  let t1 = 1;
  const edges: [number, number][] = [
    [-dx, x0 - r.x0], [dx, r.x1 - x0], [-dy, y0 - r.y0], [dy, r.y1 - y0],
  ];
  for (const [p, q] of edges) {
    if (p === 0) {
      if (q < 0) return null;
      continue;
    }
    const s = q / p;
    if (p < 0) {
      if (s > t1) return null;
      if (s > t0) t0 = s;
    } else {
      if (s < t0) return null;
      if (s < t1) t1 = s;
    }
  }
  if (t0 === 0 && t1 === 1) return [x0, y0, x1, y1];
  const length = Math.hypot(dx, dy);
  const period = dash.reduce((sum, v) => sum + v, 0);
  if (period > 0 && length > 0 && t0 > 0) {
    const start = Math.floor((t0 * length) / period) * period;
    t0 = start / length;
  }
  return [x0 + dx * t0, y0 + dy * t0, x0 + dx * t1, y0 + dy * t1];
}

// ---------------------------------------------------------------------------
// cards

/** Everything about a card's text that never changes while it is on screen. */
interface CardText {
  name: string;
  sub: string;
  subSpacing: Spacing;
  initials: string;
  initialsSpacing: Spacing;
}

const textCache = new Map<string, CardText>();

function cardText(ctx: Ctx2D, n: SceneNode): CardText {
  const key = `${n.name}|${n.subtitle}|${n.w}`;
  let text = textCache.get(key);
  if (!text) {
    const width = n.w - G.SPINE_W - G.BAND_PAD * 2;
    ctx.font = font(G.NAME_FONT_PT, NAME_WEIGHT);
    const name = elide(ctx, n.name, width);
    ctx.font = font(G.SUB_FONT_PT, SUB_WEIGHT);
    const sub = elide(ctx, n.subtitle.toUpperCase(), width, SUB_SPACING);
    const subSpacing = spacingFor(ctx, sub, SUB_SPACING);
    ctx.font = font(22, INITIALS_WEIGHT);
    const ini = initials(n.name);
    text = { name, sub, subSpacing, initials: ini, initialsSpacing: spacingFor(ctx, ini, 104) };
    if (textCache.size > 20000) textCache.clear();
    textCache.set(key, text);
  }
  return text;
}

/** The zoomed-out label box, `_paint_zoomed_out_name`'s geometry. */
function labelBox(n: SceneNode) {
  const labelH = Math.min(G.BAND_H + 58, G.NODE_H * 0.5);
  const top = G.NODE_H / 2 - labelH;
  return {
    labelH,
    top,
    innerX: -n.w / 2 + G.SPINE_W + 5,
    innerY: top + 3,
    innerW: n.w - G.SPINE_W - 10,
    innerH: labelH - 6,
  };
}

/** Which of the card's two forms a level of detail asks for. */
export function isDetailed(lod: number): boolean {
  return lod >= G.LOD_DETAIL;
}

/** The zoomed-out name's fitted size at this level of detail. */
export function zoomedOutFit(ctx: Ctx2D, n: SceneNode, lod: number): FittedName {
  const box = labelBox(n);
  return fitZoomedOutName(ctx, n.name, box.innerW, box.innerH, lod, G.MIN_SCREEN_PT);
}

export interface CardRender {
  palette: Palette;
  selected: boolean;
  lod: number;
  /** CSS pixels per scene unit at which the output will be shown. */
  cssScale: number;
  dpr: number;
  invalidate: () => void;
}

/**
 * The one thing on screen that is drawn rather than styled. Three rules, from
 * the desktop: the card is neutral (type is a 3px spine, not a fill); the card
 * is the brightest thing in the window; only selection is accented.
 *
 * Draws in card-local scene units with the origin at the card's centre; the
 * caller sets the transform, which is what lets the same code paint straight
 * to the screen or into a cached bitmap.
 */
export function renderCard(ctx: Ctx2D, n: SceneNode, r: CardRender): void {
  const p = r.palette;
  const w = n.w;
  const H = G.NODE_H;
  const L = -w / 2;
  const T = -H / 2;
  const R = w / 2;
  const B = H / 2;
  const bandTop = B - G.BAND_H;
  const detailed = isDetailed(r.lod);
  const spine = typeColor(p, n.type);
  const cosmetic = (px: number) => cosmeticCss(r.dpr, px) / r.cssScale;
  const text = cardText(ctx, n);

  paintShadow(ctx, p, L, T, w, H);
  if (r.selected) paintHalo(ctx, p, L, T, w, H);

  // A card lit from above reads as an object on the canvas, not a rectangle
  // painted on it, one gradient does that.
  const ground = ctx.createLinearGradient(0, T, 0, B);
  ground.addColorStop(0, p.CARD_TOP);
  ground.addColorStop(0.58, p.CARD_MID);
  ground.addColorStop(1, p.CARD_BOTTOM);
  roundRectPath(ctx, L, T, w, H, G.CARD_RADIUS);
  ctx.fillStyle = ground;
  ctx.fill();

  ctx.save();
  roundRectPath(ctx, L, T, w, H, G.CARD_RADIUS);
  ctx.clip();
  paintPhoto(ctx, n, text, p, L, T, w, r.invalidate);
  ctx.fillStyle = spine;
  ctx.fillRect(L, T, G.SPINE_W, H);
  ctx.restore();

  const strokeBorder = () => {
    roundRectPath(ctx, L, T, w, H, G.CARD_RADIUS);
    ctx.strokeStyle = r.selected ? p.SELECT_BORDER : p.CARD_BORDER;
    ctx.lineWidth = cosmetic(r.selected ? 2.0 : 1.0);
    ctx.stroke();
  };
  if (detailed) strokeBorder();

  // A single hairline of light along the top edge: the difference between
  // "drawn" and "made".
  ctx.lineWidth = cosmetic(1.0);
  ctx.strokeStyle = p.CARD_HIGHLIGHT;
  ctx.beginPath();
  ctx.moveTo(L + G.CARD_RADIUS, T + 0.5);
  ctx.lineTo(R - G.CARD_RADIUS, T + 0.5);
  ctx.stroke();

  ctx.strokeStyle = p.PHOTO_RULE;
  ctx.beginPath();
  ctx.moveTo(L + G.SPINE_W, bandTop);
  ctx.lineTo(R, bandTop);
  ctx.stroke();

  if (detailed) {
    const left = L + G.SPINE_W + G.BAND_PAD + 2;
    ctx.font = font(G.NAME_FONT_PT, NAME_WEIGHT);
    ctx.fillStyle = p.TEXT;
    drawTextVCentered(ctx, text.name, left, bandTop + 4, 20);
    ctx.font = font(G.SUB_FONT_PT, SUB_WEIGHT);
    ctx.fillStyle = p.TEXT_FAINT;
    drawTextVCentered(ctx, text.sub, left, bandTop + 25, 17, text.subSpacing);
  } else {
    paintZoomedOutName(ctx, n, p, L, w, spine, zoomedOutFit(ctx, n, r.lod));
    // Drawn after the label here, unlike the detailed card. On the desktop the
    // zoomed-out label is filled over the border, which thins the card's
    // lower edge; it is invisible at these zooms, but there is no reason to
    // reproduce it.
    strokeBorder();
  }
  if (n.aliasCount > 1) paintMergeBadge(ctx, n, p, R, T);
}

/**
 * Selection is brightness and a ring, never a hue: a soft band of light
 * around the card, inside the cached bitmap's padding.
 */
function paintHalo(ctx: Ctx2D, p: Palette, L: number, T: number, w: number, H: number): void {
  const spread = 4;
  roundRectPath(ctx, L - spread, T - spread, w + spread * 2, H + spread * 2, G.CARD_RADIUS + spread);
  ctx.fillStyle = p.SELECT_HALO;
  ctx.fill();
}

/**
 * Four stacked translucent rounded rects, `_paint_shadow`. A real blur
 * forces an offscreen pass per card and turns panning into a slideshow; this
 * costs nothing and reads the same at the sizes the canvas uses.
 */
function paintShadow(ctx: Ctx2D, p: Palette, L: number, T: number, w: number, H: number): void {
  ctx.fillStyle = p.CARD_SHADOW;
  for (let step = 4; step >= 1; step--) {
    roundRectPath(ctx, L - step * 0.5, T + step * 0.4, w + step, H + step * 0.7,
                  G.CARD_RADIUS + step * 0.5);
    ctx.fill();
  }
}

/** Whether a card's photo can be drawn yet, part of its cache key. */
export function photoReady(n: SceneNode, invalidate: () => void): boolean {
  return n.hasPhoto && photoImage(n.name, n.photoVersion, invalidate) !== null;
}

/**
 * The photo, or the person's initials on a neutral ground. No photo is the
 * normal case, so this is what most cards actually show.
 */
function paintPhoto(ctx: Ctx2D, n: SceneNode, text: CardText, p: Palette,
                    L: number, T: number, w: number, invalidate: () => void): void {
  const img = n.hasPhoto ? photoImage(n.name, n.photoVersion, invalidate) : null;
  if (img) {
    // Centre-crop at the photo area's ratio, `_photo_source_rect`.
    const pw = img.naturalWidth;
    const ph = img.naturalHeight;
    const target = w / G.PHOTO_H;
    let sx = 0, sy = 0, sw = pw, sh = ph;
    if (pw / ph > target) {
      sw = ph * target;
      sx = (pw - sw) / 2;
    } else {
      sh = pw / target;
      sy = (ph - sh) / 2;
    }
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, sx, sy, sw, sh, L, T, w, G.PHOTO_H);
    // A scrim along the photo's bottom edge keeps it from fighting the name.
    const bottom = T + G.PHOTO_H;
    const scrim = ctx.createLinearGradient(0, bottom, 0, bottom - 18);
    scrim.addColorStop(0, "rgba(0, 0, 0, 0.353)"); // alpha 90
    scrim.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = scrim;
    ctx.fillRect(L, bottom - 18, w, 18);
    return;
  }

  const ground = ctx.createLinearGradient(0, T, 0, T + G.PHOTO_H);
  ground.addColorStop(0, p.PHOTO_TOP);
  ground.addColorStop(1, p.PHOTO_BOTTOM);
  ctx.fillStyle = ground;
  ctx.fillRect(L, T, w, G.PHOTO_H);

  ctx.font = font(22, INITIALS_WEIGHT);
  ctx.fillStyle = p.INITIALS;
  drawTextVCentered(ctx, text.initials, 0, T, G.PHOTO_H, text.initialsSpacing, "center");
}

/**
 * The whole name, wrapped, when the canvas is fitted,
 * `_paint_zoomed_out_name`. A single readable line fits about nine characters,
 * so "Rakesh Adhikary" became "Rakes…": legible type saying nothing. The label
 * block rises over the photo's lower edge behind a scrim, because two readable
 * lines do not fit in the band.
 */
function paintZoomedOutName(ctx: Ctx2D, n: SceneNode, p: Palette, L: number, w: number,
                            spine: string, fit: FittedName): void {
  const box = labelBox(n);
  ctx.save();
  roundRectPath(ctx, L, -G.NODE_H / 2, w, G.NODE_H, G.CARD_RADIUS);
  ctx.clip();
  const fade = 20;
  const scrim = ctx.createLinearGradient(0, box.top, 0, box.top + fade);
  scrim.addColorStop(0, "rgba(0, 0, 0, 0)");
  scrim.addColorStop(1, p.CARD_BOTTOM);
  ctx.fillStyle = scrim;
  ctx.fillRect(L, box.top, w, fade);
  ctx.fillStyle = p.CARD_BOTTOM;
  ctx.fillRect(L, box.top + fade, w, box.labelH - fade);
  ctx.fillStyle = spine;
  ctx.fillRect(L, box.top, G.SPINE_W, box.labelH);
  ctx.fillStyle = p.TEXT;
  drawFittedName(ctx, fit, box.innerX, box.innerY, box.innerW, box.innerH);
  ctx.restore();
}

/**
 * A resolved identity, marked on the card: a small filled square in the
 * hypothesis violet, holding the number of records folded into this one.
 */
function paintMergeBadge(ctx: Ctx2D, n: SceneNode, p: Palette, R: number, T: number): void {
  const size = 24;
  const x = R - size - 8;
  const y = T + 8;
  roundRectPath(ctx, x, y, size, size, 5);
  ctx.fillStyle = p.MERGE_BADGE;
  ctx.fill();
  ctx.font = font(7.5, 700);
  ctx.fillStyle = p.ON_BADGE;
  drawTextVCentered(ctx, String(n.aliasCount), x + size / 2, y, size, undefined, "center");
}

/**
 * What a card looks like before its bitmap exists: its ground and its spine.
 * Shown only for the few frames it takes to rasterise a whole network, so the
 * arrangement is visible at once instead of cards popping in from nothing.
 */
export function paintPlaceholder(ctx: CanvasRenderingContext2D, p: Palette, n: SceneNode,
                                 x: number, y: number, s: number): void {
  const w = n.w * s;
  const h = G.NODE_H * s;
  ctx.fillStyle = p.CARD_MID;
  ctx.fillRect(x - w / 2, y - h / 2, w, h);
  ctx.fillStyle = p.PHOTO_BOTTOM;
  ctx.fillRect(x - w / 2, y - h / 2, w, G.PHOTO_H * s);
  ctx.fillStyle = typeColor(p, n.type);
  ctx.fillRect(x - w / 2, y - h / 2, Math.max(1, G.SPINE_W * s), h);
}
