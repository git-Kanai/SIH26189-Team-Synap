// The top row: the mark, the menus, and the global lenses and the command
// search, which the web version keeps in this row (WEB_PORT_PLAN §3a).
//
// The desktop keeps the case filter and the confidence floor on the Graph
// tab, so they vanish the moment the analyst looks at anything else, although
// both change what every view shows. Here they sit on the menu row, which had
// width to spare: agreed as an additive refinement to the faithful port
// (WEB_PORT_PLAN §3a). "Predicted links" joins them because it is a projection
// setting too, it changes the evidence table as well as the canvas.

import { useEffect, useRef, useState } from "react";
import { command, MENUS } from "../commands";
import { Icon } from "../Icon";
import { useOverview } from "../queries";
import * as a from "../state/actions";
import { useApp } from "../state/store";

export function BrandBar() {
  return (
    <header className="brand-bar">
      <span className="brand-glyph" role="img" aria-label="Criminal Network Analysis"
        title="Criminal Network Analysis" />
      <MenuBar />
      <span className="spacer" />
      <Lenses />
      {/* A doorway to the palette rather than a second search. */}
      <button type="button" className="command-search" onClick={a.openPalette}
        title="Search every command in the app  (Ctrl+K)">
        <Icon name="search" size={12} />
        <span>Search commands</span>
        <kbd>Ctrl K</kbd>
      </button>
    </header>
  );
}

// ---------------------------------------------------------------------------

function MenuBar() {
  const [open, setOpen] = useState<number | null>(null);
  const barRef = useRef<HTMLElement>(null);
  const state = useApp((s) => s);

  useEffect(() => {
    if (open === null) return;
    const close = (e: Event) => {
      if (!barRef.current?.contains(e.target as Node)) setOpen(null);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(null);
    };
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <nav className="menu-bar" ref={barRef} aria-label="Menu">
      {MENUS.map((menu, index) => (
        <div key={menu.title} className="menu-anchor">
          <button type="button" className="menu-title" aria-haspopup="menu"
            aria-expanded={open === index}
            onClick={() => setOpen(open === index ? null : index)}
            // A menu bar that is open follows the pointer, as every one does.
            onPointerEnter={() => open !== null && setOpen(index)}>
            {menu.title}
          </button>
          {open === index && (
            <div className="menu-popup" role="menu" aria-label={menu.title}>
              {menu.items.map((item, i) => {
                if (item === "-") return <hr key={i} />;
                const c = command(item.command);
                const checked = c.checked?.(state);
                const label = c.labelFor && item.shared ? c.labelFor(state) : item.label;
                return (
                  <button key={i} type="button" role={c.checked ? "menuitemcheckbox" : "menuitem"}
                    aria-checked={c.checked ? checked : undefined}
                    onClick={() => {
                      setOpen(null);
                      c.run();
                    }}>
                    <span className="menu-check" aria-hidden="true">{checked ? "✓" : ""}</span>
                    {label}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      ))}
    </nav>
  );
}

// ---------------------------------------------------------------------------

function Lenses() {
  const projection = useApp((s) => s.projection);
  const overview = useOverview();
  const [slider, setSlider] = useState(Math.round(projection.minConfidence * 100));
  const [casesOpen, setCasesOpen] = useState(false);
  const anchor = useRef<HTMLDivElement>(null);

  // A reset from elsewhere moves the slider with it.
  useEffect(() => setSlider(Math.round(projection.minConfidence * 100)), [projection.minConfidence]);

  useEffect(() => {
    if (!casesOpen) return;
    const close = (e: Event) => {
      if (!anchor.current?.contains(e.target as Node)) setCasesOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setCasesOpen(false);
    };
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [casesOpen]);

  const commit = () => a.commitConfidence(slider / 100);
  const firs = overview.data?.firs ?? [];
  const checked = (fir: string) => projection.cases === null || projection.cases.includes(fir);

  /** `_on_case_checkbox_toggled`: every box ticked is "all cases", i.e. no filter. */
  const toggleFir = (fir: string) => {
    const now = new Set(firs.filter(checked));
    if (now.has(fir)) now.delete(fir);
    else now.add(fir);
    void a.setCases(firs.length && now.size === firs.length ? null : firs.filter((f) => now.has(f)));
  };

  return (
    <div className="lenses" aria-label="What every view shows">
      <div className="popup-anchor" ref={anchor}>
        <button id="cases" type="button" className="lens-chip" aria-haspopup="true"
          aria-expanded={casesOpen} onClick={() => setCasesOpen((o) => !o)}
          title="Which cases every view shows">
          <span className="cap">Cases</span>
          <span className="lens-chip-value">{overview.data?.case_filter_label ?? "All Cases"}</span>
          <span className="chevron" aria-hidden="true" />
        </button>
        {casesOpen && (
          <div className="popup" role="dialog" aria-label="Cases">
            <label>
              <input id="cases-all" type="checkbox" checked={projection.cases === null}
                onChange={(e) => void a.setCases(e.target.checked ? null : [])} />
              All Cases
            </label>
            {firs.length > 0 && <hr />}
            {firs.map((fir) => (
              <label key={fir}>
                <input id={`case-${fir}`} type="checkbox" checked={checked(fir)}
                  onChange={() => toggleFir(fir)} />
                FIR {fir}
              </label>
            ))}
          </div>
        )}
      </div>

      <div className="lens-conf">
        <label className="cap" htmlFor="confidence">Conf</label>
        <input id="confidence" type="range" min={0} max={99} value={slider}
          style={{ ["--fill" as string]: `${slider}%` }}
          title="Hide links whose combined confidence is below this"
          onChange={(e) => setSlider(Number(e.target.value))}
          onPointerUp={commit} onKeyUp={commit} />
        <span className="lens-value mono">{a.confidenceLabel(slider / 100)}</span>
      </div>

      <label className="lens-chip lens-toggle" title="Overlay links predicted from shared associates">
        <span className="cap">Predicted</span>
        <input id="predicted" type="checkbox" className="switch" checked={projection.hypotheses}
          onChange={(e) => a.setHypotheses(e.target.checked)} />
      </label>
    </div>
  );
}
