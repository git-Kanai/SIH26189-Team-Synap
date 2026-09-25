// Cards as cached bitmaps.
//
// A card is a shadow, two gradients, a clip, a photo or initials, two runs of
// text and a badge, about fifteen canvas calls. Two hundred of them redrawn
// on every frame of a pan took ~150 ms a frame at 25x the demo data. A card's
// appearance only changes when its content, its level-of-detail form or the
// zoom changes, so each is rasterised once and blitted after that: a pan is
// then one drawImage per card.
//
// Rasterising is budgeted per frame. When a zoom invalidates every card at
// once, the frame draws what it has, last scale's bitmap, slightly scaled,
// refreshes as many as fit in the budget, and asks for another frame. The
// picture converges to exact within a few frames instead of the zoom stalling.

import { G } from "../generated/geometry";
import type { Palette } from "../theme/palette";
import {
  isDetailed, paintPlaceholder, photoReady, renderCard, zoomedOutFit,
} from "./paint";
import type { SceneNode } from "./scene";
import { makeSurface, surfaceContext, surfaceOptions, type Surface } from "./surfaces";
import type { ViewTransform } from "./transform";

/** Room around the card for its painted shadow, `NodeItem.boundingRect`. */
const PAD_L = 5;
const PAD_T = 5;
const PAD_R = 5;
const PAD_B = 8;

/** A bitmap within this fraction of the wanted scale is treated as exact. */
const SCALE_TOLERANCE = 0.02;


interface Entry {
  key: string;
  raster: number;
  surface: Surface;
  pixels: number;
  used: number;
}

export interface CardRequest {
  node: SceneNode;
  selected: boolean;
  alpha: number;
}

export interface CardFrame {
  ctx: CanvasRenderingContext2D;
  t: ViewTransform;
  dpr: number;
  palette: Palette;
  paletteVersion: number;
  invalidate: () => void;
  budgetMs: number;
  /**
   * A wheel gesture is under way. Only cards with no bitmap at all are
   * rasterised; the rest are shown stretched until it settles, because every
   * changed bitmap also costs a GPU upload on its next blit, and a gesture
   * changes the zoom of every card on every notch.
   */
  gesture: boolean;
}


export class CardCache {
  private readonly entries = new Map<string, Entry>();
  private pixels = 0;
  private frame = 0;
  /** Rasterisations performed, for checks. */
  rasters = 0;

  constructor(private readonly budgetPixels = 48_000_000) {}

  clear(): void {
    this.entries.clear();
    this.pixels = 0;
  }

  /** Draw the cards in order. Returns true while bitmaps are still catching up. */
  draw(f: CardFrame, requests: CardRequest[]): boolean {
    this.frame += 1;
    const { ctx, t, dpr } = f;
    const k = t.scale * dpr; // device pixels per scene unit
    const lod = t.lod;
    const detailed = isDetailed(lod);

    // Decide what needs work, and in what order it is worth doing.
    let pending = false;
    const work: { req: CardRequest; key: string; rank: number }[] = [];
    for (const req of requests) {
      const key = this.keyFor(f, req, lod, detailed);
      const e = this.entries.get(req.node.name);
      let rank = -1;
      if (!e) rank = 1;
      else if (e.key !== key) rank = 2;
      else if (Math.abs(e.raster - k) / k > SCALE_TOLERANCE) rank = 3;
      if (rank < 0) continue;
      // A card whose selection just changed must never show its old border.
      if (req.selected && rank < 3) rank = 0;
      if (f.gesture && rank > 1) {
        pending = true;
        continue;
      }
      work.push({ req, key, rank });
    }
    work.sort((a, b) => a.rank - b.rank);

    const deadline = performance.now() + f.budgetMs;
    for (const job of work) {
      if (job.rank > 0 && performance.now() > deadline) {
        pending = true;
        break;
      }
      this.raster(f, job.req, job.key, k, lod);
    }

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    // A fresh bitmap is blitted 1:1, where filtering quality cannot show. A
    // stale one is only on screen until the gesture settles, and high-quality
    // downscaling 150 of them every frame is what held a zoom-out to 26 fps.
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "low";
    for (const req of requests) {
      const n = req.node;
      const e = this.entries.get(n.name);
      const cx = t.sx(n.x) * dpr;
      const cy = t.sy(n.y) * dpr;
      ctx.globalAlpha = req.alpha;
      if (!e) {
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        paintPlaceholder(ctx, f.palette, n, cx / dpr, cy / dpr, t.scale);
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        continue;
      }
      e.used = this.frame;
      const sw = (n.w + PAD_L + PAD_R) * e.raster;
      const sh = (G.NODE_H + PAD_T + PAD_B) * e.raster;
      ctx.drawImage(
        e.surface, 0, 0, sw, sh,
        cx - (n.w / 2 + PAD_L) * k, cy - (G.NODE_H / 2 + PAD_T) * k,
        (n.w + PAD_L + PAD_R) * k, (G.NODE_H + PAD_T + PAD_B) * k,
      );
    }
    ctx.globalAlpha = 1;
    this.evict();
    return pending;
  }

  /**
   * Everything a card's pixels depend on, except the zoom. Emphasis is not in
   * here: a dimmed card is the same bitmap drawn at lower alpha, exactly as
   * `setOpacity` fades the whole item on the desktop.
   */
  private keyFor(f: CardFrame, req: CardRequest, lod: number, detailed: boolean): string {
    const n = req.node;
    const form = detailed
      ? "d"
      : `z|${zoomedOutFit(f.ctx, n, lod).pt}`;
    return [
      n.w, n.subtitle, n.type, n.aliasCount, req.selected ? 1 : 0, form,
      photoReady(n, f.invalidate) ? n.photoVersion ?? 1 : 0, f.paletteVersion, f.dpr,
    ].join("|");
  }

  private raster(f: CardFrame, req: CardRequest, key: string, k: number, lod: number): void {
    const n = req.node;
    const width = Math.max(1, Math.ceil((n.w + PAD_L + PAD_R) * k));
    const height = Math.max(1, Math.ceil((G.NODE_H + PAD_T + PAD_B) * k));
    const old = this.entries.get(n.name);
    let surface = old?.surface;
    if (!surface || surface.width !== width || surface.height !== height) {
      surface = makeSurface(width, height);
    }
    const ctx = surfaceContext(surface, surfaceOptions.cards);
    if (!ctx) return;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.setTransform(k, 0, 0, k, (n.w / 2 + PAD_L) * k, (G.NODE_H / 2 + PAD_T) * k);
    ctx.globalAlpha = 1;
    renderCard(ctx, n, {
      palette: f.palette,
      selected: req.selected,
      lod,
      cssScale: k / f.dpr,
      dpr: f.dpr,
      invalidate: f.invalidate,
    });
    if (old) this.pixels -= old.pixels;
    const pixels = width * height;
    this.pixels += pixels;
    this.entries.set(n.name, { key, raster: k, surface, pixels, used: this.frame });
    this.rasters += 1;
  }

  /** Least-recently-drawn first, and never anything drawn this frame. */
  private evict(): void {
    if (this.pixels <= this.budgetPixels) return;
    const stale = [...this.entries.entries()]
      .filter(([, e]) => e.used < this.frame)
      .sort((a, b) => a[1].used - b[1].used);
    for (const [name, e] of stale) {
      if (this.pixels <= this.budgetPixels) break;
      this.entries.delete(name);
      this.pixels -= e.pixels;
    }
  }
}
