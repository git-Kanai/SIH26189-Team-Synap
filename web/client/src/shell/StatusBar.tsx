// Permanent state in segments, transient messages beside them,
// `_build_status_bar`. The counts carry the evidence tiers' own colours, so
// how much of the network rests on one source reads from any view.

import { useOverview } from "../queries";
import { useApp } from "../state/store";

export function StatusBar() {
  const message = useApp((s) => s.message);
  const overview = useOverview();
  const view = overview.data;
  const pending = view?.counts.merge_candidates ?? 0;
  const tiers = view?.tiers;

  return (
    <footer className="statusbar">
      <span className="seg"><b>{view?.stats.nodes ?? 0}</b> entities</span>
      <span className="seg"><b>{view?.stats.edges ?? 0}</b> links</span>
      <span className="seg tier-corroborated"><b>{tiers?.corroborated ?? 0}</b> corroborated</span>
      <span className="seg tier-single"><b>{tiers?.single_source ?? 0}</b> single source</span>
      <span className="seg">{view?.case_filter_status ?? ""}</span>
      <span className="message" role="status" aria-live="polite">
        {overview.isError ? `Could not reach the analysis server: ${overview.error.message}` : message?.text ?? ""}
      </span>
      <span className={`seg ${pending ? "alert" : ""}`}>
        {pending ? `${pending} to review` : "no merges pending"}
      </span>
      <span className="seg" title={
        "Ctrl+Shift+K to change provider, model or key.\n"
        + "The key is held in the analysis server's memory for this session only and never written to disk."}>
        {view?.ai_status ?? ""}
      </span>
    </footer>
  );
}
