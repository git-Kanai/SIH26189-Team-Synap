// Glyphs and photos as drawable images, loaded once and cached.

import { glyphSvg } from "../generated/icons";
import { photoUrl } from "../api";

/**
 * Glyphs are rasterised the way `icons.py` rasterises them: the same SVG
 * template, rendered once per (glyph, colour) and cached. They are rendered
 * large so a zoomed-in card's badge stays sharp; drawImage scales down cleanly.
 */
const GLYPH_RASTER = 96;

const glyphs = new Map<string, HTMLImageElement>();
const photos = new Map<string, HTMLImageElement>();

function load(src: string, onReady: () => void): HTMLImageElement {
  const img = new Image();
  img.decoding = "async";
  img.onload = onReady;
  img.src = src;
  return img;
}

function ready(img: HTMLImageElement | undefined): HTMLImageElement | null {
  return img && img.complete && img.naturalWidth > 0 ? img : null;
}

export function glyphImage(name: string, color: string, onReady: () => void): HTMLImageElement | null {
  const key = `${name}|${color}`;
  let img = glyphs.get(key);
  if (!img) {
    const svg = glyphSvg(name, color).replace(
      "<svg ", `<svg width="${GLYPH_RASTER}" height="${GLYPH_RASTER}" `);
    img = load(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`, onReady);
    glyphs.set(key, img);
  }
  return ready(img);
}

/**
 * A photo is requested only for a node whose payload says one exists. Most
 * entities have none and the card draws their initials, so asking per card
 * would be a request per card to learn nothing.
 *
 * Keyed by version as well as name: photos are served with a cache lifetime,
 * and a replaced photo has to be a different URL to be fetched at all.
 */
export function photoImage(name: string, version: number | null,
                           onReady: () => void): HTMLImageElement | null {
  const key = `${name}#${version ?? ""}`;
  let img = photos.get(key);
  if (!img) {
    img = load(photoUrl(name, version), onReady);
    photos.set(key, img);
  }
  return ready(img);
}

/** Drop cached photos, e.g. after one is replaced. Glyphs never change. */
export function forgetPhotos(): void {
  photos.clear();
}
