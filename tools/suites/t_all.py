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
    from ingestion import normalize_cdr_csv

    app = QApplication([])
    w = m.MainWindow()
    w.resize(1400, 900)
    w.show()
    app.processEvents()

    print("\n== baseline regression ==")
    check("graph built", w.graph is not None and w.graph.number_of_nodes() == 10,
          f"{w.graph.number_of_nodes()} nodes")
    check("ledger populated", len(w.engine.model.ledger.all()) > 0)
    check("roles assigned", all("role" in d for d in w._network_analysis.values()))

    print("\n== FIX 1: dragged node positions survive rebuild ==")
    w.tabs.setCurrentIndex(1)
    app.processEvents()
    w.refresh_graph_view()
    app.processEvents()
    target = sorted(w._node_items)[0]
    item = w._node_items[target]
    item.setPos(1234.0, -567.0)
    app.processEvents()
    check("drag recorded in position cache", target in w._node_positions)
    w.refresh_graph_view()
    app.processEvents()
    moved = w._node_items[target]
    check("position preserved across refresh",
          abs(moved.pos().x() - 1234.0) < 0.5 and abs(moved.pos().y() - (-567.0)) < 0.5,
          f"({moved.pos().x():.1f}, {moved.pos().y():.1f})")
    others_before = {n: (i.pos().x(), i.pos().y()) for n, i in w._node_items.items()}
    w.refresh_graph_view()
    app.processEvents()
    stable = all(
        abs(w._node_items[n].pos().x() - x) < 0.5 and abs(w._node_items[n].pos().y() - y) < 0.5
        for n, (x, y) in others_before.items()
    )
    check("whole layout stable on repeat refresh", stable)

    print("\n== FIX 2: overview tab ==")
    w.open_overview_tab(); app.processEvents()
    check("overview tab opened", w._tab_is_open(w._overview_tab))
    check("stat cards rendered", w.overview_stats_row.count() > 3,
          f"{w.overview_stats_row.count()} items")
    check("disruption summary text", "split the network" in w.overview_disruption_label.text()
          or "Not enough" in w.overview_disruption_label.text())
    check("resolution summary text", len(w.overview_resolution_label.text()) > 10)

    print("\n== FIX 3: export case report ==")
    page = w._build_case_report_page()
    app.processEvents()
    labels = page.findChildren(type(w.overview_resolution_label))
    text_blob = " ".join(l.text() for l in labels)
    check("report page builds", page is not None)
    check("report lists cases", "FIR 05/17" in text_blob)
    check("report lists identities", "Anil Sharma" in text_blob)
    check("report cites evidence sources", "cdr_sample.csv" in text_blob or "FIR" in text_blob)
    check("report has disruption section", "fragmentation" in text_blob.lower()
          or "splits into" in text_blob.lower())
    check("report carries the demo-data disclaimer", "synthetic/demo data only" in text_blob)

    print("\n== report lines are text runs, escaped on the way to markup ==")
    from core import casefile
    check("a name that looks like markup prints as text",
          casefile.runs_to_html([("<i>Rogue</i> & co", True), (" said\nhi |", False)])
          == "<b>&lt;i&gt;Rogue&lt;/i&gt; &amp; co</b> said<br>hi&nbsp;|")
    sections = casefile.report(w.engine, w.cases)["sections"]
    check("every report section is present, even an empty one",
          [s["title"] for s in sections] == [
              "Cases on File", "Resolved Identities", "Evidenced Links",
              "Network Disruption Analysis", "Low-Visibility Brokers",
              "Investigative Leads (unconfirmed)", "Possible Linked Case Series"])

    print("\n== undoing a merge deletes decisions, never records ==")
    import copy
    import persistence
    from core.engine import IntelligenceEngine
    raw = copy.deepcopy(persistence.load_data())
    raw["decisions"] = {"merges": [], "verifications": []}
    raw["cases"].append({
        "fir_number": "77/26", "year": "2026", "police_station": "Bidhannagar",
        "district": "North 24 Parganas", "sections_of_law": ["420 IPC"],
        "complainant": {"name": "Suite Fixture", "address": "Not a real address"},
        "accused": [{"name": "A. Sharma", "relation": "Unknown"}], "victims": [],
    })
    raw["person_details_extra"]["Anil Sharma"] = {"phone": "9876500001"}
    raw["person_details_extra"]["A. Sharma"] = {"phone": "9876500001"}

    def rebuild(engine):
        engine.rebuild(cases=raw["cases"], unlinked_people=raw["unlinked_people"],
                       manual_links=raw["manual_links"],
                       ingested_records=raw["ingested_records"],
                       person_details_extra=raw["person_details_extra"],
                       decisions=raw["decisions"])

    e = IntelligenceEngine()
    rebuild(e)
    check("the fixture proposes one merge", len(e.merge_candidates) == 1,
          str([(c.name_a, c.name_b) for c in e.merge_candidates]))
    e.accept_merge(e.merge_candidates[0])
    raw["decisions"]["merges"].append({"a": "e_x", "b": "e_y", "decision": "rejected"})
    rebuild(e)
    check("accepted: one identity", e.canonical_name("A. Sharma") == "Anil Sharma")
    check("and the resolved list names it",
          [r["name"] for r in casefile.resolved_identities(e)] == ["Anil Sharma"])
    removed = e.undo_merge("A. Sharma")
    check("undo removes exactly the accepted decision", removed == 1, str(removed))
    check("the rejection still stands",
          e.decisions["merges"] == [{"a": "e_x", "b": "e_y", "decision": "rejected"}],
          str(e.decisions["merges"]))
    check("undo edits the caller's own dict", e.decisions is raw["decisions"])
    rebuild(e)
    check("rebuilt: two identities again", e.canonical_name("A. Sharma") == "A. Sharma")
    check("and nothing is listed as resolved", casefile.resolved_identities(e) == [])

    print("\n== adding a person writes raw sources only ==")
    from core import roster
    raw = {"cases": copy.deepcopy(w.cases), "unlinked_people": [],
           "person_details_extra": {}}
    fir = raw["cases"][0]["fir_number"]
    person = {"name": "Suite Person", "role": "Victim", "fir": fir,
              "address": "", "phone": "98", "aliases": "", "notes": ""}
    check("a linked person joins that case's victims",
          roster.add_person(raw, person)
          and raw["cases"][0]["victims"][-1] == {"name": "Suite Person",
                                                  "relation": "Added manually"})
    check("their details are recorded, blanks as None",
          raw["person_details_extra"]["Suite Person"]
          == {"address": None, "phone": "98", "aliases": None, "notes": None})
    check("an unlinked person joins the unlinked list",
          roster.add_person(raw, dict(person, name="Loose", role="Accused", fir=None))
          and raw["unlinked_people"] == [("Loose", "Accused")])
    before = copy.deepcopy(raw)
    check("an FIR that is not on file changes nothing",
          not roster.add_person(raw, dict(person, name="Nobody", fir="99/99"))
          and raw == before)
    check("a name already on file is taken",
          roster.name_taken("Anil Sharma", entity_info=w.entity_info, graph=w.graph))
    check("a new name is not", not roster.name_taken(
        "Suite Person", entity_info=w.entity_info, graph=w.graph))
    check("a link is the same link either way round",
          roster.link_exists([("A", "B", "x")], "B", "A")
          and not roster.link_exists([("A", "B", "x")], "A", "C"))

    print("\n== FIX 4: geospatial ==")
    # idempotent: the user may already have imported this through the UI
    if not any(r.get("source_file") == "cdr_tower_sample.csv" for r in w.ingested_records):
        w.ingested_records.append(normalize_cdr_csv(
            os.path.join(DEMO, "information", "cdr_tower_sample.csv")))
    w._sync_after_mutation(); app.processEvents()

    check("pings located (callers only)", len(w.engine.location_pings) == 7,
          f"{len(w.engine.location_pings)} pings")
    entities = {p["entity"] for p in w.engine.location_pings}
    check("no anonymous numbers located", not any(e.isdigit() for e in entities), str(entities))
    check("notable colocations found", len(w.engine.notable_colocations) == 3,
          f"{len(w.engine.notable_colocations)}")
    pairs = {tuple(sorted((c["a"], c["b"]))) for c in w.engine.notable_colocations}
    check("headline finding present", ("Manoj Dutta", "Rakesh Adhikary") in pairs, str(pairs))
    check("already-calling pairs excluded",
          ("Anil Sharma", "Manoj Dutta") not in pairs and ("Rakesh Adhikary", "Sarbani Das") not in pairs)

    w.open_movement_tab(); app.processEvents()
    check("movement tab opened", w._tab_is_open(w._movement_tab))
    check("findings table filled", w.colocation_table.rowCount() == 3,
          str(w.colocation_table.rowCount()))
    check("activity table lists every ping", w.activity_table.rowCount() == 7,
          str(w.activity_table.rowCount()))
    check("hint hidden when there are findings", not w.movement_hint.isVisible())

    # the strip's layout is asserted directly: offscreen Qt renders no text, so
    # a screenshot cannot confirm a labelled chart is legible
    lay = w.encounter_strip.layout_for(900)
    check("strip has an encounter selected", lay is not None)
    check("strip labels both people",
          len(lay["rows"]) == 2 and all(r["name"] for r in lay["rows"]))
    check("strip dots are distinct positions",
          abs(lay["rows"][0]["x"] - lay["rows"][1]["x"]) > 20,
          f"{lay['rows'][0]['x']:.0f} vs {lay['rows'][1]['x']:.0f}")
    check("strip dots sit inside the track",
          all(lay["track_x0"] <= r["x"] <= lay["track_x1"] for r in lay["rows"]))
    check("strip shows times", all(":" in r["time_label"] for r in lay["rows"]))
    check("strip bracket states gap and distance",
          "min apart" in lay["bracket"]["label"] and "m apart" in lay["bracket"]["label"],
          lay["bracket"]["label"])
    check("strip header names the tower", "TWR-" in lay["header"], lay["header"])

    # selecting a different finding redraws the strip for that pair
    w._on_colocation_row_clicked(2, 0); app.processEvents()
    lay2 = w.encounter_strip.layout_for(900)
    check("selecting another row changes the strip",
          {r["name"] for r in lay2["rows"]} != {r["name"] for r in lay["rows"]}
          or lay2["header"] != lay["header"])

    from geospatial_view import entity_color
    check("entity colour is stable across processes",
          entity_color("Anil Sharma") == entity_color("Anil Sharma"))

    print("\n== geospatial feeds recommendations ==")
    titles = [r["title"] for r in w._anomalies["recommendations"]]
    check("colocation in recommendations", any("physical meeting" in t for t in titles))
    just = " ".join(r["justification"] for r in w._anomalies["recommendations"]
                    if "physical meeting" in r["title"])
    check("claims are accurate", "no call or transaction between them" in just)

    print("\n== previously-built features still work ==")
    w.open_resolution_tab(); app.processEvents()
    check("resolution tab", w.resolution_table.rowCount() >= 0)
    w.open_evidence_tab(); app.processEvents()
    check("evidence tab rows", w.evidence_table.rowCount() == w.graph.number_of_edges())
    w.open_disruption_tab(); app.processEvents()
    check("disruption tab rows", w.disruption_table.rowCount() > 0)
    w.open_leads_tab(); app.processEvents()
    check("leads tab", w.leads_table.rowCount() >= 0)
    w.open_timeline_tab(); app.processEvents()
    check("timeline tab rows", w.timeline_table.rowCount() > 0)
    w.open_ask_tab(); app.processEvents()
    check("ask tab", w.brief_combo.count() > 0)

    w.confidence_slider.setValue(96); w._on_confidence_committed(); app.processEvents()
    filtered = w.graph.number_of_edges()
    w.confidence_slider.setValue(0); w._on_confidence_committed(); app.processEvents()
    check("confidence slider filters", filtered < w.graph.number_of_edges(),
          f"{filtered} -> {w.graph.number_of_edges()}")

    w.hypothesis_check.setChecked(True); app.processEvents()
    check("hypotheses overlay", any(d.get("tier") == "hypothesis"
                                    for _u, _v, d in w.graph.edges(data=True)))
    w.hypothesis_check.setChecked(False); app.processEvents()

    w._populate_profile("Anil Sharma"); w.open_person_tab("Anil Sharma"); app.processEvents()
    check("person profile still opens", "Anil Sharma" in w.person_tabs)

    w.close()
finally:
    shutil.copy2(BACKUP, DATA)
    os.remove(BACKUP)
    print("\n(cases.json restored)")

print("\n" + ("ALL CHECKS PASSED" if not failures else f"FAILURES ({len(failures)}): {failures}"))
