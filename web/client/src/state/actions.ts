// Everything the shell can do, as plain functions.
//
// This is MainWindow's method list, minus the widgets: the ribbon, the menus,
// the palette, the context menu and the keyboard all call these, so none of
// them owns behaviour. Anything that changes what is *true* goes to the
// server and then invalidates every cached query, `_sync_after_mutation()`
// as one line. Anything that changes only what is *shown* stays here.

import * as api from "../api";
import { ApiError } from "../api";
import { canvasBridge } from "../canvas/bridge";
import type { LayoutKind } from "../generated/layouts";
import { LAYOUTS } from "../generated/layouts";
import { queryClient } from "../queryClient";
import type { CaseRecord, Explore, Lead, MergeCandidate, Projection, SourceRecord } from "../types";
import {
  DEFAULT_SIZES, getState, PINNED_TABS, setState,
  type DialogSpec, type PanelKey, type TabKind, type TabSpec,
} from "./store";

// ---------------------------------------------------------------------------
// messages, dialogs and the analyst's own log

let messageSeq = 0;

/** `statusBar().showMessage(text, ms)`. */
export function say(text: string, ms = 5000): void {
  const id = ++messageSeq;
  setState({ message: { text, id } });
  window.setTimeout(() => {
    if (getState().message?.id === id) setState({ message: null });
  }, ms);
}

export function openDialog(dialog: DialogSpec): void {
  setState((s) => ({ dialogs: [...s.dialogs, dialog], paletteOpen: false }));
}

/** Close one dialog, the given one, or whichever is on top. */
export function closeDialog(dialog?: DialogSpec): void {
  setState((s) => ({
    dialogs: dialog ? s.dialogs.filter((d) => d !== dialog) : s.dialogs.slice(0, -1),
  }));
}

export function messageBox(title: string, text: string): void {
  openDialog({ kind: "message", title, text });
}

export function confirmBox(title: string, text: string, ok = "Yes"): Promise<boolean> {
  return new Promise((resolve) => {
    openDialog({
      kind: "confirm", title, text, ok,
      onOk: () => resolve(true),
      onCancel: () => resolve(false),
    });
  });
}

function errorText(err: unknown): string {
  return err instanceof ApiError ? err.message : String(err);
}

/**
 * What the analyst did, on the same timeline as what the engine derived,
 * `log_activity`. Kept for the session in the client: the desktop appended it
 * to the engine's run log, where the next rebuild overwrote it.
 */
export const activityLog: { step: string; detail: string }[] = [];
const activityListeners = new Set<() => void>();

export function logActivity(step: string, detail: string): void {
  activityLog.push({ step, detail });
  for (const listen of activityListeners) listen();
}

export function onActivity(listen: () => void): () => void {
  activityListeners.add(listen);
  return () => activityListeners.delete(listen);
}

// ---------------------------------------------------------------------------
// tabs

const TAB_TITLES: Record<Exclude<TabKind, "profile">, string> = {
  case: "Case Detail",
  graph: "Network Graph",
  find: "Find Entity",
  patterns: "Suspicious Patterns",
  overview: "Overview",
  resolution: "Identity Resolution",
  evidence: "Evidence",
  disruption: "Disruption",
  leads: "Leads",
  timeline: "Timeline",
  movement: "Movement",
  ask: "Ask",
};

export function tabId(kind: TabKind, name?: string): string {
  return kind === "profile" ? `profile:${name}` : kind;
}

/** Open a tab, or bring it forward if it is already open. */
export function openTab(kind: TabKind, name?: string): void {
  const id = tabId(kind, name);
  setState((s) => {
    if (s.tabs.some((t) => t.id === id)) return { activeTab: id };
    const tab: TabSpec = kind === "profile"
      ? { id, kind, title: name ?? "", name }
      : { id, kind, title: TAB_TITLES[kind] };
    return { tabs: [...s.tabs, tab], activeTab: id };
  });
}

