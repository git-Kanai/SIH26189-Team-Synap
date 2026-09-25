// Find Entity, a searchable version of the entity list, in its own tab.

import { useEffect, useMemo, useRef, useState } from "react";
import { Icon } from "../Icon";
import { useEntities } from "../queries";
import * as a from "../state/actions";
import { useApp } from "../state/store";
import type { EntityRow } from "../types";
import { DataTable, type Column } from "../ui/DataTable";

const COLUMNS: Column<EntityRow>[] = [
  { header: "Entity", weight: 36, text: (r) => r.name },
  { header: "Type", weight: 18, text: (r) => r.role },
  { header: "Linked Case(s)", weight: 46, text: (r) => r.source },
];

export function FindEntityView() {
  const entities = useEntities();
  const [text, setText] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const focus = useApp((s) => s.findFocus);

  // Opening the tab, or asking for it again, puts the cursor in the box.
  useEffect(() => {
    input.current?.focus();
  }, [focus]);

  const rows = useMemo(() => {
    const needle = text.trim().toLowerCase();
    return (entities.data ?? []).filter((r) => r.name.toLowerCase().includes(needle));
  }, [entities.data, text]);
  const total = entities.data?.length ?? 0;

  return (
    <div className="find-entity">
      <label className="find-bar" htmlFor="find-entity">
        <Icon name="search" size={14} />
        <input ref={input} id="find-entity" className="line-edit" type="search"
          placeholder="Search by name..." aria-label="Search by name" value={text}
          onChange={(e) => setText(e.target.value)} />
        {entities.data && (
          <span className="find-count mono" aria-live="polite">
            {text.trim() ? `${rows.length} of ${total}` : `${total}`} rows
          </span>
        )}
      </label>
      <p className="find-hint">Search every person on record. Click a row to open their full profile.</p>
      <DataTable label="Entities found" dense height="fill" columns={COLUMNS} rows={rows}
        rowKey={(r, i) => `${r.name}|${i}`}
        empty={!entities.data ? undefined
          : total ? `Nobody on record matches “${text.trim()}”.` : "Nobody is on record yet."}
        onRowClick={(r) => a.openProfile(r.name)} />
    </div>
  );
}
