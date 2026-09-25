// Every view is a URL, the one thing the desktop has no answer to.
//
//   #/graph?cases=05/17,12/18&conf=0.9&layout=hierarchy
//   #/case/05%2F17
//   #/entity/Manoj%20Dutta
//   #/analysis/disruption
//
// The active tab and the lenses live in the fragment, so a link sent to a
// colleague opens this exact view, and Back returns to the previous tab.
// `cases=` with nothing after it means no cases at all, exactly as on the API.

import { LAYOUTS, type LayoutKind } from "../generated/layouts";
import * as a from "./actions";
import { DEFAULT_LAYOUT, getState, setState, subscribe, type AppState, type TabKind } from "./store";

const ANALYSES: TabKind[] = [
  "overview", "resolution", "evidence", "disruption", "leads", "timeline", "movement",
];
const PLAIN: TabKind[] = ["find", "patterns", "ask"];

function pathFor(s: AppState): string {
  const tab = s.tabs.find((t) => t.id === s.activeTab);
  if (!tab) return "/graph";
  switch (tab.kind) {
    case "graph": return "/graph";
    case "case": return s.currentCase ? `/case/${encodeURIComponent(s.currentCase)}` : "/case";
    case "profile": return `/entity/${encodeURIComponent(tab.name ?? "")}`;
    default:
      return ANALYSES.includes(tab.kind) ? `/analysis/${tab.kind}` : `/${tab.kind}`;
  }
}

function queryFor(s: AppState): string {
  const q = new URLSearchParams();
  if (s.projection.cases !== null) q.set("cases", s.projection.cases.join(","));
  if (s.projection.minConfidence > 0) q.set("conf", String(s.projection.minConfidence));
  if (s.projection.hypotheses) q.set("predicted", "1");
  if (s.layout !== DEFAULT_LAYOUT) q.set("layout", s.layout);
  // Slashes in FIR numbers read better unescaped, and are legal in a fragment.
  return q.toString().replaceAll("%2F", "/").replaceAll("%2C", ",");
}

export function hashFor(s: AppState): string {
  const query = queryFor(s);
  return `#${pathFor(s)}${query ? `?${query}` : ""}`;
}

/** Apply a fragment to the state. */
export function applyHash(hash: string): void {
  const raw = hash.replace(/^#/, "");
  const [path, query = ""] = raw.split("?");
  const q = new URLSearchParams(query);

  const cases = q.has("cases")
    ? (q.get("cases") ?? "").split(",").map((c) => c.trim()).filter(Boolean)
    : null;
  const conf = Math.max(0, Math.min(0.99, Number(q.get("conf") ?? 0) || 0));
  const layoutParam = q.get("layout");
  const layout: LayoutKind = LAYOUTS.some((l) => l.kind === layoutParam)
    ? layoutParam as LayoutKind : DEFAULT_LAYOUT;
  const s = getState();
  const projection = { minConfidence: conf, cases, hypotheses: q.get("predicted") === "1" };
  const same = JSON.stringify(projection) === JSON.stringify(s.projection);
  setState({ projection: same ? s.projection : projection });
  if (layout !== s.layout) a.setLayout(layout);

  const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
  const [head, arg] = parts;
  if (head === "case") {
    if (arg) a.showCase(arg);
    else a.activateTab("case");
  } else if (head === "entity" && arg) {
    a.openProfile(arg);
  } else if (head === "analysis" && ANALYSES.includes(arg as TabKind)) {
    a.openTab(arg as TabKind);
  } else if (PLAIN.includes(head as TabKind)) {
    a.openTab(head as TabKind);
  } else if (head === "graph" || !head) {
    a.focusGraph();
  }
}

/** Keep the address bar and the shell in step, both ways. */
export function installRoute(): () => void {
  let applying = false;
  if (window.location.hash) {
    applying = true;
    applyHash(window.location.hash);
    applying = false;
  }
  let lastPath = pathFor(getState());
  history.replaceState(null, "", hashFor(getState()));

  const unsubscribe = subscribe(() => {
    if (applying) return;
    const s = getState();
    const hash = hashFor(s);
    if (hash === window.location.hash) return;
    const path = pathFor(s);
    // A different view is a new history entry; a moved lens is not.
    if (path !== lastPath) history.pushState(null, "", hash);
    else history.replaceState(null, "", hash);
    lastPath = path;
  });

  const onPop = () => {
    applying = true;
    applyHash(window.location.hash);
    applying = false;
    lastPath = pathFor(getState());
  };
  window.addEventListener("popstate", onPop);
  return () => {
    unsubscribe();
    window.removeEventListener("popstate", onPop);
  };
}
