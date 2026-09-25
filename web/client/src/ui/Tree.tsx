// A QTreeWidget: one header, rows with a glyph, expanders, and the keyboard
// behaviour a tree is expected to have.

import { useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from "react";
import { Icon } from "../Icon";

export interface TreeNode {
  id: string;
  label: string;
  glyph?: string;
  /** A CSS colour for the glyph; the row's text colour otherwise. */
  glyphColor?: string;
  tip?: string;
  children?: TreeNode[];
}

interface Row {
  node: TreeNode;
  depth: number;
  parent: string | null;
}

export function Tree({ nodes, expanded, onToggle, onActivate, onContextMenu, label }: {
  label: string;
  nodes: TreeNode[];
  expanded: Set<string>;
  onToggle: (id: string, open: boolean) => void;
  onActivate?: (node: TreeNode, path: string[]) => void;
  onContextMenu?: (node: TreeNode, path: string[], e: MouseEvent) => void;
}) {
  const [focused, setFocused] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const body = useRef<HTMLDivElement>(null);

  const { rows, paths } = useMemo(() => {
    const rows: Row[] = [];
    const paths = new Map<string, string[]>();
    const walk = (list: TreeNode[], depth: number, trail: string[], parent: string | null) => {
      for (const node of list) {
        const path = [...trail, node.id];
        paths.set(node.id, path);
        rows.push({ node, depth, parent });
        if (node.children?.length && expanded.has(node.id)) walk(node.children, depth + 1, path, node.id);
      }
    };
    walk(nodes, 0, [], null);
    return { rows, paths };
  }, [nodes, expanded]);

  const activate = (node: TreeNode) => {
    setSelected(node.id);
    setFocused(node.id);
    onActivate?.(node, paths.get(node.id) ?? [node.id]);
  };

  const focusRow = (id: string) => {
    setFocused(id);
    body.current?.querySelector<HTMLElement>(`[data-id="${CSS.escape(id)}"]`)?.focus();
  };

  const onKey = (e: KeyboardEvent, index: number) => {
    const row = rows[index];
    const open = expanded.has(row.node.id);
    const hasChildren = !!row.node.children?.length;
    switch (e.key) {
      case "ArrowDown":
        if (rows[index + 1]) focusRow(rows[index + 1].node.id);
        break;
      case "ArrowUp":
        if (rows[index - 1]) focusRow(rows[index - 1].node.id);
        break;
      case "ArrowRight":
        if (hasChildren && !open) onToggle(row.node.id, true);
        else if (hasChildren && rows[index + 1]) focusRow(rows[index + 1].node.id);
        break;
      case "ArrowLeft":
        if (hasChildren && open) onToggle(row.node.id, false);
        else if (row.parent) focusRow(row.parent);
        break;
      case "Enter":
      case " ":
        activate(row.node);
        break;
      default:
        return;
    }
    e.preventDefault();
  };

  const current = focused && rows.some((r) => r.node.id === focused) ? focused : rows[0]?.node.id;

  return (
    <div className="tree">
      <div ref={body} className="tree-body" role="tree" aria-label={label}>
        {rows.map((row, index) => {
          const { node } = row;
          const hasChildren = !!node.children?.length;
          const open = expanded.has(node.id);
          return (
            <div key={node.id} data-id={node.id} role="treeitem"
              aria-level={row.depth + 1}
              aria-expanded={hasChildren ? open : undefined}
              aria-selected={selected === node.id}
              tabIndex={current === node.id ? 0 : -1}
              className={`tree-row ${selected === node.id ? "selected" : ""}`}
              style={{ paddingLeft: 8 + 16 * row.depth }}
              title={node.tip}
              onClick={() => activate(node)}
              onDoubleClick={() => hasChildren && onToggle(node.id, !open)}
              onContextMenu={(e) => {
                if (!onContextMenu) return;
                e.preventDefault();
                setSelected(node.id);
                onContextMenu(node, paths.get(node.id) ?? [node.id], e);
              }}
              onKeyDown={(e) => onKey(e, index)}
              onFocus={() => setFocused(node.id)}>
              <span className={`expander ${hasChildren ? (open ? "open" : "closed") : ""}`}
                onClick={(e) => {
                  if (!hasChildren) return;
                  e.stopPropagation();
                  onToggle(node.id, !open);
                }} />
              {node.glyph && (
                <span className="tree-glyph" style={{ color: node.glyphColor }}>
                  <Icon name={node.glyph} size={12} />
                </span>
              )}
              <span className="tree-label">{node.label}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function useExpansion(initial: string[]): [Set<string>, (id: string, open: boolean) => void] {
  const [expanded, setExpanded] = useState(() => new Set(initial));
  const toggle = (id: string, open: boolean) => setExpanded((s) => {
    const next = new Set(s);
    if (open) next.add(id);
    else next.delete(id);
    return next;
  });
  return [expanded, toggle];
}

