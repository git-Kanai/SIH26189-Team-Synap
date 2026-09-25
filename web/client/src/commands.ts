// One table of commands that the ribbon, the menus, the palette and the
// keyboard all read, what `MainWindow._act()` does, for the same reason:
// four surfaces dispatching one command cannot drift apart.
//
// Labels, groups, tips and shortcuts are the desktop's, word for word;
// `t_web_shell` compares them with the running desktop ribbon. Where a browser
// keeps a shortcut for itself (Ctrl+N opens a window, and no page can stop it)
// the command carries `keys`, the combination the web uses instead.

import { LAYOUTS } from "./generated/layouts";
import * as a from "./state/actions";
import { getState, type AppState, type PanelKey } from "./state/store";

export interface Command {
  id: string;
  label: string;
  /** How the palette lists it, where that differs from the button. */
  paletteLabel?: string;
  /** The button's text in a given state, "Link Mode: ON". */
  labelFor?: (s: AppState) => string;
  glyph: string;
  /** The desktop's shortcut. */
  shortcut?: string;
  /** What the web binds instead, where a browser reserves `shortcut`. */
  keys?: string;
  tip?: string;
  /** Palette group; commands without one are not listed there. */
  group?: string;
  run: () => void;
  checked?: (s: AppState) => boolean;
}

function panel(key: PanelKey, label: string, glyph: string): Command {
  return {
    id: `panel.${key}`, label, glyph, group: "Panels",
    tip: `Show or hide the ${label} panel`,
    run: () => a.togglePanel(key),
    checked: (s) => s.panels[key],
  };
}

