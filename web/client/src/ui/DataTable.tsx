// One table treatment for every list in the shell, `apply_table_density`,
// `apply_column_weights` and `apply_single_line_cells`, in one component.
//
// Two kinds of table, as on the desktop:
//   wrap (default)  an intelligence table: long text wraps and the row grows
//                   with it, because an elided sentence is information lost;
//   dense           a list in a dock: one line per row, elided, the full text
//                   on the cell's tooltip.
//
// Widths are weights, re-applied whenever the table's width changes. Equal
// columns gave the word "High" the same room as a twelve-word sentence on the
// desktop, and a column is never narrower than its own (uppercased) header.

import {
  useLayoutEffect, useMemo, useRef, useState,
  type CSSProperties, type KeyboardEvent, type ReactNode,
} from "react";
import { DESKTOP_DPR } from "../canvas/transform";

/** A desktop device pixel, in CSS pixels. */
export const dp = (n: number) => n / DESKTOP_DPR;

export interface Column<T> {
  header: string;
  weight: number;
  text: (row: T) => string;
  mono?: boolean;
  align?: "left" | "right";
  cellStyle?: (row: T) => CSSProperties | undefined;
  tip?: (row: T) => string;
  /** Drawn content where plain text is not enough, an icon beside a name. */
  render?: (row: T) => ReactNode;
  /** Never narrower than its widest cell, `ResizeToContents`. */
  fitContent?: boolean;
}

export interface DataTableProps<T> {
  label: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T, index: number) => string;
  dense?: boolean;
  /** Shown as the one row of an empty table, as the desktop does. */
  empty?: string;
  selected?: number | null;
  onSelect?: (index: number) => void;
  onRowClick?: (row: T, index: number) => void;
  onRowDoubleClick?: (row: T, index: number) => void;
  /**
   * "fill": the table fills its panel and scrolls inside it. A number: sized
   * to its rows up to this many desktop pixels, so a page of tables scrolls
   * as one, `_size_table_to_contents`.
   */
  height?: "fill" | number;
  minHeight?: number;
  className?: string;
}

// What styles.css sets on a header and a cell, for measuring.
const HEADER_FONT = '600 9px "IBM Plex Sans", system-ui, sans-serif';
const HEADER_TRACKING = 0.09 * 9;
const BODY_FONT = '12px "IBM Plex Sans", system-ui, sans-serif';
const MONO_FONT = '11.5px "IBM Plex Mono", Consolas, monospace';
const CELL_PADDING = 20;
let measurer: CanvasRenderingContext2D | null = null;

function measure(text: string, font: string): number {
  measurer ??= document.createElement("canvas").getContext("2d");
  if (!measurer) return text.length * 8;
  measurer.font = font;
  return measurer.measureText(text).width;
}

/** A column is never narrower than its own header, as it is drawn. */
function headerFloor(text: string): number {
  const caps = text.toUpperCase();
  return Math.max(32, measure(caps, HEADER_FONT) + HEADER_TRACKING * caps.length + CELL_PADDING + 4);
}

/** `apply_column_weights._Weighter.apply`, in CSS pixels. */
export function columnWidths(available: number, weights: number[], floors: number[]): number[] {
  const total = weights.reduce((s, w) => s + w, 0) || 1;
  let widths = weights.map((w, i) => Math.max(floors[i], Math.floor(available * w / total)));
  const overflow = widths.reduce((s, w) => s + w, 0) - available;
  const slack = widths.map((w, i) => w - floors[i]);
  const give = slack.reduce((s, x) => s + x, 0);
  if (overflow > 0 && give > 0) {
    widths = widths.map((w, i) => w - Math.floor(overflow * slack[i] / give));
  }
  const last = widths.length - 1;
  widths[last] = Math.max(floors[last], available - widths.slice(0, last).reduce((s, w) => s + w, 0));
  return widths;
}

/**
 * Qt wraps at word boundaries and elides a word too long for its line, where
 * the browser would break it mid-word ("transacte / d"). Each word is its own
 * box that can shrink to the cell and elide.
 */
function wordsOf(text: string): ReactNode {
  if (!text) return text;
  return text.split(/(\s+)/).map((part, i) =>
    i % 2 ? part : <span key={i} className="word">{part}</span>);
}

export function DataTable<T>(props: DataTableProps<T>) {
  const { columns, rows, dense = false, height = 480 } = props;
  const scrollRef = useRef<HTMLDivElement>(null);
  const [available, setAvailable] = useState(0);

  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const measure = () => setAvailable(el.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const floors = useMemo(() => columns.map((c) => {
    let floor = headerFloor(c.header);
    if (c.fitContent) {
      const font = c.mono ? MONO_FONT : BODY_FONT;
      for (const row of rows) floor = Math.max(floor, measure(c.text(row), font) + CELL_PADDING + 2);
    }
    return Math.ceil(floor);
  }), [columns, rows]);
  const widths = available > 0
    ? columnWidths(available, columns.map((c) => c.weight), floors)
    : columns.map(() => undefined);

  const showEmpty = rows.length === 0 && props.empty;
  const style: CSSProperties = {};
  if (height !== "fill") style.maxHeight = dp(height);
  if (props.minHeight) style.minHeight = dp(props.minHeight);

  const onKey = (e: KeyboardEvent) => {
    if (!props.onSelect || !rows.length) return;
    const current = props.selected ?? -1;
    let next = current;
    if (e.key === "ArrowDown") next = Math.min(rows.length - 1, current + 1);
    else if (e.key === "ArrowUp") next = Math.max(0, current - 1);
    else if (e.key === "Enter" && current >= 0) {
      props.onRowDoubleClick?.(rows[current], current);
      return;
    } else return;
    e.preventDefault();
    props.onSelect(next);
    props.onRowClick?.(rows[next], next);
  };

  return (
    <div
      ref={scrollRef}
      className={`data-table ${dense ? "dense" : "wrap"} ${height === "fill" ? "fill" : "sized"} ${props.className ?? ""}`}
      style={style}
      tabIndex={props.onSelect ? 0 : undefined}
      onKeyDown={onKey}
    >
      <table aria-label={props.label}>
        <colgroup>
          {columns.map((_c, i) => <col key={i} style={{ width: widths[i] }} />)}
        </colgroup>
        <thead>
          <tr>
            {columns.map((c, i) => <th key={i} scope="col">{c.header}</th>)}
          </tr>
        </thead>
        <tbody>
          {showEmpty ? (
            <tr className="empty-row">
              <td colSpan={columns.length}>{props.empty}</td>
            </tr>
          ) : rows.map((row, index) => (
            <tr
              key={props.rowKey(row, index)}
              aria-selected={props.selected === index}
              className={props.selected === index ? "selected" : undefined}
              onClick={() => {
                props.onSelect?.(index);
                props.onRowClick?.(row, index);
              }}
              onDoubleClick={() => props.onRowDoubleClick?.(row, index)}
            >
              {columns.map((c, i) => {
                const text = c.text(row);
                const classes = [c.mono ? "mono" : "", c.align === "right" ? "right" : ""]
                  .filter(Boolean).join(" ");
                return (
                  <td key={i} className={classes || undefined} style={c.cellStyle?.(row)}
                    title={c.tip ? c.tip(row) : text || undefined}>
                    {c.render ? c.render(row) : dense ? text : wordsOf(text)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
