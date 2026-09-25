// World <-> screen, and the one constant that makes the desktop's numbers mean
// the same thing in a browser.

/**
 * The desktop was tuned on a 144-DPI display with Qt's device-pixel ratio at
 * 1.0. A browser on that same screen reports `devicePixelRatio` 1.5, so one
 * CSS pixel is 1.5 of the device pixels every desktop threshold was written
 * in: the zoom readout, the level-of-detail switch, the zoom clamp, cosmetic
 * pen widths.
 *
 * Multiplying the browser's CSS scale by this constant gives the desktop's
 * `levelOfDetailFromTransform()`. The effect is that a fitted network looks
 * the same physical size in both front ends, switches to its zoomed-out card
 * at the same moment, and the zoom badge reads the same percentage.
 */
export const DESKTOP_DPR = 1.5;

/** Zoom limits, in desktop units, `NetworkGraphView.zoom_by`. */
export const LOD_MIN = 0.04;
export const LOD_MAX = 6.0;

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export function unionRect(a: Rect | null, b: Rect): Rect {
  if (!a) return { ...b };
  const x = Math.min(a.x, b.x);
  const y = Math.min(a.y, b.y);
  return {
    x,
    y,
    w: Math.max(a.x + a.w, b.x + b.w) - x,
    h: Math.max(a.y + a.h, b.y + b.h) - y,
  };
}

export function inflate(r: Rect, by: number): Rect {
  return { x: r.x - by, y: r.y - by, w: r.w + by * 2, h: r.h + by * 2 };
}

/** screen = world * scale + offset, in CSS pixels. */
export class ViewTransform {
  scale = 1 / DESKTOP_DPR;
  ox = 0;
  oy = 0;

  /** The desktop's level of detail for this scale. */
  get lod(): number {
    return this.scale * DESKTOP_DPR;
  }

  sx(x: number): number {
    return x * this.scale + this.ox;
  }

  sy(y: number): number {
    return y * this.scale + this.oy;
  }

  toWorld(sx: number, sy: number): [number, number] {
    return [(sx - this.ox) / this.scale, (sy - this.oy) / this.scale];
  }

  /**
   * Zoom by `factor` keeping the world point under (sx, sy) fixed, Qt's
   * AnchorUnderMouse. A step that would leave the limits is refused whole,
   * exactly as `zoom_by` refuses it, rather than clamped to a strange scale.
   */
  zoomAt(factor: number, sx: number, sy: number): boolean {
    const next = this.lod * factor;
    if (next < LOD_MIN || next > LOD_MAX) return false;
    const [wx, wy] = this.toWorld(sx, sy);
    this.scale *= factor;
    this.ox = sx - wx * this.scale;
    this.oy = sy - wy * this.scale;
    return true;
  }

  /** `fitInView(rect, KeepAspectRatio)`: the whole rect, centred. */
  fit(r: Rect, vw: number, vh: number): boolean {
    if (r.w <= 0 || r.h <= 0 || vw <= 1 || vh <= 1) return false;
    const lod = Math.min(vw / r.w, vh / r.h) * DESKTOP_DPR;
    this.scale = Math.min(Math.max(lod, LOD_MIN), LOD_MAX) / DESKTOP_DPR;
    this.centerOn(r.x + r.w / 2, r.y + r.h / 2, vw, vh);
    return true;
  }

  centerOn(wx: number, wy: number, vw: number, vh: number): void {
    this.ox = vw / 2 - wx * this.scale;
    this.oy = vh / 2 - wy * this.scale;
  }

  /** "Actual size": desktop 100%, keeping the centre where it is. */
  resetZoom(vw: number, vh: number): void {
    const [cx, cy] = this.toWorld(vw / 2, vh / 2);
    this.scale = 1 / DESKTOP_DPR;
    this.centerOn(cx, cy, vw, vh);
  }

  visible(vw: number, vh: number): Rect {
    const [x, y] = this.toWorld(0, 0);
    return { x, y, w: vw / this.scale, h: vh / this.scale };
  }

  /**
   * Keep the view inside the scene rect, the way a QGraphicsView's scroll
   * range does: panning stops at the padded edge, and a scene smaller than
   * the viewport sits centred rather than pinned to a corner.
   */
  clampTo(scene: Rect, vw: number, vh: number): void {
    const v = this.visible(vw, vh);
    const clampAxis = (pos: number, size: number, lo: number, extent: number) =>
      size >= extent ? lo + (extent - size) / 2 : Math.min(Math.max(pos, lo), lo + extent - size);
    const x = clampAxis(v.x, v.w, scene.x, scene.w);
    const y = clampAxis(v.y, v.h, scene.y, scene.h);
    this.ox = -x * this.scale;
    this.oy = -y * this.scale;
  }
}
