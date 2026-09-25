// The shell's view state: which tabs are open, what is selected, which panels
// show, what the lenses are set to.
//
// "The client owns the view, the server owns the truth." Nothing in here is a
// fact about the case file, those arrive through TanStack Query and are
// invalidated by mutations. This is the part of MainWindow's attributes that
// only describes what the analyst is looking at.
//
// A tiny external store rather than React context: commands, keyboard
// shortcuts and the canvas engine all act on it from outside any component,
// exactly as the desktop's QActions act on the window.

import { useSyncExternalStore } from "react";
import { DEFAULT_K } from "../api";
import type { LayoutKind } from "../generated/layouts";
import type { CaseRecord, Explore, PathTrace, Projection } from "../types";

export type TabKind =
  | "case" | "graph" | "find" | "patterns" | "overview" | "resolution"
  | "evidence" | "disruption" | "leads" | "timeline" | "movement" | "ask"
  | "profile";

export interface TabSpec {
  id: string;
  kind: TabKind;
  title: string;
  /** The subject of a profile tab. */
  name?: string;
}

export type DialogSpec =
  | { kind: "case"; mode: "new" }
  | { kind: "case"; mode: "edit"; fir: string }
  | { kind: "case"; mode: "review"; draft: Partial<CaseRecord>; sourceToken: string }
  | { kind: "person" }
  | { kind: "import"; file?: File }
  | { kind: "ai"; after?: () => void }
  | { kind: "link"; u: string; v: string }
  | { kind: "report" }
  | { kind: "about" }
  | { kind: "confirm"; title: string; text: string; ok: string; onOk: () => void; onCancel?: () => void }
  | { kind: "message"; title: string; text: string };

export type PanelKey = "inspector" | "entities" | "log";

export interface Sizes {
  nav: number;
  inspector: number;
  bottom: number;
}

/** Starting panel sizes, in CSS pixels. */
export const DEFAULT_SIZES: Sizes = { nav: 248, inspector: 316, bottom: 132 };

export interface AppState {
  projection: Projection;
  /** Key-player set size, the Disruption tab's spin box. */
  k: number;
  layout: LayoutKind;
  explore: Explore | null;
  /** The timeline: the canvas shows the network as known at the end of this year. */
  year: number | null;
  pathSource: string | null;
  trace: PathTrace | null;
  selection: string[];
  /** The entity the inspector shows, `_current_profile_name`. */
  inspected: string | null;
  /** The link the Evidence tab has selected, `_selected_evidence_pair`. */
  evidencePair: [string, string] | null;

  tabs: TabSpec[];
  activeTab: string;
  /** The FIR shown in Case Detail. */
  currentCase: string | null;

  panels: Record<PanelKey, boolean>;
  bottomTab: "entities" | "log";
  navTab: "cases" | "entities";
  sizes: Sizes;
  ribbonTab: string;
  ribbonCollapsed: boolean;
  theme: "dark" | "light";

  linkMode: boolean;
  linkSource: string | null;

  message: { text: string; id: number } | null;
  /** Open dialogs, bottom to top: a message box sits over the form it is about. */
  dialogs: DialogSpec[];
  paletteOpen: boolean;
  /** Bumped to ask the Find Entity tab to take focus. */
  findFocus: number;
}

export const PINNED_TABS: TabSpec[] = [
  { id: "case", kind: "case", title: "Case Detail" },
  { id: "graph", kind: "graph", title: "Network Graph" },
];

/**
 * The canvas opens on radial, where the desktop opens on organic.
 *
 * Not a disagreement about layouts: it is what the two open *into*. The
 * desktop's canvas is one tab of a window the analyst has already sized;
 * the web version is judged on the first screenful, and at demo scale
 * organic packs the cards close enough that the evidence lines behind them
 * cannot be read. Radial spreads around the hub, so the first thing on
 * screen shows what the tool is for. Every layout is one click away on the
 * rail, and `?layout=organic` still opens organic.
 */
export const DEFAULT_LAYOUT: LayoutKind = "radial";

function initial(): AppState {
  return {
    projection: { minConfidence: 0, cases: null, hypotheses: false },
    k: DEFAULT_K,
    layout: DEFAULT_LAYOUT,
    explore: null,
    year: null,
    pathSource: null,
    trace: null,
    selection: [],
    inspected: null,
    evidencePair: null,
    tabs: [...PINNED_TABS],
    // The desktop opens on Case Detail because it happens to be the first tab
    // added, with no case chosen. The canvas is what the app is for.
    activeTab: "graph",
    currentCase: null,
    panels: { inspector: true, entities: true, log: true },
    bottomTab: "entities",
    navTab: "cases",
    sizes: { ...DEFAULT_SIZES },
    ribbonTab: "Home",
    ribbonCollapsed: false,
    theme: "dark",
    linkMode: false,
    linkSource: null,
    message: null,
    dialogs: [],
    paletteOpen: false,
    findFocus: 0,
  };
}

let state: AppState = initial();
const listeners = new Set<() => void>();

export function getState(): AppState {
  return state;
}

export function setState(patch: Partial<AppState> | ((s: AppState) => Partial<AppState>)): void {
  const next = typeof patch === "function" ? patch(state) : patch;
  state = { ...state, ...next };
  for (const listener of listeners) listener();
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * Read one slice of the state. The selector must return something that is
 * stable while the state is, a field, not a freshly built object, or
 * React will re-render forever.
 */
export function useApp<T>(selector: (s: AppState) => T): T {
  return useSyncExternalStore(subscribe, () => selector(state), () => selector(state));
}
