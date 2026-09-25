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
    w.resize(1400, 900)
    w.show()
    app.processEvents()
    w.tabs.setCurrentIndex(1)
    app.processEvents()

    print("== UI construction ==")
    check("case filter button exists", hasattr(w, "case_filter_button"))
    check("button starts as All Cases", w.case_filter_button.text() == "All Cases")
    check("checkbox per FIR", set(w._case_checkboxes.keys()) == {"05/17", "12/18", "21/19", "08/20"},
          str(set(w._case_checkboxes.keys())))
    check("all checkboxes start checked", all(b.isChecked() for b in w._case_checkboxes.values()))
    check("All Cases checkbox starts checked", w._all_cases_checkbox.isChecked())

    print("\n== single FIR selection (via unchecking others) ==")
    for fir, box in w._case_checkboxes.items():
        if fir != "05/17":
            box.setChecked(False)
    app.processEvents()
    check("engine.case_filter narrowed", w.engine.case_filter == {"05/17"}, str(w.engine.case_filter))
    check("All Cases auto-unchecked", not w._all_cases_checkbox.isChecked())
    check("button label shows the FIR", w.case_filter_button.text() == "FIR 05/17",
          w.case_filter_button.text())
    check("graph shows only case members",
          set(w.graph.nodes()) == {"Anil Sharma", "Rakesh Adhikary", "Ramesh Kumar"},
          str(set(w.graph.nodes())))
    check("CDR-only partner excluded", "Manoj Dutta" not in w.graph.nodes())
    check("canvas redrawn to match", set(w._node_items.keys()) == set(w.graph.nodes()),
          str(set(w._node_items.keys())))

    print("\n== multi-FIR selection ==")
    w._case_checkboxes["12/18"].setChecked(True)
    app.processEvents()
    check("filter is the union", w.engine.case_filter == {"05/17", "12/18"}, str(w.engine.case_filter))
    check("button shows count", w.case_filter_button.text() == "2 of 4 cases",
          w.case_filter_button.text())
    check("Manoj Dutta now included", "Manoj Dutta" in w.graph.nodes())
    check("CDR evidence between two case members shown",
          w.graph.has_edge("Anil Sharma", "Manoj Dutta"))

    print("\n== re-checking every box collapses back to All ==")
    w._case_checkboxes["21/19"].setChecked(True)
    w._case_checkboxes["08/20"].setChecked(True)
    app.processEvents()
    check("case_filter becomes None", w.engine.case_filter is None)
    check("All Cases re-checked", w._all_cases_checkbox.isChecked())
    check("button shows All Cases", w.case_filter_button.text() == "All Cases")
    check("full graph restored", w.graph.number_of_nodes() == 10, str(w.graph.number_of_nodes()))

    print("\n== All Cases checkbox toggled off directly ==")
    w._all_cases_checkbox.setChecked(False)
    app.processEvents()
    check("case_filter becomes empty set", w.engine.case_filter == set())
    check("every FIR checkbox unchecked", not any(b.isChecked() for b in w._case_checkboxes.values()))
    check("graph is empty", w.graph.number_of_nodes() == 0)
    check("node items cleared from canvas", len(w._node_items) == 0)

    w._all_cases_checkbox.setChecked(True)
    app.processEvents()
    check("restored via All Cases", w.engine.case_filter is None and w.graph.number_of_nodes() == 10)

    print("\n== isolated/standalone people hidden while filtering ==")
    w.unlinked_people.append(("Standalone Guy", "Witness"))
    w._sync_after_mutation(); app.processEvents()
    check("standalone person visible when unfiltered", "Standalone Guy" in w.graph.nodes())
    w._case_checkboxes["05/17"].setChecked(False)
    for fir, box in list(w._case_checkboxes.items()):
        if fir != "05/17":
            box.setChecked(False)
    w._case_checkboxes["05/17"].setChecked(True)
    app.processEvents()
    check("standalone person hidden while filtered",
          "Standalone Guy" not in w.graph.nodes(), str(sorted(w.graph.nodes())))
    w._all_cases_checkbox.setChecked(True)
    app.processEvents()

    print("\n== survives a new case being added (menu rebuild) ==")
    before_firs = set(w._case_checkboxes.keys())
    new_case = {
        "fir_number": "99/21", "district": "Test", "police_station": "Test PS", "year": "2021",
        "sections_of_law": ["1 IPC"],
        "complainant": {"name": "New Complainant", "address": "Nowhere"},
        "accused": [{"name": "New Accused", "relation": "Unknown"}],
        "victims": [{"name": "New Complainant", "relation": "Complainant / Victim"}],
    }
    w.cases.append(new_case)
    w._sync_after_mutation(); app.processEvents()
    check("new FIR appears in menu", "99/21" in w._case_checkboxes)
    check("new FIR checked by default (All still active)", w._case_checkboxes["99/21"].isChecked())
    check("case_filter still None", w.engine.case_filter is None)

    print("\n== filter composes with confidence slider ==")
    w._case_checkboxes["12/18"].setChecked(False)
    for fir, box in list(w._case_checkboxes.items()):
        if fir not in ("05/17", "12/18"):
            box.setChecked(False)
    w._case_checkboxes["05/17"].setChecked(True)
    w._case_checkboxes["12/18"].setChecked(True)
    app.processEvents()
    before_edges = w.graph.number_of_edges()
    w.confidence_slider.setValue(96)
    w._on_confidence_committed(); app.processEvents()
    check("confidence filter still narrows within the case filter",
          w.graph.number_of_edges() <= before_edges)
    check("case filter still active under confidence filter",
          set(w.graph.nodes()) <= {"Anil Sharma", "Rakesh Adhikary", "Ramesh Kumar", "Manoj Dutta", "Sunita Devi"})
    w.confidence_slider.setValue(0)
    w._on_confidence_committed(); app.processEvents()

    print("\n== the tri-state in words, from core.caserefs ==")
    # The web client reads these through the API rather than reimplementing
    # them, so the words are pinned here, once, for both front ends.
    from core.caserefs import case_filter_label, case_filter_status
    for selection, label, status in (
        (None, "All Cases", "all 4 cases"),
        (set(), "No cases selected", "no cases selected"),
        ({"05/17"}, "FIR 05/17", "FIR 05/17"),
        ({"05/17", "12/18"}, "2 of 4 cases", "2 of 4 cases"),
        ({"05/17", "12/18", "21/19", "08/20"}, "All Cases", "4 of 4 cases"),
    ):
        check(f"label for {selection!r}", case_filter_label(selection, 4) == label,
              case_filter_label(selection, 4))
        check(f"status for {selection!r}", case_filter_status(selection, 4) == status,
              case_filter_status(selection, 4))
    w.engine.case_filter = set()
    w._update_case_filter_label()
    w._refresh_status_bar()
    check("an empty selection is never shown as everything",
          w.case_filter_button.text() == "No cases selected"
          and w._status_segments["cases"].text() == "no cases selected",
          f"{w.case_filter_button.text()!r} / {w._status_segments['cases'].text()!r}")
    w.engine.case_filter = None
    w._update_case_filter_label()

    print("\n== regression: previously-built features still work ==")
    w._all_cases_checkbox.setChecked(True); app.processEvents()
    w.open_overview_tab(); app.processEvents()
    check("overview tab still opens", w._tab_is_open(w._overview_tab))
    w.open_evidence_tab(); app.processEvents()
    check("evidence tab rows match graph", w.evidence_table.rowCount() == w.graph.number_of_edges())
    w.open_disruption_tab(); app.processEvents()
    check("disruption tab has rows", w.disruption_table.rowCount() > 0)
    w._populate_profile("Anil Sharma")
    w.open_person_tab("Anil Sharma"); app.processEvents()
    check("profile tab still opens", "Anil Sharma" in w.person_tabs)

    w.close()
finally:
    shutil.copy2(BACKUP, DATA)
    os.remove(BACKUP)
    print("\n(cases.json restored)")

print("\n" + ("ALL CHECKS PASSED" if not failures else f"FAILURES ({len(failures)}): {failures}"))
