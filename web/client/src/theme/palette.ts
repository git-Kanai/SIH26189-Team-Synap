// The web version's palette, the one source for every colour in the shell
// and on the canvas. installTheme() writes it into CSS custom properties, so
// the stylesheet and the canvas painter cannot drift apart.
//
// The web takes its look from the web-UI direction mockup, not from style.py
// (WEB_PORT_PLAN §3a): the layout is the desktop's, the dress is its own. The
// rules carried over are the desktop's rules, not its values, near
// monochrome, the only saturated hues are the evidence tiers and the entity
// type spines, and selection is brightness and a ring, never a brand colour.

export type PaletteKey =
  | "ACCENT" | "ACCENT_HOVER" | "ACCENT_MUTED" | "ON_ACCENT"
  | "BG" | "CANVAS_BG" | "PANEL_BG" | "CHROME" | "CHROME_HI" | "CHROME_LO"
  | "ELEVATED" | "ELEVATED_HI" | "HOVER_BG" | "ALT_ROW"
  | "BORDER" | "BORDER_SOFT" | "SELECT_BG" | "SELECT_BORDER"
  | "TEXT" | "SUBTEXT" | "TEXT_FAINT" | "CRITICAL"
  | "TIER_CORROBORATED" | "TIER_SINGLE" | "TIER_HYPOTHESIS"
  | "EDGE_CORROBORATED" | "EDGE_SINGLE" | "EDGE_HYPOTHESIS" | "EDGE_VERIFIED"
  | "TYPE_PERSON" | "TYPE_ORGANIZATION" | "TYPE_PHONE" | "TYPE_LOCATION" | "TYPE_VEHICLE"
  // the node card, which is drawn rather than styled
  | "CARD_TOP" | "CARD_MID" | "CARD_BOTTOM" | "CARD_BORDER" | "CARD_HIGHLIGHT" | "CARD_SHADOW"
  | "PHOTO_TOP" | "PHOTO_BOTTOM" | "PHOTO_RULE" | "INITIALS"
  | "SELECT_HALO" | "MERGE_BADGE" | "ON_BADGE"
  | "PRIMARY_BG" | "PRIMARY_HOVER" | "ON_PRIMARY" | "SCRIM";

export type Palette = Record<PaletteKey, string>;

export const DARK: Palette = {
  ACCENT: "#8d97a8",
  ACCENT_HOVER: "#a9b2c1",
  ACCENT_MUTED: "#2a303b",
  ON_ACCENT: "#090b0f",

  CANVAS_BG: "#090b0f",
  BG: "#0d1014",
  PANEL_BG: "#12151b",
  CHROME: "#171b22",
  CHROME_HI: "#1a1f27",
  CHROME_LO: "#14181e",
  ELEVATED: "#1e232c",
  ELEVATED_HI: "#272d38",
  HOVER_BG: "#1e232c",
  ALT_ROW: "#14171d",

  BORDER: "#262c36",
  BORDER_SOFT: "#1c2129",
  SELECT_BG: "#272d38",
  SELECT_BORDER: "#7d8798",

  TEXT: "#e9ecf1",
  SUBTEXT: "#98a1b0",
  TEXT_FAINT: "#667082",
  CRITICAL: "#c9695f",

  TIER_CORROBORATED: "#4f9d79",
  TIER_SINGLE: "#c2954a",
  TIER_HYPOTHESIS: "#8b7bc4",

  // The tier hues, sunk a little into the stage, so a network of lines does
  // not out-shout the cards they connect.
  EDGE_CORROBORATED: "#448769",
  EDGE_SINGLE: "#9d793e",
  EDGE_HYPOTHESIS: "#64598e",
  EDGE_VERIFIED: "#7fd3aa",

  TYPE_PERSON: "#6d7688",
  TYPE_ORGANIZATION: "#b8823f",
  TYPE_PHONE: "#4a98a6",
  TYPE_LOCATION: "#6b8fc0",
  TYPE_VEHICLE: "#b86a5f",

  CARD_TOP: "#232935",
  CARD_MID: "#191e27",
  CARD_BOTTOM: "#151a22",
  CARD_BORDER: "#333b49",
  CARD_HIGHLIGHT: "rgba(255, 255, 255, 0.075)",
  CARD_SHADOW: "rgba(0, 0, 0, 0.09)",
  PHOTO_TOP: "#2b3240",
  PHOTO_BOTTOM: "#1d222c",
  PHOTO_RULE: "#2c3442",
  INITIALS: "#5b6576",
  SELECT_HALO: "rgba(160, 172, 190, 0.12)",
  MERGE_BADGE: "rgba(139, 123, 196, 0.9)",
  ON_BADGE: "#ffffff",

  PRIMARY_BG: "#d9dee6",
  PRIMARY_HOVER: "#eef1f5",
  ON_PRIMARY: "#0d1014",
  SCRIM: "rgba(4, 6, 9, 0.62)",
};

