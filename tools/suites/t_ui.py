import os, sys, shutil
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from _bootstrap import DEMO, OUT  # noqa: F401

DATA = os.path.join(DEMO, "data", "cases.json")
BACKUP = DATA + ".uibak"
shutil.copy2(DATA, BACKUP)

failures = []
def check(label, cond, extra=""):
    print(("  OK   " if cond else "  FAIL ") + label + (f"  {extra}" if extra else ""))
    if not cond:
        failures.append(label)

try:
    from PyQt5.QtWidgets import QApplication
    import fir_network_gui_modern as m
    import icons
    from style import mono_font, P, set_theme, PALETTES, ROW_HEIGHT

    app = QApplication([])
    w = m.MainWindow()
    w.resize(1400, 900)
    w.show()
    app.processEvents()

    print("== icons ==")
    check("QtSvg available", icons.HAS_SVG)
    for name in icons._PATHS:
        ic = icons.icon(name)
        check(f"icon {name} renders", not ic.isNull() and not ic.pixmap(16, 16).isNull())

    print("\n== ribbon toolbar ==")
    bars = w.findChildren(m.QToolBar)
    check("toolbar exists", len(bars) == 1)
    # Qt adds its own hidden overflow button to every QToolBar; it is not ours.
    buttons = [b for b in bars[0].findChildren(m.QToolButton)
               if b.objectName() != "qt_toolbar_ext_button"]
    # The single-row ribbon became a tabbed one: four pages of dense groups,
    # where a command is small (icon beside label, three to a column) unless
    # it starts a workflow. These assertions used to pin the old 13-button,
    # 5-group, all-large layout; they now pin the surviving properties, that
    # every command has a glyph and that there are far more of them.
    ribbon_buttons = [b for b in buttons
                      if b.objectName() in ("RibbonLarge", "RibbonSmall")]
    check("ribbon carries far more than the old 13 commands",
          len(ribbon_buttons) >= 30, str(len(ribbon_buttons)))
    check("every ribbon command carries an icon",
          all(not b.icon().isNull() for b in ribbon_buttons))
    check("large commands are icon-over-text",
          all(b.toolButtonStyle() == m.Qt.ToolButtonTextUnderIcon
              for b in ribbon_buttons if b.objectName() == "RibbonLarge"))
    check("small commands are icon-beside-text",
          all(b.toolButtonStyle() == m.Qt.ToolButtonTextBesideIcon
              for b in ribbon_buttons if b.objectName() == "RibbonSmall"))
    check("most commands take the small treatment",
          sum(1 for b in ribbon_buttons if b.objectName() == "RibbonSmall")
          > sum(1 for b in ribbon_buttons if b.objectName() == "RibbonLarge"))
    captions = {lab.text() for lab in bars[0].findChildren(m.QLabel)
                if lab.objectName() == "RibbonCaption"}
    for expected in ("Case file", "Network analysis", "Layout", "Selection",
                     "Path tracing", "Panels"):
        check(f"group {expected!r} present", expected in captions)
    check("no duplicate Extract button",
          sum(1 for b in buttons if b.text() == "Extract") == 0)

    # Whether the ribbon FITS is deliberately not asserted here: the offscreen
    # platform's font metrics are much wider than the real Windows ones (the
    # same five groups measure 2185px offscreen and 1188px on-screen), so a
    # width budget checked here would be meaningless. t_ribbon.py does that
    # check through the real platform plugin with WA_DontShowOnScreen.

    print("\n== dropped buttons still reachable from menus ==")
    # w._menu_bar, not w.menuBar(): the shell owns the menu bar and installs
    # it inside the title bar, so QMainWindow's slot is the title bar itself.
    # Calling menuBar() here makes Qt build a second, empty one and kills the
    # process outright rather than raising.
    menu_actions = {a.text() for menu in w._menu_bar.findChildren(m.QMenu)
                    for a in menu.actions()}
    for label in ("Open FIR Document...", "Add Person...", "Rebuild Graph"):
        check(f"menu keeps {label!r}", label in menu_actions)

    print("\n== status bar ==")
    check("segments built", set(w._status_segments.keys()) ==
          {"people", "links", "cases", "confidence", "ai", "review"})
    # The AI segment reports the provider/model in use, or states that none is
    # configured, matching how the confidence floor is surfaced.
    ai_text = w._status_segments["ai"].text()
    check("ai segment reports provider state",
          ai_text == "AI not configured" or "·" in ai_text, ai_text)
    check("entity count shown", w._status_segments["people"].text() == "10 entities",
          w._status_segments["people"].text())
    check("link count shown", w._status_segments["links"].text() == "18 links",
          w._status_segments["links"].text())
    check("all cases shown", w._status_segments["cases"].text() == "all 4 cases",
          w._status_segments["cases"].text())
    check("confidence shown", w._status_segments["confidence"].text() == "all evidence",
          w._status_segments["confidence"].text())

    print("\n== status bar tracks the case filter ==")
    w.tabs.setCurrentIndex(1); app.processEvents()
    for fir, box in w._case_checkboxes.items():
        if fir != "05/17":
            box.setChecked(False)
    app.processEvents()
    check("filter reflected", w._status_segments["cases"].text() == "FIR 05/17",
          w._status_segments["cases"].text())
    check("entity count updated", w._status_segments["people"].text() == "3 entities",
          w._status_segments["people"].text())
    w._all_cases_checkbox.setChecked(True); app.processEvents()
    check("restored", w._status_segments["people"].text() == "10 entities")

    print("\n== status bar tracks the confidence slider ==")
    w.confidence_slider.setValue(80)
    w._on_confidence_committed(); app.processEvents()
    check("confidence floor shown", w._status_segments["confidence"].text() == "conf \u2265 0.80",
          w._status_segments["confidence"].text())
    w.confidence_slider.setValue(0)
    w._on_confidence_committed(); app.processEvents()

    print("\n== table density ==")
    for label, table in (("results", w.results_table), ("case detail", w.case_detail_table)):
        check(f"{label}: alternating rows", table.alternatingRowColors())
        # Against ROW_HEIGHT rather than a literal, and the real height too:
        # Qt clamps defaultSectionSize up to minimumSectionSize, which is
        # style- and font-derived (31px at 144 DPI), so asserting only the
        # default would have passed while every row was still 31px tall.
        check(f"{label}: row height is ROW_HEIGHT",
              table.verticalHeader().defaultSectionSize() == ROW_HEIGHT,
              str(table.verticalHeader().defaultSectionSize()))
        if table.rowCount():
            check(f"{label}: rows actually render at ROW_HEIGHT",
                  table.rowHeight(0) == ROW_HEIGHT, str(table.rowHeight(0)))
        check(f"{label}: row numbers hidden", not table.verticalHeader().isVisible())

    print("\n== mono font ==")
    f = mono_font()
    check("mono family resolved", f.family() != "", f.family())
    check("mono is fixed pitch or hinted",
          f.styleHint() == m.QFont.Monospace or f.fixedPitch())

    print("\n== every intelligence tab still opens ==")
    for name, opener in (
        ("Overview", w.open_overview_tab), ("Resolution", w.open_resolution_tab),
        ("Evidence", w.open_evidence_tab), ("Disruption", w.open_disruption_tab),
        ("Leads", w.open_leads_tab), ("Timeline", w.open_timeline_tab),
        ("Movement", w.open_movement_tab), ("Ask", w.open_ask_tab),
        ("Patterns", w.open_anomalies_tab), ("Find Entity", w.open_find_entity_tab),
    ):
        try:
            opener(); app.processEvents()
            check(f"{name} tab opens", True)
        except Exception as exc:
            check(f"{name} tab opens", False, repr(exc))

    print("\n== tables in those tabs got the treatment ==")
    check("evidence rows match graph", w.evidence_table.rowCount() == w.graph.number_of_edges())
    check("evidence alternating", w.evidence_table.alternatingRowColors())
    check("disruption alternating", w.disruption_table.alternatingRowColors())

    print("\n== profile + report paths still work ==")
    w._populate_profile("Anil Sharma")
    w.open_person_tab("Anil Sharma"); app.processEvents()
    check("profile tab opens", "Anil Sharma" in w.person_tabs)
    page = w._build_case_report_page()
    check("report page builds", page is not None)
    check("report page opts out of tool density", page.objectName() == "ReportPage")

    print("\n== buttons use named selectors, not inline styles ==")
    check("edit button is Primary", w.edit_case_btn.objectName() == "Primary")
    check("edit button has no inline style", w.edit_case_btn.styleSheet() == "",
          repr(w.edit_case_btn.styleSheet()))
    check("view source has no inline style", w.view_source_btn.styleSheet() == "",
          repr(w.view_source_btn.styleSheet()))

    w.close()
finally:
    shutil.copy2(BACKUP, DATA)
    os.remove(BACKUP)
    print("\n(cases.json restored)")

print("\n" + ("ALL CHECKS PASSED" if not failures else f"FAILURES ({len(failures)}): {failures}"))
