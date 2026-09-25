// Offscreen drawing surfaces for the card and edge caches.

import type { Ctx2D } from "./text";

export type Surface = OffscreenCanvas | HTMLCanvasElement;

/**
 * Context options per cache, chosen by measurement at 25x the demo data on an
 * integrated GPU (worst frame of a zoom step / p90 of a sustained pan):
 *
 *                          zoom step     pan p90
 *   cards GPU, edges GPU   88-157 ms     17.3 ms
 *   cards CPU, edges GPU   68-79 ms      17.2 ms   <- chosen
 *   cards GPU, edges CPU   159-163 ms    17.0 ms
 *   cards CPU, edges CPU   171-187 ms    17.5 ms
 *
 * A card is small and drawn once; as a GPU surface each one carries its own
 * GPU resources, and seventy new ones after a zoom stalled the frame after the
 * rasterising had already finished. Rasterised in software, each is uploaded
 * once. The edge layer is large and full of lines, which the GPU strokes far
 * faster. Checks can still flip these, then clear the caches.
 */
export const surfaceOptions = {
  cards: { willReadFrequently: true } as CanvasRenderingContext2DSettings,
  edges: { willReadFrequently: false } as CanvasRenderingContext2DSettings,
};

export function makeSurface(w: number, h: number): Surface {
  if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(w, h);
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  return c;
}

export function surfaceContext(s: Surface, options: CanvasRenderingContext2DSettings): Ctx2D | null {
  return s.getContext("2d", options) as Ctx2D | null;
}
