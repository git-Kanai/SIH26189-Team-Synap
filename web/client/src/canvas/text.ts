// Type on the canvas, measured the way Qt measures it, and measured once.

/**
 * Scene units per typographic point. The desktop sets its card type in points
 * and renders at 144 logical DPI, where a point is two device pixels, and a
 * scene unit at 100% zoom is one device pixel. So a 10pt name is 20 scene
 * units tall on a 120-unit card, and that ratio is what the card's geometry
 * was tuned around. Setting the type in scene units keeps the ratio on any
 * display.
 */
export const PX_PER_PT = 2;

/**
 * The web's own face (WEB_PORT_PLAN §3a): IBM Plex Sans, bundled with the
 * client so a venue without internet still draws the same cards. main.tsx
 * waits for it before the first render, because every width on the canvas
 * is measured once and cached.
 */
export const FONT_FAMILY = '"IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif';

export type Ctx2D = CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D;

export function font(pt: number, weight = 400): string {
  return `${weight} ${pt * PX_PER_PT}px ${FONT_FAMILY}`;
}

/** Canvas `letterSpacing` as a px string: "0px" for none. */
export type Spacing = string;
export const NO_SPACING: Spacing = "0px";

/**
 * The per-glyph spacing that reproduces Qt's `PercentageSpacing` for one run.
 * Qt scales every glyph's advance, so the run's width scales by the
 * percentage; canvas adds an absolute amount per glyph, derived here from the
 * run's own width so the drawn width equals the measured one exactly.
 */
export function spacingFor(ctx: Ctx2D, text: string, spacingPct: number): Spacing {
  if (spacingPct === 100 || !text) return NO_SPACING;
  const base = ctx.measureText(text).width;
  return `${(base * (spacingPct - 100)) / 100 / text.length}px`;
}

function setSpacing(ctx: Ctx2D, spacing: Spacing): void {
  if ("letterSpacing" in ctx && ctx.letterSpacing !== spacing) ctx.letterSpacing = spacing;
}

/** Advance width with Qt's percentage spacing applied. */
export function advance(ctx: Ctx2D, text: string, spacingPct = 100): number {
  return (ctx.measureText(text).width * spacingPct) / 100;
}

const ELLIPSIS = "…";

/** `QFontMetricsF.elidedText(..., Qt.ElideRight, width)`. */
export function elide(ctx: Ctx2D, text: string, maxWidth: number, spacingPct = 100): string {
  if (advance(ctx, text, spacingPct) <= maxWidth) return text;
  let lo = 0;
  let hi = text.length;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    if (advance(ctx, text.slice(0, mid) + ELLIPSIS, spacingPct) <= maxWidth) lo = mid;
    else hi = mid - 1;
  }
  return lo === 0 ? ELLIPSIS : text.slice(0, lo).trimEnd() + ELLIPSIS;
}

interface LineMetrics {
  ascent: number;
  descent: number;
}

const metricsCache = new Map<string, LineMetrics>();

function lineMetrics(ctx: Ctx2D): LineMetrics {
  const key = ctx.font;
  let m = metricsCache.get(key);
  if (!m) {
    const probe = ctx.measureText("Hg");
    m = {
      ascent: probe.fontBoundingBoxAscent ?? probe.actualBoundingBoxAscent,
      descent: probe.fontBoundingBoxDescent ?? probe.actualBoundingBoxDescent,
    };
    metricsCache.set(key, m);
  }
  return m;
}

/**
 * `drawText(rect, AlignLeft | AlignVCenter, text)`: Qt centres the font's
 * ascent+descent box in the rect, which is not what canvas's "middle"
 * baseline does, and the difference is visible on a 20-unit line.
 */
export function drawTextVCentered(
  ctx: Ctx2D, text: string, x: number, top: number, height: number,
  spacing: Spacing = NO_SPACING, align: CanvasTextAlign = "left",
): void {
  const m = lineMetrics(ctx);
  ctx.textAlign = align;
  ctx.textBaseline = "alphabetic";
  setSpacing(ctx, spacing);
  ctx.fillText(text, x, top + (height - (m.ascent + m.descent)) / 2 + m.ascent);
  setSpacing(ctx, NO_SPACING);
}