export function activateTab(id: string): void {
  if (getState().tabs.some((t) => t.id === id)) setState({ activeTab: id });
}

/**
 * Case Detail and the canvas are pinned. The desktop lets both be closed, and
 * then has no way to bring either back.
 */
export function isPinned(id: string): boolean {
  return PINNED_TABS.some((t) => t.id === id);
}

export function closeTab(id: string): void {
  if (isPinned(id)) return;
  setState((s) => {
    const index = s.tabs.findIndex((t) => t.id === id);
    if (index < 0) return {};
    const tabs = s.tabs.filter((t) => t.id !== id);
    let activeTab = s.activeTab;
    if (activeTab === id) activeTab = (tabs[index] ?? tabs[index - 1] ?? tabs[0]).id;
    return { tabs, activeTab };
  });
}

/** Tabs are movable, as `setMovable(True)` makes them on the desktop. */
export function moveTab(id: string, before: string | null): void {
  setState((s) => {
    const moving = s.tabs.find((t) => t.id === id);
    if (!moving || id === before) return {};
    const rest = s.tabs.filter((t) => t.id !== id);
    const at = before === null ? rest.length : rest.findIndex((t) => t.id === before);
    rest.splice(at < 0 ? rest.length : at, 0, moving);
    return { tabs: rest };
  });
}

export function focusGraph(): void {
  activateTab("graph");
}

export function showCase(fir: string): void {
  setState({ currentCase: fir });
  activateTab("case");
}

export function openFind(): void {
  openTab("find");
  setState((s) => ({ findFocus: s.findFocus + 1 }));
}

// ---------------------------------------------------------------------------
// the subject

export function inspect(name: string): void {
  setState({ inspected: name });
}

export function openProfile(name: string): void {
  inspect(name);
  openTab("profile", name);
}

/** Selecting in a list focuses the entity on the canvas too. */
export function selectOnCanvas(names: string[]): void {
  canvasBridge.engine?.select(names);
}

/**
 * The one entity the ribbon's per-entity commands act on: the selection, or
 * failing that whatever the inspector shows, `_selected_entity`.
 */
export function selectedEntity(): string | null {
  const { selection, inspected } = getState();
  if (selection.length) return [...selection].sort()[0];
  return inspected;
}

function requireEntity(verb: string): string | null {
  const name = selectedEntity();
  if (!name) say(`Select an entity on the canvas first, then ${verb}.`, 5000);
  return name;
}

// ---------------------------------------------------------------------------
// the lenses

function projectionWith(patch: Partial<Projection>): Projection {
  return { ...getState().projection, ...patch };
}

export function confidenceLabel(value: number): string {
  return value <= 0 ? "show all" : `≥ ${value.toFixed(2)}`;
}

/** On release, not on every tick: re-deriving per pixel of a drag stutters. */
export function commitConfidence(value: number): void {
  if (value === getState().projection.minConfidence) return;
  setState({ projection: projectionWith({ minConfidence: value }) });
  say(`Showing links with combined confidence ${confidenceLabel(value)}.`, 4000);
}

/** The Cases lens. `null` is every case; an empty list is none at all. */
export async function setCases(cases: string[] | null): Promise<void> {
  const projection = projectionWith({ cases });
  setState({ projection });
  const { k } = getState();
  try {
    const view = await queryClient.fetchQuery({
      queryKey: ["overview", projection, k],
      queryFn: () => api.fetchOverview(projection, k),
    });
    if (getState().projection === projection) {
      say(view.case_filter_text, cases === null ? 4000 : 5000);
    }
  } catch {
    /* the status bar shows the failure of the query itself */
  }
}

export function setHypotheses(on: boolean): void {
  setState({ projection: projectionWith({ hypotheses: on }) });
}

/** The Leads tab's button, which flips the same lens. */
export function toggleHypotheses(): void {
  const on = !getState().projection.hypotheses;
  setHypotheses(on);
  say(`Predicted links ${on ? "shown" : "hidden"} on the graph.`, 4000);
}

