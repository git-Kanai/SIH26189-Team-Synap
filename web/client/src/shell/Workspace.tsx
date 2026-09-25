// The body of the window: navigator | views | inspector, with the bottom
// docks spanning the full width beneath, as QMainWindow gives its bottom
// dock area the corners. Every boundary drags.

import { useRef, type PointerEvent } from "react";
import { getState, setState, useApp, type Sizes } from "../state/store";
import { CenterTabs } from "./CenterTabs";
import { BottomDock, InspectorDock } from "./Docks";
import { Navigator } from "./Navigator";

// In CSS pixels: how narrow and how wide each panel may be dragged.
const LIMITS: Record<keyof Sizes, [number, number]> = {
  nav: [180, 420],
  inspector: [240, 640],
  bottom: [64, 480],
};

export function Workspace() {
  const panels = useApp((s) => s.panels);
  const sizes = useApp((s) => s.sizes);
  const bottom = panels.entities || panels.log;

  const columns = [`${sizes.nav}px`, "auto", "minmax(0, 1fr)"];
  if (panels.inspector) columns.push("auto", `${sizes.inspector}px`);

  return (
    <main className="workspace"
      style={{ gridTemplateRows: bottom ? `minmax(0, 1fr) auto ${sizes.bottom}px` : "minmax(0, 1fr)" }}>
      <div className="workspace-top" style={{ gridTemplateColumns: columns.join(" ") }}>
        <Navigator />
        <Splitter axis="x" size="nav" sign={1} />
        <CenterTabs />
        {panels.inspector && <Splitter axis="x" size="inspector" sign={-1} />}
        {panels.inspector && <InspectorDock />}
      </div>
      {bottom && <Splitter axis="y" size="bottom" sign={-1} />}
      {bottom && <BottomDock />}
    </main>
  );
}

function Splitter({ axis, size, sign }: { axis: "x" | "y"; size: keyof Sizes; sign: 1 | -1 }) {
  const start = useRef<{ pointer: number; at: number; value: number } | null>(null);

  const move = (e: PointerEvent) => {
    const s = start.current;
    if (!s || s.pointer !== e.pointerId) return;
    const delta = ((axis === "x" ? e.clientX : e.clientY) - s.at) * sign;
    const [lo, hi] = LIMITS[size];
    const value = Math.round(Math.max(lo, Math.min(hi, s.value + delta)));
    setState((st) => ({ sizes: { ...st.sizes, [size]: value } }));
  };

  return (
    <div className={`splitter ${axis}`} role="separator"
      aria-orientation={axis === "x" ? "vertical" : "horizontal"}
      aria-valuenow={getState().sizes[size]} tabIndex={0}
      onPointerDown={(e) => {
        e.preventDefault();
        e.currentTarget.setPointerCapture(e.pointerId);
        start.current = {
          pointer: e.pointerId,
          at: axis === "x" ? e.clientX : e.clientY,
          value: getState().sizes[size],
        };
      }}
      onPointerMove={move}
      onPointerUp={(e) => {
        start.current = null;
        if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
      }}
      onKeyDown={(e) => {
        const step = (e.key === "ArrowRight" || e.key === "ArrowDown" ? 8 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -8 : 0) * sign;
        if (!step) return;
        e.preventDefault();
        const [lo, hi] = LIMITS[size];
        setState((st) => ({ sizes: { ...st.sizes, [size]: Math.max(lo, Math.min(hi, st.sizes[size] + step)) } }));
      }} />
  );
}
