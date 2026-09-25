import os, sys, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from _bootstrap import DEMO, OUT  # noqa: F401

DATA = os.path.join(DEMO, "data", "cases.json")
BACKUP = DATA + ".testbak"
shutil.copy2(DATA, BACKUP)

failures = []
def check(label, cond, extra=""):
    print(("  OK   " if cond else "  FAIL ") + label + (f"  {extra}" if extra else ""))
    if not cond:
        failures.append(label)

try:
    from PyQt5.QtWidgets import QApplication
    import fir_network_gui_modern as m

    app = QApplication([])
    w = m.MainWindow()
    w.show()
    app.processEvents()

    print("\n-- baseline --")
    check("graph built", w.graph is not None and w.graph.number_of_nodes() == 10,
          f"{w.graph.number_of_nodes()} nodes")
    check("engine has ledger", len(w.engine.model.ledger.all()) > 0,
          f"{len(w.engine.model.ledger.all())} assertions")
    check("network analysis populated", len(w._network_analysis) == 10)
    check("roles assigned", all("role" in d for d in w._network_analysis.values()))

    print("\n-- edge styling data --")
    tiers = {d.get("tier") for _u, _v, d in w.graph.edges(data=True)}
    check("edges carry tiers", tiers.issubset({"corroborated", "single_source"}), str(tiers))
    confs = [d.get("confidence") for _u, _v, d in w.graph.edges(data=True)]
    check("edges carry confidence", all(isinstance(c, float) for c in confs))

    print("\n-- open every intelligence tab --")
    for name, fn in [("Resolution", w.open_resolution_tab), ("Evidence", w.open_evidence_tab),
                     ("Disruption", w.open_disruption_tab), ("Leads", w.open_leads_tab),
                     ("Timeline", w.open_timeline_tab), ("Ask", w.open_ask_tab)]:
        try:
            fn(); app.processEvents()
            check(f"{name} tab opened", True)
        except Exception as e:
            check(f"{name} tab opened", False, repr(e))

    check("evidence table filled", w.evidence_table.rowCount() == w.graph.number_of_edges(),
          f"{w.evidence_table.rowCount()} rows")
    check("disruption table filled", w.disruption_table.rowCount() > 0,
          f"{w.disruption_table.rowCount()} rows")
    check("leads table filled", w.leads_table.rowCount() > 0,
          f"{w.leads_table.rowCount()} rows")
    check("timeline table filled", w.timeline_table.rowCount() == 4,
          f"{w.timeline_table.rowCount()} rows")

    print("\n-- evidence detail --")
    w._on_evidence_row_clicked(0, 0); app.processEvents()
    txt = w.evidence_detail.toPlainText()
    check("evidence detail shows claims", "CLAIMS ON RECORD" in txt)
    check("evidence cites a source", ("FIR" in txt or ".csv" in txt or "Link Mode" in txt))
    check("evidence names a method", "method:" in txt)
    # a document-sourced link must cite the document it came from
    fir_row = next(i for i, (a, b, d) in enumerate(w._evidence_rows)
                   if "FIR" in "".join(w.engine.model.ledger.sources_for_pair(a, b)))
    w._on_evidence_row_clicked(fir_row, 0)
    check("FIR link cites its FIR", "FIR" in w.evidence_detail.toPlainText())

    print("\n-- confidence slider --")
    before = w.graph.number_of_edges()
    w.confidence_slider.setValue(96)
    w._on_confidence_committed(); app.processEvents()
    after = w.graph.number_of_edges()
    check("slider filters weak links", after < before, f"{before} -> {after}")
    w.confidence_slider.setValue(0)
    w._on_confidence_committed(); app.processEvents()
    check("slider restores", w.graph.number_of_edges() == before)

    print("\n-- predicted links toggle --")
    base = w.graph.number_of_edges()
    w.hypothesis_check.setChecked(True); app.processEvents()
    withhyp = w.graph.number_of_edges()
    check("hypotheses add edges", withhyp > base, f"{base} -> {withhyp}")
    hyp_tiers = {d.get("tier") for _u,_v,d in w.graph.edges(data=True)}
    check("hypothesis tier present", "hypothesis" in hyp_tiers)
    w.hypothesis_check.setChecked(False); app.processEvents()
    check("hypotheses removed", w.graph.number_of_edges() == base)

    print("\n-- timeline scrub --")
    w._on_timeline_changed(0); app.processEvents()
    check("timeline rewinds graph", w.graph.number_of_nodes() == 4,
          f"{w.graph.number_of_nodes()} nodes in 2017")
    w._on_timeline_reset(); app.processEvents()
    check("timeline restores", w.graph.number_of_nodes() == 10)

    print("\n-- graph canvas items --")
    w.refresh_graph_view(); app.processEvents()
    check("node items created", len(w._node_items) == 10, str(len(w._node_items)))
    check("edge items created", len(w._edge_items) == w.graph.number_of_edges())
    edge = list(w._edge_items.values())[0]
    check("edge shape is clickable", not edge.shape().isEmpty())

    print("\n-- import messy CDR + resolve --")
    from ingestion import normalize_cdr_csv
    rec = normalize_cdr_csv(os.path.join(DEMO, "information", "cdr_messy_sample.csv"))
    w.ingested_records.append(rec)
    w._sync_after_mutation(); app.processEvents()
    check("duplicates appear", w.graph.number_of_nodes() == 16, f"{w.graph.number_of_nodes()}")
    check("merge proposals found", len(w.engine.merge_candidates) >= 4,
          f"{len(w.engine.merge_candidates)}")

    w.open_resolution_tab(); app.processEvents()
    check("resolution table filled", w.resolution_table.rowCount() >= 4)

    n_before = w.graph.number_of_nodes()
    w.resolution_table.selectRow(0)
    w._on_accept_merge(); app.processEvents()
    check("merge collapses a node", w.graph.number_of_nodes() == n_before - 1,
          f"{n_before} -> {w.graph.number_of_nodes()}")

    merged = [n for n in w.graph.nodes() if len(w.engine.merged_names(n)) > 1]
    check("merged identity recorded", len(merged) == 1, str(merged))
    w.refresh_graph_view(); app.processEvents()
    badge = [i for i in w._node_items.values() if i.alias_count > 1]
    check("merge badge on card", len(badge) == 1)

    w.resolved_table.selectRow(0)
    w._on_undo_merge(); app.processEvents()
    check("undo restores node", w.graph.number_of_nodes() == n_before)

    print("\n-- reject proposal --")
    n_props = len(w.engine.merge_candidates)
    w.resolution_table.selectRow(0)
    w._on_reject_merge(); app.processEvents()
    check("rejected proposal disappears", len(w.engine.merge_candidates) == n_props - 1,
          f"{n_props} -> {len(w.engine.merge_candidates)}")

    print("\n-- verification --")
    w.open_evidence_tab(); app.processEvents()
    w._on_evidence_row_clicked(0, 0)
    w._set_evidence_verification("confirmed"); app.processEvents()
    states = [d.get("verification") for _u,_v,d in w.graph.edges(data=True)]
    check("verification applied", "confirmed" in states)

    print("\n-- recommendations include new analytics --")
    titles = [r["title"] for r in w._anomalies["recommendations"]]
    check("leads in recommendations", any("unrecorded link" in t for t in titles),
          str(len(titles)) + " recs")

    print("\n-- profile still works --")
    w._populate_profile("Anil Sharma"); app.processEvents()
    w.open_person_tab("Anil Sharma"); app.processEvents()
    check("person tab opens", "Anil Sharma" in w.person_tabs)

    w.close()
finally:
    shutil.copy2(BACKUP, DATA)
    os.remove(BACKUP)
    print("\n(cases.json restored from backup)")

print("\n" + ("ALL CHECKS PASSED" if not failures else f"FAILURES: {failures}"))
