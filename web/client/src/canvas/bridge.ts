// The one canvas, reachable from outside React.
//
// The ribbon's zoom, selection and layout commands act on the canvas the way
// the desktop's QActions act on `self.graph_view`, from wherever they are
// triggered. The Network Graph tab stays mounted for the life of the shell,
// so there is exactly one engine to hold.

import type { CanvasEngine } from "./engine";

export const canvasBridge: {
  engine: CanvasEngine | null;
  /**
   * Positions of every card on screen, in layout space, `_node_positions`.
   * Sent as pinned points when the projection changes, so a dragged
   * arrangement survives; discarded when the layout or the explore root
   * changes, because asking for a different arrangement is exactly when the
   * old one must not be honoured.
   */
  known: Record<string, [number, number]>;
} = { engine: null, known: {} };