export const LIGHT: Palette = {
  ACCENT: "#5b6474",
  ACCENT_HOVER: "#454d5b",
  ACCENT_MUTED: "#dfe3ea",
  ON_ACCENT: "#ffffff",

  CANVAS_BG: "#eceef2",
  BG: "#f2f3f6",
  PANEL_BG: "#ffffff",
  CHROME: "#f6f7f9",
  CHROME_HI: "#fafbfc",
  CHROME_LO: "#f0f2f5",
  ELEVATED: "#ffffff",
  ELEVATED_HI: "#e9ecf1",
  HOVER_BG: "#eceff3",
  ALT_ROW: "#f8f9fb",

  BORDER: "#d6dae1",
  BORDER_SOFT: "#e8ebef",
  SELECT_BG: "#e2e6ed",
  SELECT_BORDER: "#6b7383",

  TEXT: "#161a21",
  SUBTEXT: "#535c6b",
  TEXT_FAINT: "#8a92a0",
  CRITICAL: "#a8453c",

  TIER_CORROBORATED: "#2f7a57",
  TIER_SINGLE: "#95691f",
  TIER_HYPOTHESIS: "#6453a3",

  EDGE_CORROBORATED: "#3f8a67",
  EDGE_SINGLE: "#b58a45",
  EDGE_HYPOTHESIS: "#8577bd",
  EDGE_VERIFIED: "#1f6b4a",

  TYPE_PERSON: "#7d8595",
  TYPE_ORGANIZATION: "#a06e2c",
  TYPE_PHONE: "#2f8390",
  TYPE_LOCATION: "#4f74a8",
  TYPE_VEHICLE: "#a8554b",

  CARD_TOP: "#ffffff",
  CARD_MID: "#fcfcfd",
  CARD_BOTTOM: "#f7f8fa",
  CARD_BORDER: "#cfd4dc",
  CARD_HIGHLIGHT: "rgba(255, 255, 255, 0.9)",
  CARD_SHADOW: "rgba(20, 30, 50, 0.035)",
  PHOTO_TOP: "#eef0f4",
  PHOTO_BOTTOM: "#e2e6ec",
  PHOTO_RULE: "#d8dde5",
  INITIALS: "#9aa2b0",
  SELECT_HALO: "rgba(70, 80, 100, 0.14)",
  MERGE_BADGE: "rgba(100, 83, 163, 0.92)",
  ON_BADGE: "#ffffff",

  PRIMARY_BG: "#1d222b",
  PRIMARY_HOVER: "#343b47",
  ON_PRIMARY: "#ffffff",
  SCRIM: "rgba(20, 26, 36, 0.32)",
};

/** `P.type_color`: an entity type's spine, PERSON for anything unknown. */
export function typeColor(p: Palette, nodeType: string | null | undefined): string {
  switch ((nodeType || "person").toLowerCase()) {
    case "phone": return p.TYPE_PHONE;
    case "organization": return p.TYPE_ORGANIZATION;
    case "vehicle": return p.TYPE_VEHICLE;
    case "location": return p.TYPE_LOCATION;
    default: return p.TYPE_PERSON;
  }
}

export function tierColor(p: Palette, tier: string | null | undefined): string {
  switch (tier) {
    case "corroborated": return p.TIER_CORROBORATED;
    case "hypothesis": return p.TIER_HYPOTHESIS;
    default: return p.TIER_SINGLE;
  }
}

const cssName = (key: string) => `--${key.toLowerCase().replace(/_/g, "-")}`;

function block(selector: string, p: Palette): string {
  const lines = Object.entries(p).map(([k, v]) => `  ${cssName(k)}: ${v};`);
  return `${selector} {\n${lines.join("\n")}\n}`;
}

/**
 * Write both palettes into the document as custom properties: dark on
 * `:root`, light under `[data-theme="light"]`. Ships dark; the View page's
 * theme command flips the attribute.
 */
export function installTheme(): void {
  const style = document.createElement("style");
  style.id = "palette";
  style.textContent = `${block(":root", DARK)}\n${block(':root[data-theme="light"]', LIGHT)}\n`;
  document.head.prepend(style);
}