const LIST: Command[] = [
  // -- Home
  { id: "case.new", label: "New case", glyph: "case_new", shortcut: "Ctrl+N", keys: "Alt+N",
    tip: "Create a case and type its FIR fields", group: "Case file",
    run: () => a.openDialog({ kind: "case", mode: "new" }) },
  { id: "case.open-fir", label: "Open FIR document", glyph: "extract", shortcut: "Ctrl+O",
    tip: "Read a scanned FIR and extract its fields", group: "Case file",
    run: () => void a.openFirDocument() },
  { id: "source.import", label: "Import data source", glyph: "import", shortcut: "Ctrl+I",
    tip: "Load CDR, financial or free-text records", group: "Case file",
    run: () => a.openDialog({ kind: "import" }) },
  { id: "case.edit", label: "Edit selected case", glyph: "case_open",
    tip: "Edit the case selected in the navigator", group: "Case file",
    run: a.editCurrentCase },
  { id: "person.add", label: "Add person", glyph: "person_add", shortcut: "Ctrl+Shift+P",
    tip: "Add a person not named in any case", group: "Entities",
    run: () => a.openDialog({ kind: "person" }) },
  { id: "resolution.open", label: "Resolve identities", glyph: "merge", shortcut: "Ctrl+R",
    tip: "Review proposed merges of duplicate records", group: "Entities",
    run: () => a.openTab("resolution") },
  { id: "link.mode", label: "Link Mode", paletteLabel: "Link mode", glyph: "link",
    labelFor: (s) => (s.linkMode ? "Link Mode: ON" : "Link Mode"),
    tip: "Click two cards on the canvas to assert a link", group: "Entities",
    run: a.toggleLinkMode, checked: (s) => s.linkMode },
  { id: "photo.set", label: "Set photo for selection", glyph: "person_add",
    tip: "Attach a photograph to the selected entity", group: "Entities",
    run: a.setPhotoForSelection },
  { id: "find.entity", label: "Find entity", glyph: "search", shortcut: "Ctrl+F",
    tip: "Search every entity by name", group: "Find", run: a.openFind },
  { id: "palette", label: "Command palette", glyph: "command", shortcut: "Ctrl+K",
    tip: "Search every command in the app", group: "Find", run: a.openPalette },
  { id: "patterns.open", label: "Suspicious patterns", glyph: "alert",
    tip: "Ranked anomalies and recommended actions", group: "Find",
    run: () => a.openTab("patterns") },
  { id: "graph.focus", label: "Network graph", glyph: "graph", shortcut: "Ctrl+G",
    tip: "Bring the canvas to the front", group: "Find", run: a.focusGraph },
  { id: "ask.open", label: "Ask", glyph: "ask",
    tip: "Question the evidence base in plain language", group: "Report",
    run: () => a.openTab("ask") },
  { id: "report.export", label: "Export case report", glyph: "export", shortcut: "Ctrl+E",
    tip: "Build a printable annexure", group: "Report",
    run: () => a.openDialog({ kind: "report" }) },
  { id: "case.source", label: "View source document", glyph: "case_open",
    tip: "Open the scanned FIR behind this case", group: "Report",
    run: () => void a.viewCaseSource() },
  { id: "ai.settings", label: "AI provider", glyph: "key", shortcut: "Ctrl+Shift+K",
    tip: "Choose the model and enter a key for this session", group: "Report",
    run: () => a.openDialog({ kind: "ai" }) },

  // -- Analyse
  { id: "overview.open", label: "Overview", glyph: "grid",
    tip: "Key figures across the whole network", group: "Analysis",
    run: () => a.openTab("overview") },
  { id: "evidence.open", label: "Evidence ledger", glyph: "ledger",
    tip: "Every link with its source, method and confidence", group: "Analysis",
    run: () => a.openTab("evidence") },
  { id: "disruption.open", label: "Disruption analysis", glyph: "target",
    tip: "Borgatti key-player sets: which removals fragment the network", group: "Analysis",
    run: () => a.openTab("disruption") },
  { id: "leads.open", label: "Predicted links", glyph: "leads",
    tip: "Adamic-Adar lead generation over non-adjacent pairs", group: "Analysis",
    run: () => a.openTab("leads") },
  ...LAYOUTS.map((l): Command => ({
    id: `layout.${l.kind}`, label: l.label, glyph: l.glyph, tip: l.tip, group: "Layout",
    run: () => a.setLayout(l.kind),
    checked: (s) => s.layout === l.kind,
  })),
  { id: "select.all", label: "Select all", glyph: "select_all", shortcut: "Ctrl+A",
    tip: "Select every entity on the canvas", group: "Selection", run: a.selectAll },
  { id: "select.none", label: "Select none", glyph: "select_none", shortcut: "Ctrl+Shift+A",
    tip: "Clear the selection", group: "Selection", run: a.selectNone },
  { id: "select.invert", label: "Invert selection", glyph: "select_invert",
    shortcut: "Ctrl+Shift+I", keys: "Alt+Shift+I",
    tip: "Select everything not currently selected", group: "Selection", run: a.invertSelection },
  { id: "select.neighbours", label: "Add neighbours", glyph: "select_neighbours",
    shortcut: "Ctrl+Shift+N", keys: "Alt+Shift+N",
    tip: "Grow the selection by one hop", group: "Selection", run: a.selectNeighbours },
  { id: "select.component", label: "Select whole cluster", glyph: "expand_node",
    tip: "Select everything reachable from the selection", group: "Selection",
    run: a.selectComponent },

  // -- Forensics
  { id: "movement.open", label: "Movement", glyph: "movement",
    tip: "Tower co-location: who was physically together", group: "Forensics",
    run: () => a.openTab("movement") },
  { id: "timeline.open", label: "Timeline", glyph: "timeline",
    tip: "What the investigation knew, year by year", group: "Forensics",
    run: () => a.openTab("timeline") },
  { id: "patterns.forensics", label: "Patterns", glyph: "alert",
    tip: "Call-volume spikes and financial outliers", group: "Forensics",
    run: () => a.openTab("patterns") },
  { id: "path.source", label: "Set path source", glyph: "path_between",
    tip: "Mark the selected entity as the start of a path", group: "Forensics",
    run: a.setPathSourceFromSelection },
  { id: "path.trace", label: "Trace path to selection", glyph: "path_between",
    tip: "Shortest path from the source, reported with its weakest link", group: "Forensics",
    run: a.traceToSelection },
  { id: "path.clear", label: "Clear traced path", glyph: "close",
    tip: "Remove the path highlight", group: "Forensics", run: a.clearPath },
  { id: "explore.selection", label: "Explore from selection", glyph: "expand_node",
    tip: "Show only the selected entity and its neighbourhood", group: "Forensics",
    run: a.exploreFromSelection },
  { id: "explore.clear", label: "Show whole network", glyph: "zoom_fit",
    tip: "Stop exploring a subset", group: "Forensics", run: a.clearExplore },
  { id: "resolution.forensics", label: "Identity resolution", glyph: "merge",
    tip: "Fellegi-Sunter record-linkage review queue", group: "Forensics",
    run: () => a.openTab("resolution") },

  // -- View
  { id: "zoom.fit", label: "Fit network", glyph: "zoom_fit", shortcut: "Ctrl+0",
    tip: "Fit the whole network in the canvas", group: "View", run: a.fitCanvas },
  { id: "zoom.in", label: "Zoom in", glyph: "zoom_in", shortcut: "Ctrl+=",
    tip: "Zoom the canvas in", group: "View", run: () => a.zoomCanvas(1.2) },
  { id: "zoom.out", label: "Zoom out", glyph: "zoom_out", shortcut: "Ctrl+-",
    tip: "Zoom the canvas out", group: "View", run: () => a.zoomCanvas(1 / 1.2) },
  { id: "zoom.selection", label: "Zoom to selection", glyph: "zoom_actual",
    tip: "Fill the canvas with what is selected", group: "View", run: a.zoomToSelection },
  panel("inspector", "Entity inspector", "panel_right"),
  panel("entities", "Entities", "panel_bottom"),
  panel("log", "Analysis log", "ledger"),
  { id: "theme.light", label: "Light Theme", paletteLabel: "Light theme", glyph: "theme",
    group: "Appearance",
    run: a.toggleTheme, checked: (s) => s.theme === "light" },
  { id: "panels.reset", label: "Reset panel layout", glyph: "grid",
    tip: "Put every panel back where it started", group: "Appearance", run: a.resetPanels },
  { id: "print", label: "Print current view", glyph: "print", shortcut: "Ctrl+P",
    tip: "Send the active tab to a printer", group: "Appearance", run: a.printCurrentView },

  // -- only on a menu
  { id: "navigator.focus", label: "Case Navigator", glyph: "panel_left",
    run: () => (document.querySelector(".navigator [role=tree]") as HTMLElement | null)?.focus() },
  { id: "graph.rebuild", label: "Rebuild Graph", glyph: "refresh", run: a.rebuildGraph },
  { id: "about", label: "About", glyph: "shield", run: () => a.openDialog({ kind: "about" }) },
];

