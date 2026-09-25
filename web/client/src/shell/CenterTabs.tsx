// The central tab strip, MainTabs. Closable, movable, one of each analysis.
//
// Every open tab stays mounted, as a QTabWidget keeps its pages: a tab you
// return to keeps its scroll, its selection and, for the canvas, its zoom.
// Inactive panes are hidden without being taken out of layout, so the canvas
// is never resized to nothing behind the analyst's back.

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "../Icon";
import * as a from "../state/actions";
import { useApp, type TabKind, type TabSpec } from "../state/store";
import { AskView } from "../views/AskView";
import { CaseDetailView } from "../views/CaseDetailView";
import { DisruptionView } from "../views/DisruptionView";
import { DossierView } from "../views/DossierView";
import { EvidenceView } from "../views/EvidenceView";
import { FindEntityView } from "../views/FindEntityView";
import { GraphView } from "../views/GraphView";
import { LeadsView } from "../views/LeadsView";
import { MovementView } from "../views/MovementView";
import { OverviewView } from "../views/OverviewView";
import { PatternsView } from "../views/PatternsView";
import { ResolutionView } from "../views/ResolutionView";
import { TimelineView } from "../views/TimelineView";

const VIEWS: Record<TabKind, (tab: TabSpec) => ReactNode> = {
  case: () => <CaseDetailView />,
  graph: () => <GraphView />,
  find: () => <FindEntityView />,
  patterns: () => <PatternsView />,
  overview: () => <OverviewView />,
  resolution: () => <ResolutionView />,
  evidence: () => <EvidenceView />,
  disruption: () => <DisruptionView />,
  leads: () => <LeadsView />,
  timeline: () => <TimelineView />,
  movement: () => <MovementView />,
  ask: () => <AskView />,
  profile: (tab) => <DossierView name={tab.name ?? ""} />,
};

export function CenterTabs() {
  const tabs = useApp((s) => s.tabs);
  const active = useApp((s) => s.activeTab);
  const [dragging, setDragging] = useState<string | null>(null);
  const stripRef = useRef<HTMLDivElement>(null);
  const [overflow, setOverflow] = useState(false);

  useLayoutEffect(() => {
    const strip = stripRef.current;
    if (!strip) return;
    const check = () => setOverflow(strip.scrollWidth > strip.clientWidth + 1);
    check();
    const observer = new ResizeObserver(check);
    observer.observe(strip);
    return () => observer.disconnect();
  }, [tabs]);

  // QTabBar scrolls the current tab into view; a tab opened past the right
  // edge would otherwise be active and invisible.
  useEffect(() => {
    stripRef.current?.querySelector<HTMLElement>(`[data-tab="${CSS.escape(active)}"]`)
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [active, tabs, overflow]);

  const step = (direction: 1 | -1) => {
    const index = tabs.findIndex((t) => t.id === active);
    const next = tabs[index + direction];
    if (next) a.activateTab(next.id);
  };

  return (
    <section className="center" aria-label="Views">
      <div className="center-tabs-row">
      <div ref={stripRef} className="center-tabs" role="tablist" aria-label="Open views"
        onWheel={(e) => {
          if (stripRef.current) stripRef.current.scrollLeft += e.deltaY || e.deltaX;
        }}
        onDragOver={(e) => dragging && e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          if (dragging) a.moveTab(dragging, null);
          setDragging(null);
        }}>
        {tabs.map((tab) => {
          const closable = !a.isPinned(tab.id);
          return (
            <div key={tab.id} role="tab" tabIndex={tab.id === active ? 0 : -1}
              aria-selected={tab.id === active}
              aria-controls={`pane-${tab.id}`}
              className={`center-tab ${closable ? "closable" : ""} ${dragging === tab.id ? "dragging" : ""}`}
              data-tab={tab.id}
              draggable
              onDragStart={(e) => {
                setDragging(tab.id);
                e.dataTransfer.effectAllowed = "move";
                e.dataTransfer.setData("text/plain", tab.title);
              }}
              onDragEnd={() => setDragging(null)}
              onDragOver={(e) => {
                if (!dragging || dragging === tab.id) return;
                e.preventDefault();
                e.stopPropagation();
              }}
              onDrop={(e) => {
                e.preventDefault();
                e.stopPropagation();
                if (dragging) a.moveTab(dragging, tab.id);
                setDragging(null);
              }}
              onClick={() => a.activateTab(tab.id)}
              onAuxClick={(e) => {
                if (e.button === 1 && closable) a.closeTab(tab.id);
              }}
              onKeyDown={(e) => {
                const index = tabs.findIndex((t) => t.id === tab.id);
                if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                  const next = tabs[(index + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
                  a.activateTab(next.id);
                  (e.currentTarget.parentElement?.querySelector(`[data-tab="${CSS.escape(next.id)}"]`) as HTMLElement | null)?.focus();
                } else if (e.key === "Delete" && closable) {
                  a.closeTab(tab.id);
                }
              }}>
              <span className="center-tab-title">{tab.title}</span>
              {closable && (
                <button type="button" className="tab-close" title="Close tab"
                  aria-label={`Close ${tab.title}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    a.closeTab(tab.id);
                  }}>
                  <Icon name="close" size={9} />
                </button>
              )}
            </div>
          );
        })}
      </div>
      {overflow && (
        <div className="tab-scroll">
          <button type="button" aria-label="Previous tab" title="Previous tab"
            disabled={tabs[0]?.id === active} onClick={() => step(-1)}>
            <span className="mirror"><Icon name="chevron_right" size={11} /></span>
          </button>
          <button type="button" aria-label="Next tab" title="Next tab"
            disabled={tabs[tabs.length - 1]?.id === active} onClick={() => step(1)}>
            <Icon name="chevron_right" size={11} />
          </button>
        </div>
      )}
      </div>
      <div className="center-panes">
        {tabs.map((tab) => (
          <div key={tab.id} id={`pane-${tab.id}`} role="tabpanel" aria-label={tab.title}
            data-tab-pane={tab.id}
            className={`tab-pane ${tab.id === active ? "active" : "inactive"}`}
            aria-hidden={tab.id !== active}>
            {VIEWS[tab.kind](tab)}
          </div>
        ))}
      </div>
    </section>
  );
}
