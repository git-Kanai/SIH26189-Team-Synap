// Ctrl+K, chrome.CommandPalette. Type a few letters, press Enter.
//
// It owns no behaviour: every row dispatches a command from the registry, so
// it cannot drift from the ribbon and the menus. Near the top of the window
// rather than dead centre, because the list grows downwards and a centred
// palette jumps as you type.

import { useEffect, useMemo, useRef, useState } from "react";
import { keysFor, rankPalette } from "../commands";
import { Icon } from "../Icon";
import { dp } from "../ui/DataTable";
import * as a from "../state/actions";
import { useApp } from "../state/store";

export function Palette() {
  const open = useApp((s) => s.paletteOpen);
  if (!open) return null;
  return <PaletteBody />;
}

function PaletteBody() {
  const [query, setQuery] = useState("");
  const [current, setCurrent] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const rows = useMemo(() => rankPalette(query), [query]);

  useEffect(() => input.current?.focus(), []);
  useEffect(() => setCurrent(0), [query]);
  useEffect(() => {
    list.current?.querySelector(`[data-index="${current}"]`)?.scrollIntoView({ block: "nearest" });
  }, [current]);

  const run = (index: number) => {
    const entry = rows[index];
    a.closePalette();
    entry?.command.run();
  };

  return (
    <div className="palette-scrim" onPointerDown={(e) => {
      if (e.target === e.currentTarget) a.closePalette();
    }}>
      <div className="palette" role="dialog" aria-label="Command palette"
        style={{ top: Math.max(dp(90), window.innerHeight / 8) }}>
        <input ref={input} className="palette-input" placeholder="Type a command…"
          aria-label="Type a command" value={query}
          aria-activedescendant={rows.length ? `palette-row-${current}` : undefined}
          aria-controls="palette-list"
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            const count = rows.length;
            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              if (count) setCurrent((c) => (c + (e.key === "ArrowDown" ? 1 : -1) + count) % count);
            } else if (e.key === "Enter") {
              e.preventDefault();
              if (count) run(current);
            } else if (e.key === "Escape") {
              e.preventDefault();
              a.closePalette();
            }
          }} />
        <div ref={list} id="palette-list" className="palette-list" role="listbox"
          aria-label="Commands">
          {rows.map((entry, index) => {
            const keys = keysFor(entry.command);
            return (
              <div key={`${entry.group}|${entry.label}`} id={`palette-row-${index}`}
                data-index={index} role="option" aria-selected={index === current}
                className={`palette-row ${index === current ? "current" : ""}`}
                title={entry.group}
                onPointerMove={() => setCurrent(index)}
                onClick={() => run(index)}>
                <Icon name={entry.command.glyph} size={dp(16)} />
                <span className="palette-label">{entry.label}</span>
                {keys && <span className="palette-keys">{keys}</span>}
              </div>
            );
          })}
          {rows.length === 0 && <div className="palette-row empty">No command matches.</div>}
        </div>
      </div>
    </div>
  );
}