export function setK(k: number): void {
  setState({ k: Math.max(1, Math.min(10, Math.round(k))) });
}

// ---------------------------------------------------------------------------
// the canvas

export function setLayout(kind: LayoutKind): void {
  canvasBridge.known = {};
  setState({ layout: kind });
  logActivity("Layout", LAYOUTS.find((l) => l.kind === kind)?.label ?? kind);
}

export function setExplore(next: Explore | null): void {
  canvasBridge.known = {};
  const previous = getState().explore;
  setState({ explore: next });
  if (next && next.root !== previous?.root) logActivity("Explore", `${next.root} · 1 hop`);
}

export function exploreFrom(name: string): void {
  focusGraph();
  setExplore({ root: name, depth: 1 });
}

export function exploreFromSelection(): void {
  const name = requireEntity("explore from it");
  if (name) exploreFrom(name);
}

export function clearExplore(): void {
  if (getState().explore) setExplore(null);
}

/** The timeline slider: the canvas shows one year's network. */
export function setYear(year: number | null): void {
  if (getState().year === year) return;
  setState({ year });
  if (year === null) say("Graph restored to the full network.", 4000);
  else say(`Graph showing the network as known at the end of ${year}. `
         + "Press 'Show all years' to return.", 6000);
}

export function setPathSource(name: string): void {
  setState({ pathSource: name });
  say(`Path source set to ${name} — right-click another entity and choose `
    + `“Trace path from ${name}”`, 6000);
}

export function setPathSourceFromSelection(): void {
  const name = requireEntity("set it as the path source");
  if (name) setPathSource(name);
}

export async function traceTo(target: string): Promise<void> {
  const { pathSource: source, projection, k } = getState();
  if (!source || source === target) return;
  try {
    const t = await api.fetchPath(projection, k, source, target);
    setState({ trace: t });
    const hops = t.hops.length;
    if (t.weakest) {
      say(`${source} → ${target}: ${hops} hop${hops === 1 ? "" : "s"} · weakest link `
        + `${t.weakest[0]} — ${t.weakest[1]} at ${(t.weakest_confidence ?? 0).toFixed(2)} `
        + `(${t.weakest_tier})`, 15000);
    }
    logActivity("Trace path", `${source} → ${target}: ${hops} hops`);
  } catch (err) {
    setState({ trace: null });
    say(err instanceof ApiError && err.status === 404
      ? `No path between ${source} and ${target} in the current projection — they may be `
        + "in separate components, or the confidence filter may have removed the link."
      : errorText(err), 8000);
  }
}

export function traceToSelection(): void {
  const name = requireEntity("trace a path to it");
  if (name) {
    focusGraph();
    void traceTo(name);
  }
}

export function clearPath(): void {
  setState({ trace: null, pathSource: null });
}

export function fitCanvas(): void {
  focusGraph();
  canvasBridge.engine?.fit();
}

export function zoomCanvas(factor: number): void {
  canvasBridge.engine?.zoomBy(factor);
}

export function zoomToSelection(): void {
  focusGraph();
  canvasBridge.engine?.fitSelection();
}

export const selectAll = () => canvasBridge.engine?.selectAll();
export const selectNone = () => canvasBridge.engine?.select([]);
export const invertSelection = () => canvasBridge.engine?.invertSelection();
export const selectNeighbours = () => canvasBridge.engine?.selectNeighbours();
export const selectComponent = () => canvasBridge.engine?.selectComponent();

/** Query > Rebuild Graph: lay the canvas out again, keeping dragged cards. */
export function rebuildGraph(): void {
  void queryClient.invalidateQueries({ queryKey: ["canvas"] });
}

// ---------------------------------------------------------------------------
// Link Mode

