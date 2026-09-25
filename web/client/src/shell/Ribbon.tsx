// The tabbed ribbon, chrome.Ribbon, RibbonPage and RibbonGroup.
//
// Commands are small by default, three icon-beside-label rows to a column;
// large is for the one or two that begin a workflow. That grid is what fits
// thirty commands into the space the old toolbar spent on thirteen.
//
// Clicking the active tab folds the body away (WEB_PORT_PLAN §3a, the second
// agreed refinement), as every ribbon application does. While folded, another
// tab opens as a flyout over the workspace and closes again once a command has
// run, so the canvas does not jump.

import { useEffect, useRef, useState } from "react";
import { command, keysFor, RIBBON, type RibbonGroup as Group } from "../commands";
import { Icon } from "../Icon";
import * as a from "../state/actions";
import { setState, useApp, type AppState } from "../state/store";

export function Ribbon() {
  const tab = useApp((s) => s.ribbonTab);
  const collapsed = useApp((s) => s.ribbonCollapsed);
  const [flyout, setFlyout] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!flyout) return;
    const close = (e: Event) => {
      if (!ref.current?.contains(e.target as Node)) setFlyout(false);
    };
    window.addEventListener("pointerdown", close);
    return () => window.removeEventListener("pointerdown", close);
  }, [flyout]);

  const choose = (name: string) => {
    if (name === tab && !flyout) {
      setState({ ribbonCollapsed: !collapsed });
      return;
    }
    a.setRibbonTab(name);
    if (collapsed) setFlyout(true);
  };

  const page = RIBBON.find((p) => p.name === tab) ?? RIBBON[0];
  const showBody = !collapsed || flyout;

  return (
    <div ref={ref} className={`ribbon ${collapsed ? "collapsed" : ""}`}>
      <div className="ribbon-header">
        <div className="ribbon-tabs" role="tablist" aria-label="Ribbon">
          {RIBBON.map((p) => (
            <button key={p.name} type="button" role="tab" className="ribbon-tab"
              aria-selected={p.name === tab}
              title={p.name === tab ? (collapsed ? "Show the ribbon" : "Hide the ribbon") : undefined}
              onClick={() => choose(p.name)}>
              {p.name}
            </button>
          ))}
        </div>
        <span className="spacer" />
        <button type="button" className="ribbon-fold"
          aria-label={collapsed ? "Show the ribbon" : "Hide the ribbon"}
          title={collapsed ? "Show the ribbon" : "Hide the ribbon"}
          aria-pressed={!collapsed}
          onClick={() => {
            setFlyout(false);
            setState({ ribbonCollapsed: !collapsed });
          }}>
          <Icon name="chevron_down" size={12} />
        </button>
      </div>
      {showBody && (
        <div className={`ribbon-body ${flyout ? "flyout" : ""}`} role="tabpanel" aria-label={page.name}
          onClick={(e) => {
            if (flyout && (e.target as HTMLElement).closest("button")) setFlyout(false);
          }}>
          {page.groups.map((g) => <RibbonGroup key={g.caption} group={g} />)}
        </div>
      )}
    </div>
  );
}

/** Lay commands into columns: a large one takes a column, small ones stack three high. */
function columns(group: Group): { size: "large" | "small"; ids: string[] }[] {
  const out: { size: "large" | "small"; ids: string[] }[] = [];
  for (const item of group.items) {
    const last = out[out.length - 1];
    if (item.size === "small" && last?.size === "small" && last.ids.length < 3) {
      last.ids.push(item.command);
    } else {
      out.push({ size: item.size, ids: [item.command] });
    }
  }
  return out;
}

function RibbonGroup({ group }: { group: Group }) {
  return (
    <div className="ribbon-group" role="group" aria-label={group.caption}>
      <div className="ribbon-grid">
        {columns(group).map((col, i) => (
          <div key={i} className={`ribbon-col ${col.size}`}>
            {col.ids.map((id) => <RibbonButton key={id} id={id} large={col.size === "large"} />)}
          </div>
        ))}
      </div>
      <div className="ribbon-caption">{group.caption}</div>
    </div>
  );
}

function tooltip(label: string, tip?: string, keys?: string): string | undefined {
  if (!tip) return keys ? `${label}  (${keys})` : undefined;
  return `${label}\n${tip}${keys ? `\n${keys}` : ""}`;
}

/** A large command's label sits on two short lines under its icon. */
function twoLines(label: string) {
  const at = label.indexOf(" ");
  if (at < 0) return label;
  return <>{label.slice(0, at)}<br />{label.slice(at + 1)}</>;
}

function RibbonButton({ id, large }: { id: string; large: boolean }) {
  const c = command(id);
  const label = useApp((s: AppState) => (c.labelFor ? c.labelFor(s) : c.label));
  const checked = useApp((s: AppState) => (c.checked ? c.checked(s) : undefined));
  return (
    <button type="button" className={large ? "ribbon-large" : "ribbon-small"}
      data-command={id}
      aria-pressed={checked}
      title={tooltip(label, c.tip, keysFor(c))}
      onClick={() => c.run()}>
      <Icon name={c.glyph} size={large ? 22 : 13} />
      <span className="label">{large ? twoLines(label) : label}</span>
    </button>
  );
}
