// The left panel: the case file and the entity ontology, tabbed,
// `_build_sidebar` and `_build_ontology_panel`.

import { useEffect, useMemo, useState } from "react";
import { entityGlyph } from "../generated/icons";
import { useCases, useNodes } from "../queries";
import * as a from "../state/actions";
import { setState, useApp } from "../state/store";
import { Tree, useExpansion, type TreeNode } from "../ui/Tree";

/** `P.type_color` as a CSS variable, falling back to PERSON as it does. */
export function typeVar(nodeType: string | null | undefined): string {
  const kind = (nodeType || "person").toLowerCase();
  const known = ["person", "phone", "organization", "vehicle", "location"];
  return `var(--type-${known.includes(kind) ? kind : "person"})`;
}

export function Navigator() {
  const tab = useApp((s) => s.navTab);
  return (
    <section className="navigator" aria-label="Navigator">
      <div className="nav-tabs" role="tablist">
        {(["cases", "entities"] as const).map((key) => (
          <button key={key} type="button" role="tab" className="nav-tab"
            aria-selected={tab === key}
            onClick={() => setState({ navTab: key })}>
            {key === "cases" ? "Cases" : "Entities"}
          </button>
        ))}
      </div>
      <div className="nav-body">
        {tab === "cases" ? <CaseTree /> : <OntologyTree />}
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------------

/**
 * Cases start collapsed and only "All Cases" is open, which shows every FIR
 * and nothing else, expanding everything turned four cases into thirty rows.
 * Whatever the analyst opened stays open across data changes, because the ids
 * are the FIR numbers.
 */
function CaseTree() {
  const cases = useCases();
  const [expanded, toggle] = useExpansion(["all"]);
  const [menu, setMenu] = useState<{ fir: string; x: number; y: number } | null>(null);

  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", close);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", close);
    };
  }, [menu]);

  const nodes = useMemo((): TreeNode[] => {
    const faint = "var(--text-faint)";
    const person = typeVar("person");
    const children = (cases.data ?? []).map((c): TreeNode => {
      const id = `fir:${c.fir_number}`;
      const kids: TreeNode[] = [
        { id: `${id}:ps`, label: c.police_station, glyph: "station", glyphColor: faint,
          tip: `Police station: ${c.police_station}` },
        { id: `${id}:sections`, label: c.sections_of_law.join(", "),
          glyph: "tag", glyphColor: faint, tip: `Sections: ${c.sections_of_law.join(", ")}` },
        { id: `${id}:accused`, label: `Accused (${c.accused.length})`, glyph: "people", glyphColor: faint,
          children: c.accused.map((p, i) => ({
            id: `${id}:accused:${i}`, label: p.name, glyph: "type_person", glyphColor: person,
          })) },
      ];
      if (c.victims?.length) {
        kids.push({ id: `${id}:victims`, label: `Victims (${c.victims.length})`, glyph: "people",
          glyphColor: faint,
          children: c.victims.map((p, i) => ({
            id: `${id}:victims:${i}`, label: p.name, glyph: "type_person", glyphColor: person,
          })) });
      }
      return { id, label: `FIR ${c.fir_number}`, glyph: "case_open", glyphColor: faint,
               tip: [`FIR ${c.fir_number}`, c.year, c.police_station].filter(Boolean).join(" · "),
               children: kids };
    });
    return [{ id: "all", label: `All cases (${children.length})`, glyph: "grid", glyphColor: faint, children }];
  }, [cases.data]);

  const firOf = (path: string[]) => {
    const found = path.find((id) => /^fir:[^:]+$/.test(id));
    return found ? found.slice(4) : null;
  };

  return (
    <>
      <Tree label="Cases" nodes={nodes} expanded={expanded} onToggle={toggle}
        onActivate={(_node, path) => {
          const fir = firOf(path);
          if (fir) a.showCase(fir);
        }}
        onContextMenu={(_node, path, e) => {
          const fir = firOf(path);
          if (fir) setMenu({ fir, x: e.clientX, y: e.clientY });
        }} />
      {cases.isError && <p className="error-line">{cases.error.message}</p>}
      {menu && (
        <div className="context-menu" role="menu" style={{ left: menu.x, top: menu.y }}
          onPointerDown={(e) => e.stopPropagation()}>
          <button role="menuitem" type="button" onClick={() => {
            setMenu(null);
            a.openDialog({ kind: "case", mode: "edit", fir: menu.fir });
          }}>Edit Case...</button>
        </div>
      )}
    </>
  );
}

// ---------------------------------------------------------------------------

/**
 * Every entity the engine derived, grouped by type. Read-only on purpose: an
 * entity's ID comes from its name, so a palette that created typed entities
 * would be a silent route to two people becoming one. Types start open,
 * collapsed, a panel of two types shows two rows and nothing else.
 */
function OntologyTree() {
  const nodes = useNodes();
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());

  const tree = useMemo((): TreeNode[] => {
    const rows = nodes.data ?? [];
    const byType = new Map<string, typeof rows>();
    for (const n of rows) {
      const list = byType.get(n.node_type) ?? [];
      list.push(n);
      byType.set(n.node_type, list);
    }
    return [...byType.keys()].sort().map((type) => {
      const members = byType.get(type)!.sort((x, y) => (x.name < y.name ? -1 : 1));
      const title = type.charAt(0).toUpperCase() + type.slice(1);
      return {
        id: `type:${type}`,
        label: `${title} (${members.length})`,
        glyph: entityGlyph(type),
        glyphColor: typeVar(type),
        children: members.map((m) => ({
          id: `entity:${m.name}`,
          label: m.name,
          glyph: entityGlyph(type),
          glyphColor: typeVar(type),
          tip: `${m.name}\n${m.role || "Unclassified"} · ${m.degree} links`,
        })),
      };
    });
  }, [nodes.data]);

  const expanded = useMemo(
    () => new Set(tree.map((t) => t.id).filter((id) => !collapsed.has(id))), [tree, collapsed]);

  return (
    <Tree label="Entities by type" nodes={tree} expanded={expanded}
      onToggle={(id, open) => setCollapsed((s) => {
        const next = new Set(s);
        if (open) next.delete(id);
        else next.add(id);
        return next;
      })}
      onActivate={(node) => {
        if (!node.id.startsWith("entity:")) return;
        const name = node.id.slice(7);
        a.inspect(name);
        a.selectOnCanvas([name]);
      }} />
  );
}