export function setLinkMode(on: boolean): void {
  setState({ linkMode: on, linkSource: null });
  canvasBridge.engine?.setLinkMode(on);
  if (on) {
    focusGraph();
    say("Link mode ON — click two blocks in the graph to connect them.", 5000);
  } else {
    say("Link mode off.", 3000);
  }
}

export function toggleLinkMode(): void {
  setLinkMode(!getState().linkMode);
}

/** A card was clicked, `_on_node_clicked`. */
export function onCardClicked(name: string): void {
  const { linkMode, linkSource } = getState();
  if (!linkMode) {
    inspect(name);
    return;
  }
  if (linkSource === null) {
    setState({ linkSource: name });
    say(`Linking from ${name} — click another block.`, 5000);
    return;
  }
  setState({ linkSource: null });
  if (linkSource === name) {
    say("Link cancelled.", 3000);
    return;
  }
  openDialog({ kind: "link", u: linkSource, v: name });
}

/** A line was clicked: open the evidence behind it, `_on_edge_clicked`. */
export function onEdgeClicked(u: string, v: string): void {
  setState({ evidencePair: [u, v] });
  openTab("evidence");
}

// ---------------------------------------------------------------------------
// mutations, the server owns the truth

async function afterMutation(): Promise<void> {
  await queryClient.invalidateQueries();
}

async function attempt<T>(title: string, work: () => Promise<T>): Promise<T | undefined> {
  try {
    const result = await work();
    await afterMutation();
    return result;
  } catch (err) {
    messageBox(title, errorText(err));
    return undefined;
  }
}

export async function saveLink(u: string, v: string, relation: string): Promise<void> {
  const rel = relation.trim() || "associate";
  const done = await attempt("Link Entities", () => api.addLink(u, v, rel));
  if (done !== undefined) say(`Linked ${u} ↔ ${v}  (${rel}).`, 4000);
}

export async function confirmLead(lead: Lead): Promise<void> {
  try {
    await api.addLink(lead.u, lead.v, "confirmed lead", true);
  } catch (err) {
    messageBox("Leads", err instanceof ApiError && err.status === 409
      ? "That link already exists." : errorText(err));
    return;
  }
  await afterMutation();
  say(`Recorded a confirmed link: ${lead.u} — ${lead.v}.`, 5000);
}

export async function decideMerge(c: MergeCandidate, decision: "accepted" | "rejected"): Promise<void> {
  const done = await attempt("Identity Resolution", () => api.decideMerge(c, decision));
  if (done === undefined) return;
  say(decision === "accepted"
    ? `Merged ${c.name_a} and ${c.name_b} into one identity.`
    : `Recorded ${c.name_a} and ${c.name_b} as different people.`, 5000);
}

export async function undoMerge(name: string): Promise<void> {
  const done = await attempt("Identity Resolution", () => api.undoMerge(name));
  if (done !== undefined) say(`Undid the merge for ${name}.`, 5000);
}

export async function verifyLink(u: string, v: string, state: string): Promise<void> {
  const done = await attempt("Evidence", () => api.verifyLink(u, v, state));
  if (done !== undefined) say(`Marked ${u} — ${v} as ${state}.`, 4000);
}

/**
 * Save a case from the case form. Returns false to keep the form open, the
 * same outcome as the desktop's warning boxes, which leave nothing saved.
 */
export async function saveCaseForm(
  record: CaseRecord,
  mode: { kind: "new" } | { kind: "edit"; fir: string } | { kind: "review"; sourceToken: string },
): Promise<boolean> {
  const fir = record.fir_number.trim();
  const title = mode.kind === "review" ? "AI Extraction" : mode.kind === "edit" ? "Edit Case" : "New Case";
  if (!fir) {
    messageBox(title, "FIR Number is required.");
    return false;
  }
  if (mode.kind === "review") {
    const cases = await api.fetchCases();
    if (cases.some((c) => c.fir_number === fir)) {
      const overwrite = await confirmBox(
        title, `FIR ${fir} already exists. Overwrite it with this extracted version?`);
      if (!overwrite) return false;
    }
  }
  try {
    const result = await api.saveCase({
      case: { ...record, fir_number: fir },
      create: mode.kind === "new",
      original_fir: mode.kind === "edit" ? mode.fir : null,
      source_token: mode.kind === "review" ? mode.sourceToken : null,
    });
    await afterMutation();
    if (result.warning) messageBox(title, result.warning);
    if (mode.kind === "edit") showCase(fir);
    say(mode.kind === "review" ? `Case FIR ${fir} imported from document.`
      : mode.kind === "edit" ? `Case FIR ${fir} updated.` : `Case FIR ${fir} created.`, 4000);
    return true;
  } catch (err) {
    messageBox(title, errorText(err));
    return false;
  }
}

