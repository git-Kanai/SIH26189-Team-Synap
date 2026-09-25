// The edges as one cached bitmap.
//
// At 25x the demo data there are 4,713 edges totalling ~350,000 pixels of line
// at a fitted zoom, and stroking them took most of every frame. They only
// change when the zoom, a card's position, the emphasis or the data changes,
// not when the view pans, so they are drawn once into a layer larger than the
// viewport and a pan just shifts it. The margin means a pan can travel half a
// viewport in any direction before the layer has to be redrawn.

import type { Ctx2D } from "./text";
import { makeSurface, surfaceContext, surfaceOptions, type Surface } from "./surfaces";
import { ViewTransform } from "./transform";

const MARGIN = 0.5;


interface Rendered {
  version: number;
  scale: number;
  ox: number;
  oy: number;
  vw: number;
  vh: number;
  dpr: number;
  mx: number;
  my: number;
}


export class EdgeLayer {
  /** Fraction of the viewport kept on each side for panning into. */
  margin = MARGIN;
  private surface: Surface | null = null;
  private rendered: Rendered | null = null;
  /** Redraws performed, for checks. */
  renders = 0;

  invalidate(): void {
    this.rendered = null;
  }

  /** Whether the layer was last drawn at a different zoom than `t`. */
  scaleDiffers(t: ViewTransform): boolean {
    return !!this.rendered && Math.abs(this.rendered.scale - t.scale) > 1e-9;
  }

  /**
   * Blit the layer for the current view, redrawing it first if the zoom, the
   * content version or the viewport changed, or the pan has left the margin.
   * `render` draws the edges with the transform it is handed.
   *
   * With `stretch`, a layer that is stale only because of the zoom is drawn
   * scaled instead of redrawn. That is for the frames of a wheel gesture: the
   * lines go soft for a moment and the caller redraws them crisp once the
   * wheel is still, rather than every notch paying for 4,700 lines.
   */
  draw(ctx: CanvasRenderingContext2D, t: ViewTransform, dpr: number, vw: number, vh: number,
       version: number, render: (layer: Ctx2D, lt: ViewTransform) => void,
       stretch = false): void {
    let r = this.rendered;
    const sameContent = !!r && r.version === version && r.dpr === dpr && r.vw === vw && r.vh === vh;
    if (stretch && sameContent && this.surface && this.scaleDiffers(t)) {
      const k = t.scale / r!.scale;
      // Layer pixel lx shows world x at (x * s0 + ox0 + mx) * dpr; the screen
      // wants x * s1 + ox1. Solve for where the layer's origin lands.
      const left = (-r!.mx - r!.ox) * k + t.ox;
      const top = (-r!.my - r!.oy) * k + t.oy;
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.globalAlpha = 1;
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = "low";
      ctx.drawImage(this.surface, left * dpr, top * dpr,
                    this.surface.width * k, this.surface.height * k);
      return;
    }
    const stale = !r || !sameContent || this.scaleDiffers(t) ||
      Math.abs(t.ox - r.ox) > r.mx || Math.abs(t.oy - r.oy) > r.my;

    if (stale) {
      const mx = Math.ceil(vw * this.margin);
      const my = Math.ceil(vh * this.margin);
      const w = Math.ceil((vw + 2 * mx) * dpr);
      const h = Math.ceil((vh + 2 * my) * dpr);
      if (!this.surface || this.surface.width !== w || this.surface.height !== h) {
        this.surface = makeSurface(w, h);
      }
      const layer = surfaceContext(this.surface, surfaceOptions.edges);
      if (!layer) return;
      layer.setTransform(1, 0, 0, 1, 0, 0);
      layer.clearRect(0, 0, w, h);
      // The same view, shifted so the viewport's origin lands at the margin.
      const lt = new ViewTransform();
      lt.scale = t.scale;
      lt.ox = t.ox + mx;
      lt.oy = t.oy + my;
      render(layer, lt);
      r = this.rendered = { version, scale: t.scale, ox: t.ox, oy: t.oy, vw, vh, dpr, mx, my };
      this.renders += 1;
    }

    // Whole device pixels: a fractional offset would resample every hairline
    // into a two-pixel blur for the length of the pan. The rounding moves the
    // lines by at most half a device pixel against the cards.
    const dx = Math.round((t.ox - r!.ox - r!.mx) * dpr);
    const dy = Math.round((t.oy - r!.oy - r!.my) * dpr);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.drawImage(this.surface!, dx, dy);
  }
}