export const COMMANDS: Record<string, Command> = Object.fromEntries(LIST.map((c) => [c.id, c]));

export function command(id: string): Command {
  const found = COMMANDS[id];
  if (!found) throw new Error(`unknown command ${id}`);
  return found;
}

export function runCommand(id: string): void {
  command(id).run();
}

// ---------------------------------------------------------------------------
// the ribbon

export interface RibbonGroup {
  caption: string;
  items: { size: "large" | "small"; command: string }[];
}

const L = (command: string) => ({ size: "large" as const, command });
const s = (command: string) => ({ size: "small" as const, command });

export const RIBBON: { name: string; groups: RibbonGroup[] }[] = [
  { name: "Home", groups: [
    { caption: "Case file", items: [L("case.new"), s("case.open-fir"), s("source.import"), s("case.edit")] },
    { caption: "Entities", items: [L("person.add"), s("resolution.open"), s("link.mode"), s("photo.set")] },
    { caption: "Find", items: [L("find.entity"), s("palette"), s("patterns.open"), s("graph.focus")] },
    { caption: "Report", items: [L("ask.open"), s("report.export"), s("case.source"), s("ai.settings")] },
  ] },
  { name: "Analyse", groups: [
    { caption: "Network analysis", items: [L("overview.open"), s("evidence.open"), s("disruption.open"), s("leads.open")] },
    { caption: "Layout", items: LAYOUTS.map((l) => s(`layout.${l.kind}`)) },
    { caption: "Selection", items: [s("select.all"), s("select.none"), s("select.invert"),
                                    s("select.neighbours"), s("select.component")] },
  ] },
  { name: "Forensics", groups: [
    { caption: "Time and place", items: [L("movement.open"), L("timeline.open"), L("patterns.forensics")] },
    { caption: "Path tracing", items: [s("path.source"), s("path.trace"), s("path.clear")] },
    { caption: "Exploration", items: [s("explore.selection"), s("explore.clear"), s("resolution.forensics")] },
  ] },
  { name: "View", groups: [
    { caption: "Zoom", items: [L("zoom.fit"), s("zoom.in"), s("zoom.out"), s("zoom.selection")] },
    { caption: "Panels", items: [s("panel.inspector"), s("panel.entities"), s("panel.log")] },
    { caption: "Appearance", items: [s("theme.light"), s("panels.reset"), s("print")] },
  ] },
];