// ---------------------------------------------------------------------------
// The zoomed-out name: fitted arithmetically.
//
// The desktop steps a bold font down 0.75pt at a time, re-wrapping and
// re-measuring at every step, until the wrapped name fits its box. Setting a
// canvas font is a string parse and a font resolution; doing it a dozen times
// per card, for two hundred cards, took three seconds on the first frame at
// 25x the demo data. Text scales linearly with size, so each word is measured
// once at a reference size and every step after that is multiplication.

const REF_PX = 100;

interface NameMetrics {
  words: string[];
  widths: number[];
  space: number;
  ascent: number;
  descent: number;
}

const nameCache = new Map<string, NameMetrics>();

function nameMetrics(ctx: Ctx2D, name: string): NameMetrics {
  let m = nameCache.get(name);
  if (!m) {
    ctx.font = `700 ${REF_PX}px ${FONT_FAMILY}`;
    const words = name.split(/\s+/).filter(Boolean);
    const probe = ctx.measureText("Hg");
    m = {
      words,
      widths: words.map((w) => ctx.measureText(w).width),
      space: ctx.measureText(" ").width,
      ascent: probe.fontBoundingBoxAscent ?? probe.actualBoundingBoxAscent,
      descent: probe.fontBoundingBoxDescent ?? probe.actualBoundingBoxDescent,
    };
    if (nameCache.size > 20000) nameCache.clear();
    nameCache.set(name, m);
  }
  return m;
}

export interface FittedName {
  /** Point size, on the desktop's 0.75pt grid. */
  pt: number;
  lines: string[];
  lineHeight: number;
  ascent: number;
  blockHeight: number;
}

const fitCache = new Map<string, FittedName>();

/**
 * `_paint_zoomed_out_name`'s size search. Starts at the size that lands on
 * `minScreenPt` on screen and steps down 0.75pt until the word-wrapped name
 * fits, width and height both, and wrapping only between words, like
 * `Qt.TextWordWrap`, so a long word forces a smaller size rather than a break.
 *
 * The start is snapped down onto the 0.75pt grid. The desktop anchors the grid
 * at the exact start, which moves with every zoom step and would make every
 * card's size, and so its cached bitmap, change continuously; snapped, a
 * name's size only changes when it has to, and never by more than one step.
 */
export function fitZoomedOutName(
  ctx: Ctx2D, name: string, innerW: number, innerH: number, lod: number, minScreenPt: number,
): FittedName {
  const raw = Math.max(6, minScreenPt / Math.max(lod, 0.12));
  const start = Math.max(6, Math.floor(raw / 0.75) * 0.75);
  const key = `${name}|${innerW}|${innerH}|${start}`;
  const hit = fitCache.get(key);
  if (hit) return hit;

  const m = nameMetrics(ctx, name);
  let pt = start;
  let result: FittedName;
  while (true) {
    const k = (pt * PX_PER_PT) / REF_PX;
    const lines: string[] = [];
    let line: string[] = [];
    let lineW = 0;
    let widest = 0;
    m.words.forEach((word, i) => {
      const w = m.widths[i] * k;
      const trial = line.length ? lineW + m.space * k + w : w;
      if (line.length && trial > innerW) {
        lines.push(line.join(" "));
        widest = Math.max(widest, lineW);
        line = [word];
        lineW = w;
      } else {
        line.push(word);
        lineW = trial;
      }
    });
    if (line.length) {
      lines.push(line.join(" "));
      widest = Math.max(widest, lineW);
    }
    const lineHeight = (m.ascent + m.descent) * k;
    const blockHeight = lines.length * lineHeight;
    result = { pt, lines, lineHeight, ascent: m.ascent * k, blockHeight };
    if (pt <= 6 || (blockHeight <= innerH && widest <= innerW)) break;
    pt = Math.max(6, pt - 0.75);
  }
  if (fitCache.size > 20000) fitCache.clear();
  fitCache.set(key, result);
  return result;
}

/** Draw a fitted name centred in its box, as `AlignCenter | TextWordWrap` does. */
export function drawFittedName(
  ctx: Ctx2D, fit: FittedName, x: number, y: number, width: number, height: number,
): void {
  ctx.font = font(fit.pt, 700);
  ctx.textAlign = "center";
  ctx.textBaseline = "alphabetic";
  let top = y + (height - fit.blockHeight) / 2;
  for (const line of fit.lines) {
    ctx.fillText(line, x + width / 2, top + fit.ascent);
    top += fit.lineHeight;
  }
}