export async function addPerson(person: {
  name: string; role: string; fir: string | null;
  address: string; phone: string; aliases: string; notes: string;
}): Promise<boolean> {
  if (!person.name.trim()) {
    messageBox("Add Person", "Name is required.");
    return false;
  }
  const done = await attempt("Add Person", () => api.addPerson(person));
  if (done === undefined) return false;
  say(`Added ${person.name.trim()} (${person.role}).`, 4000);
  return true;
}

export async function commitImport(record: SourceRecord): Promise<boolean> {
  const done = await attempt("Import Data Source", () => api.commitSource(record));
  if (done === undefined) return false;
  say(`Imported ${record.entities.length} entities from ${record.source_file}.`, 5000);
  return true;
}

// ---------------------------------------------------------------------------
// files

/**
 * A file picker, as a promise. Resolves null when the analyst cancels. Must
 * be called from a user gesture, a click, a key, a palette choice.
 */
export function pickFile(accept: string): Promise<File | null> {
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = accept;
    input.style.display = "none";
    let settled = false;
    const finish = (file: File | null) => {
      if (settled) return;
      settled = true;
      input.remove();
      resolve(file);
    };
    input.addEventListener("change", () => finish(input.files?.[0] ?? null));
    input.addEventListener("cancel", () => finish(null));
    document.body.appendChild(input);
    input.click();
  });
}

export async function setPhotoFor(name: string | null): Promise<void> {
  if (!name) return;
  const file = await pickFile(".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp");
  if (!file) return;
  try {
    await api.uploadPhoto(name, file);
  } catch (err) {
    messageBox("Set Photo", `Could not save that photo:\n\n${errorText(err)}`);
    return;
  }
  await afterMutation();
  say(`Photo saved for ${name}.`, 4000);
}

export function setPhotoForSelection(): void {
  const name = requireEntity("attach a photo");
  if (name) void setPhotoFor(name);
}

export async function viewCaseSource(fir: string | null = getState().currentCase): Promise<void> {
  if (!fir) return;
  const { projection, k } = getState();
  try {
    const detail = await queryClient.fetchQuery({
      queryKey: ["case", fir, projection, k],
      queryFn: () => api.fetchCaseDetail(fir, projection, k),
    });
    if (!detail.has_source) {
      messageBox("View Source Document",
        "This case has no source document on file — either it was created manually, "
        + "or the saved copy is missing.");
      return;
    }
    window.open(api.caseSourceUrl(fir), "_blank", "noopener");
  } catch (err) {
    messageBox("View Source Document", errorText(err));
  }
}

export function editCurrentCase(): void {
  const fir = getState().currentCase;
  if (fir) openDialog({ kind: "case", mode: "edit", fir });
  else say("Select a case first.", 3000);
}

// ---------------------------------------------------------------------------
// AI

/**
 * Offer the settings dialog instead of an error, then re-check,
 * `_require_ai_configured`. Being told "no API key" and left to find the menu
 * yourself costs a demo a minute.
 */