// ---------------------------------------------------------------------------
// the menus, the desktop's own wording, with its trailing ellipses

export interface MenuItem {
  label: string;
  command: string;
  /** The same object as a ribbon command, as `theme_action` and Link Mode are. */
  shared?: boolean;
}

export const MENUS: { title: string; items: (MenuItem | "-")[] }[] = [
  { title: "File", items: [
    { label: "Open FIR Document...", command: "case.open-fir" },
    { label: "Import Data Source...", command: "source.import" },
    { label: "Export Case Report...", command: "report.export" },
    // "Exit" is not here: a page cannot close the browser tab it runs in.
  ] },
  { title: "Edit", items: [
    { label: "New Case...", command: "case.new" },
    { label: "Edit Selected Case...", command: "case.edit" },
    "-",
    { label: "Add Person...", command: "person.add" },
  ] },
  { title: "View", items: [
    { label: "Case Navigator", command: "navigator.focus" },
    { label: "Network Graph", command: "graph.focus" },
    "-",
    { label: "Find Entity...", command: "find.entity" },
    { label: "Suspicious Patterns...", command: "patterns.open" },
    "-",
    { label: "Light Theme", command: "theme.light", shared: true },
  ] },
  { title: "Intelligence", items: [
    { label: "Overview...", command: "overview.open" },
    "-",
    { label: "Identity Resolution...", command: "resolution.open" },
    { label: "Evidence Ledger...", command: "evidence.open" },
    "-",
    { label: "Network Disruption...", command: "disruption.open" },
    { label: "Investigative Leads...", command: "leads.open" },
    { label: "Network Timeline...", command: "timeline.open" },
    { label: "Movement & Meetings...", command: "movement.open" },
    "-",
    { label: "Ask the Case File...", command: "ask.open" },
  ] },
  { title: "Query", items: [
    { label: "Run Extraction (LLM)", command: "case.open-fir" },
    { label: "Link Mode", command: "link.mode", shared: true },
    { label: "Rebuild Graph", command: "graph.rebuild" },
  ] },
  { title: "Tools", items: [
    { label: "AI Provider and Key...", command: "ai.settings" },
  ] },
  { title: "Help", items: [
    { label: "About", command: "about" },
  ] },
];

// ---------------------------------------------------------------------------
// the palette

/**
 * `core.navigation.fuzzy_score`, transliterated. Kept identical, the desktop
 * module says a web command bar must rank the same way, and `t_web_shell`
 * checks the two agree on a corpus.
 */
export function fuzzyScore(query: string, text: string): number | null {
  if (!query) return 0;
  const q = query.toLowerCase();
  const lowered = text.toLowerCase();
  let score = 0;
  let index = 0;
  for (const char of q) {
    const found = lowered.indexOf(char, index);
    if (found < 0) return null;
    // a hit at the start of a word is worth much more than one mid-word
    if (found === 0 || " ·/-–—:".includes(lowered[found - 1])) score += 10;
    else score += 1;
    // consecutive characters read as a real prefix match
    if (found === index) score += 4;
    index = found + 1;
  }
  // prefer shorter targets when the score would otherwise tie
  return score * 100 - text.length;
}

