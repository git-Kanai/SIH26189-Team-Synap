// The Network Graph tab: the canvas and its furniture.
//
// "The client owns the view, the server owns the truth." Selection, zoom,
// dragging, which layout, local and instant. The projection and the layout
// coordinates come from the server, because those are the engine's to decide.

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, type MutableRefObject } from "react";
import { fetchCanvas } from "../api";
import { canvasBridge } from "../canvas/bridge";
import { CanvasArea } from "../canvas/CanvasArea";
import type { CanvasEngine } from "../canvas/engine";
import { DARK, LIGHT } from "../theme/palette";
import { useOverview } from "../queries";
import * as a from "../state/actions";
import { getState, setState, useApp } from "../state/store";

/** The bridge as a ref, for the component that creates the engine. */
const engineRef: MutableRefObject<CanvasEngine | null> = {
  get current() {
    return canvasBridge.engine;
  },
  set current(engine) {
    canvasBridge.engine = engine;
  },
};

export function GraphView() {
  const projection = useApp((s) => s.projection);
  const layout = useApp((s) => s.layout);
  const explore = useApp((s) => s.explore);
  const year = useApp((s) => s.year);
  const trace = useApp((s) => s.trace);
  const pathSource = useApp((s) => s.pathSource);
  const theme = useApp((s) => s.theme);
  const linkMode = useApp((s) => s.linkMode);
  const linkSource = useApp((s) => s.linkSource);
  const overview = useOverview();

  const canvas = useQuery({
    queryKey: ["canvas", projection, layout, explore, year],
    // `known` and `k` are read at fetch time: neither changes what is drawn,
    // so neither belongs in the key.
    queryFn: () => fetchCanvas(projection, getState().k, layout, explore, canvasBridge.known, year),
    placeholderData: keepPreviousData,
  });

  // After every rebuild the whole arrangement becomes the pinned set, exactly
  // as refresh_graph_view overwrites _node_positions. The canvas has already
  // taken the payload by the time this runs.
  useEffect(() => {
    if (canvas.data && canvasBridge.engine) canvasBridge.known = canvasBridge.engine.layoutPositions();
  }, [canvas.data]);

  useEffect(() => {
    canvasBridge.engine?.setLinkMode(linkMode);
  }, [linkMode]);

  // A link source is shown as the selection, so the analyst can see it.
  useEffect(() => {
    if (linkSource) canvasBridge.engine?.select([linkSource]);
  }, [linkSource]);

  const path = useMemo(() => trace?.path ?? [], [trace]);
  const payload = canvas.data;

  let emptyMessage: string | null = null;
  if (canvas.isError) emptyMessage = `Could not load the network: ${canvas.error.message}`;
  else if (payload && payload.nodes.length === 0) {
    emptyMessage = projection.cases?.length === 0 && overview.data
      ? overview.data.case_filter_text
      : "Nothing in this projection — lower the confidence floor or select more cases.";
  }

  return (
    <div className="graph-view">
      {year !== null && (
        // The explore banner's reasoning: a view that silently shows less
        // than the whole network is a trap.
        <div className="explore-bar year-bar" role="status">
          <span>Showing the network as known at the end of <b>{year}</b></span>
          <span className="spacer" />
          <button type="button" onClick={() => a.setYear(null)}>Show all years</button>
        </div>
      )}
      <CanvasArea
        payload={payload}
        palette={theme === "light" ? LIGHT : DARK}
        busy={canvas.isFetching && !!payload}
        emptyMessage={emptyMessage}
        layout={layout}
        onLayout={a.setLayout}
        explore={explore}
        onExplore={a.setExplore}
        path={path}
        pathSource={pathSource}
        onSetPathSource={a.setPathSource}
        onTraceTo={(name) => void a.traceTo(name)}
        onClearPath={a.clearPath}
        onSelectionChange={(names) => setState({ selection: names })}
        onActivate={a.onCardClicked}
        onEdgeClick={a.onEdgeClicked}
        onPositionsChanged={() => {
          if (canvasBridge.engine) canvasBridge.known = canvasBridge.engine.layoutPositions();
        }}
        onOpenProfile={a.openProfile}
        onShowIn={(kind) => a.openTab(kind)}
        onSetPhoto={(name) => void a.setPhotoFor(name)}
        engineRef={engineRef}
      />
    </div>
  );
}