export async function requireAi(): Promise<boolean> {
  let status;
  try {
    status = await api.fetchAiStatus();
  } catch (err) {
    messageBox("AI", errorText(err));
    return false;
  }
  if (status.configured) return true;
  const open = await confirmBox(
    "AI not configured",
    `No API key is set for ${status.label}.\n\nSet a provider and key now? The key is held `
    + "in the analysis server's memory for this session only and is never written to disk.");
  if (!open) return false;
  await new Promise<void>((resolve) => openDialog({ kind: "ai", after: resolve }));
  return (await api.fetchAiStatus()).configured;
}

/** Open FIR document: read a scan with the model, then review before saving. */
export async function openFirDocument(): Promise<void> {
  if (!(await requireAi())) return;
  const file = await pickFile(".png,.jpg,.jpeg,.webp,.pdf");
  if (!file) return;
  const id = ++messageSeq;
  setState({ message: { text: `Extracting case data from ${file.name}...`, id } });
  try {
    const result = await api.extractCase(file);
    openDialog({ kind: "case", mode: "review", draft: result.case, sourceToken: result.source_token });
  } catch (err) {
    messageBox("AI Extraction Failed",
      `Could not extract case data from this file:\n\n${errorText(err)}\n\n`
      + "You can fill the case in manually instead (New Case).");
  } finally {
    if (getState().message?.id === id) setState({ message: null });
  }
}

export async function openAsk(): Promise<void> {
  openTab("ask");
}

// ---------------------------------------------------------------------------
// panels, theme, print, palette

export function togglePanel(key: PanelKey, shown?: boolean): void {
  setState((s) => ({ panels: { ...s.panels, [key]: shown ?? !s.panels[key] } }));
  if (key !== "inspector" && (shown ?? getState().panels[key])) {
    setState({ bottomTab: key === "entities" ? "entities" : "log" });
  }
}

/** View > Reset panel layout: every panel back where it started. */
export function resetPanels(): void {
  setState({
    panels: { inspector: true, entities: true, log: true },
    bottomTab: "entities",
    sizes: { ...DEFAULT_SIZES },
  });
}

export function setTheme(theme: "dark" | "light"): void {
  if (getState().theme === theme) return;
  setState({ theme });
  document.documentElement.dataset.theme = theme;
  say(`Switched to the ${theme} theme.`, 4000);
}

export function toggleTheme(): void {
  setTheme(getState().theme === "dark" ? "light" : "dark");
}

/**
 * Print one element and nothing else. The browser's own dialog offers
 * "Save as PDF", which replaces the desktop's QPrinter viewport dance.
 *
 * A copy is printed from a root of its own, so nothing else on the page can
 * add a blank sheet. Canvases do not carry their pixels into a copy, so each
 * travels as an image of itself.
 */
export function printElement(element: Element | null): void {
  if (!element) return;
  const copy = element.cloneNode(true) as Element;
  const originals = element.querySelectorAll("canvas");
  copy.querySelectorAll("canvas").forEach((canvas, i) => {
    const img = document.createElement("img");
    try {
      img.src = originals[i].toDataURL("image/png");
    } catch {
      return;
    }
    img.style.width = originals[i].style.width;
    img.style.height = originals[i].style.height;
    canvas.replaceWith(img);
  });
  const root = document.createElement("div");
  root.id = "print-root";
  root.appendChild(copy);
  document.body.appendChild(root);
  document.body.classList.add("printing");
  const done = () => {
    root.remove();
    document.body.classList.remove("printing");
    window.removeEventListener("afterprint", done);
  };
  window.addEventListener("afterprint", done);
  window.print();
}

/** View > Print current view. A dossier prints its paper page only. */
export function printCurrentView(): void {
  const pane = document.querySelector(`[data-tab-pane="${CSS.escape(getState().activeTab)}"]`);
  printElement(pane?.querySelector(".paper-page") ?? pane ?? null);
}

export function openPalette(): void {
  setState({ paletteOpen: true });
}

export function closePalette(): void {
  setState({ paletteOpen: false });
}

export function setRibbonTab(name: string): void {
  setState({ ribbonTab: name });
}