/** `MainWindow._command_key`: the same command under two spellings. */
export function commandKey(label: string): string {
  let text = label.replaceAll("&", "").trim().replace(/\.+$/, "").toLowerCase();
  for (const filler of [" analysis", " analyses", "network ", " entity",
                        " identities", " case", " person", " links"]) {
    text = text.replaceAll(filler, " ");
  }
  return text.split(/\s+/).filter(Boolean).join(" ");
}

export interface PaletteEntry {
  label: string;
  group: string;
  command: Command;
}

/**
 * What Ctrl+K lists: every ribbon command, then anything that only exists on
 * a menu, `_register_menu_commands`, including its de-duplication, so
 * "Network Disruption..." and "Disruption analysis" appear once.
 */
export const PALETTE: PaletteEntry[] = (() => {
  const entries: PaletteEntry[] = LIST
    .filter((c) => c.group)
    .map((c) => ({ label: c.paletteLabel ?? c.label, group: c.group!, command: c }));
  const seen = new Set(entries.map((e) => commandKey(e.label)));
  for (const menu of MENUS) {
    for (const item of menu.items) {
      if (item === "-" || item.shared) continue;
      const key = commandKey(item.label);
      if (seen.has(key)) continue;
      entries.push({ label: item.label, group: menu.title, command: COMMANDS[item.command] });
      seen.add(key);
    }
  }
  return entries;
})();

export function rankPalette(query: string): PaletteEntry[] {
  const scored: [number, PaletteEntry][] = [];
  for (const entry of PALETTE) {
    let score = fuzzyScore(query, `${entry.group} ${entry.label}`);
    if (score === null) score = fuzzyScore(query, entry.label);
    if (score === null) continue;
    scored.push([score, entry]);
  }
  scored.sort((x, y) => y[0] - x[0] || (x[1].label < y[1].label ? -1 : x[1].label > y[1].label ? 1 : 0));
  return scored.slice(0, 60).map(([, entry]) => entry);
}

// ---------------------------------------------------------------------------
// the keyboard

/** The combination a command answers to in this browser. */
export function keysFor(c: Command): string | undefined {
  return c.keys ?? c.shortcut;
}

function comboOf(e: KeyboardEvent): string {
  const parts: string[] = [];
  if (e.ctrlKey || e.metaKey) parts.push("Ctrl");
  if (e.altKey) parts.push("Alt");
  if (e.shiftKey) parts.push("Shift");
  let key = e.key.length === 1 ? e.key.toUpperCase() : e.key;
  // Shifted digits and symbols report the shifted character; the code says
  // which key it was.
  if (e.code.startsWith("Digit")) key = e.code.slice(5);
  else if (e.code.startsWith("Key")) key = e.code.slice(3);
  else if (e.code === "Equal" || e.code === "NumpadAdd") key = "=";
  else if (e.code === "Minus" || e.code === "NumpadSubtract") key = "-";
  parts.push(key);
  return parts.join("+");
}

const BY_KEYS = new Map<string, Command>();
for (const c of LIST) {
  const keys = keysFor(c);
  if (keys) BY_KEYS.set(keys, c);
}

/** Text fields keep their own editing keys. */
const EDITING = new Set(["Ctrl+A", "Ctrl+C", "Ctrl+V", "Ctrl+X", "Ctrl+Z", "Ctrl+Y",
                         "Ctrl+Shift+Z", "Ctrl+Shift+A", "Ctrl+I"]);

function isEditable(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el) return false;
  return el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName);
}

/**
 * Every shortcut is global to the app, as `Qt.ApplicationShortcut` makes
 * them, except while a dialog is open, and except the editing keys inside a
 * text field.
 */
export function installShortcuts(): () => void {
  const onKey = (e: KeyboardEvent) => {
    if (e.defaultPrevented || e.repeat) return;
    const combo = comboOf(e);
    const c = BY_KEYS.get(combo);
    if (!c) return;
    const state = getState();
    if (state.dialogs.length) return;
    if (state.paletteOpen && c.id !== "palette") return;
    if (isEditable(e.target) && (EDITING.has(combo) || !combo.includes("Ctrl"))) return;
    e.preventDefault();
    c.run();
  };
  window.addEventListener("keydown", onKey);
  return () => window.removeEventListener("keydown", onKey);
}
