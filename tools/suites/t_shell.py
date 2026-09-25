"""Boot the rebuilt shell on the real platform plugin and screenshot it.

Real plugin, WA_DontShowOnScreen: offscreen renders no text at all on this
machine and its font metrics are far wider than Windows', so any layout or
"does it fit" assertion taken offscreen is meaningless here.
"""
import os, sys, shutil, traceback

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ.pop("QT_QPA_PLATFORM", None)
from _bootstrap import DEMO, OUT  # noqa: F401
DATA = os.path.join(DEMO, "data", "cases.json")
BACKUP = DATA + ".shellbak"
shutil.copy2(DATA, BACKUP)

failures = []


def check(label, cond, extra=""):
    print(("  OK   " if cond else "  FAIL ") + label + (f"  {extra}" if extra else ""))
    if not cond:
        failures.append(label)


try:
    from PyQt5.QtWidgets import QApplication, QToolButton
    from PyQt5.QtCore import Qt
    import fir_network_gui_modern as m
    import graph_layouts
    from style import P

    app = QApplication([])
    w = m.MainWindow()
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.resize(1480, 920)
    w.show()
    for _ in range(10):
        app.processEvents()

    print("== shell ==")
    check("frameless", bool(w.windowFlags() & Qt.FramelessWindowHint))
    check("title bar installed", hasattr(w, "title_bar"))
    check("menu bar lives on the caption row",
          w._menu_bar.parent() is w.title_bar or w._menu_bar.parentWidget() is w.title_bar,
          str(w._menu_bar.parentWidget()))
    check("title text is the plain descriptive name",
          w.title_bar._title.text() == "Criminal Network Analysis",
          w.title_bar._title.text())

    print("\n== ribbon ==")
    check("ribbon built", hasattr(w, "ribbon"))
    pages = [w.ribbon.tab_bar.tabText(i) for i in range(w.ribbon.tab_bar.count())]
    check("four pages", pages == ["Home", "Analyse", "Forensics", "View"], str(pages))
    total = 0
    for i in range(w.ribbon.pages.count()):
        page = w.ribbon.pages.widget(i)
        buttons = [b for b in page.findChildren(QToolButton)
                   if b.objectName() in ("RibbonLarge", "RibbonSmall")]
        total += len(buttons)
        print(f"     {pages[i]}: {len(buttons)} commands")
    check("far more commands than the old 13-button toolbar", total >= 30, str(total))

    print("\n== command palette ==")
    check("commands registered", len(w._commands) >= 35, str(len(w._commands)))
    from chrome import fuzzy_score
    check("fuzzy finds by initials", fuzzy_score("kps", "Key player set") is not None)
    check("fuzzy rejects a non-subsequence", fuzzy_score("zzz", "Key player set") is None)
    labels = [c[0] for c in w._commands]
    for expected in ("Disruption analysis", "Trace path to selection", "Hierarchy (by brokerage)"):
        check(f"palette carries {expected!r}", expected in labels)

    print("\n== panels ==")
    # Every panel toggle must reach a real dock. The inspector's never did:
    # its attribute was unset, so the toggle was a no-op and Reset panel
    # layout raised inside a slot, which PyQt turns into an abort. This
    # suite then reports CRASH rather than FAIL.
    for attr, action in w.panel_actions.items():
        dock = getattr(w, attr, None)
        check(f"{action.text()} toggle has a dock", dock is not None, attr)
        if dock is None:
            continue
        action.setChecked(False)
        app.processEvents()
        check(f"  -> hiding it hides the dock", not dock.isVisible())
        action.setChecked(True)
        app.processEvents()
        check(f"  -> showing it shows the dock", dock.isVisible())
    reset = next(a for label, _g, a in w._commands if label == "Reset panel layout")
    w.panel_actions["_entity_list_dock"].setChecked(False)
    reset.trigger()
    for _ in range(4):
        app.processEvents()
    check("reset panel layout brings every panel back",
          all(getattr(w, attr).isVisible() for attr in w.panel_actions))

    print("\n== canvas furniture ==")
    check("tool rail built", w.graph_view.parent().findChild(m.QFrame, "ToolRail") is not None)
    check("minimap built", hasattr(w, "minimap"))
    check("zoom badge built", hasattr(w, "zoom_badge"))
    check("minimap shares the real scene", w.minimap.scene() is w.graph_scene)

    print("\n== layouts ==")
    for kind in ("organic", "hierarchy", "circular", "grid", "radial"):
        pos = graph_layouts.compute(kind, w.graph, network_analysis=w._network_analysis)
        check(f"{kind}: every node placed",
              set(pos) == set(w.graph.nodes()), f"{len(pos)}/{w.graph.number_of_nodes()}")
        # Normalised, unless leaving the box is what stops cards overlapping:
        # graph_layouts spreads a layout only when its cards would collide, so
        # anything outside [-1, 1] must have overlapped before the spread and
        # must not after it. (At the demo's size that is radial, whose seven
        # first-ring cards overlapped.)
        inside = all(-1.01 <= x <= 1.01 and -1.01 <= y <= 1.01 for x, y in pos.values())
        if inside:
            check(f"{kind}: inside the normalised box", True)
        else:
            unspread = {"radial": lambda: graph_layouts.radial(w.graph),
                        "circular": lambda: graph_layouts.circular(w.graph)}.get(kind)
            raw = unspread() if unspread else None
            # `_spread` hands back the very same dict when nothing overlaps.
            needed = raw is not None and graph_layouts._spread(raw) is not raw
            enough = graph_layouts._spread(pos) is pos
            check(f"{kind}: outside the box only to clear overlapping cards",
                  needed and enough,
                  f"spread needed: {needed}, overlaps left: {not enough}")

    # y == +1 is the TOP row: the canvas negates y when mapping layout space to
    # scene space, so a layout that means "top" has to emit +1. Asserting
    # against -1 here is what let the hierarchy ship upside down, with the
    # gatekeepers along the bottom edge.
    hier = graph_layouts.compute("hierarchy", w.graph, network_analysis=w._network_analysis)
    tops = [n for n, (x, y) in hier.items() if y >= 0.99]
    roles = {w._network_analysis.get(n, {}).get("role") for n in tops}
    check("hierarchy puts brokers/gatekeepers on the top row",
          roles and roles <= {"Gatekeeper", "Broker"}, str(sorted(roles)))
    bottoms = [n for n, (x, y) in hier.items() if y <= -0.99]
    bottom_roles = {w._network_analysis.get(n, {}).get("role") for n in bottoms}
    check("and the peripheral entities at the bottom",
          bottom_roles <= {"Peripheral", None}, str(sorted(bottom_roles)))
    # The scene itself, not just the layout: this is the assertion that would
    # have caught the inversion.
    w.apply_layout("hierarchy")
    for _ in range(4):
        app.processEvents()
    gate_y = min(w._node_items[n].pos().y() for n in tops)
    other_y = max(w._node_items[n].pos().y() for n in bottoms)
    check("on the canvas, the top tier really is above the rest",
          gate_y < other_y, f"gatekeepers at y={gate_y:.0f}, periphery at y={other_y:.0f}")
    w.apply_layout("organic")
    for _ in range(4):
        app.processEvents()

    w.apply_layout("hierarchy")
    for _ in range(4):
        app.processEvents()
    check("switching layout keeps every card", len(w._node_items) == w.graph.number_of_nodes())
    w.apply_layout("organic")
    for _ in range(4):
        app.processEvents()

    print("\n== selection algebra ==")
    target = "Rakesh Adhikary"
    w._set_selection({target})
    w.select_neighbours()
    grown = w._selected_names()
    check("neighbours grows the selection",
          grown == set(w.graph.neighbors(target)) | {target}, str(sorted(grown)))
    w.select_all_nodes()
    check("select all", len(w._selected_names()) == w.graph.number_of_nodes())
    w.invert_selection()
    check("invert of all is none", w._selected_names() == set())
    w.select_no_nodes()

    print("\n== progressive disclosure ==")
    # The banner is a child of the graph tab, so it only reports visible when
    # that tab is on screen. Focus the tab rather than asserting against a
    # hidden parent.
    w.focus_graph_tab()
    for _ in range(4):
        app.processEvents()
    w.explore_from(target)
    for _ in range(4):
        app.processEvents()
    expected = set(w.graph.neighbors(target)) | {target}
    check("explore shows one hop", set(w._node_items) == expected,
          f"{len(w._node_items)} of {w.graph.number_of_nodes()}")
    check("explore banner visible", w._explore_bar.isVisible())
    w.set_explore_depth(2)
    for _ in range(4):
        app.processEvents()
    check("two hops shows more", len(w._node_items) >= len(expected), str(len(w._node_items)))
    w.clear_explore()
    for _ in range(4):
        app.processEvents()
    check("clearing restores the whole network",
          len(w._node_items) == w.graph.number_of_nodes())
    check("banner hidden again", not w._explore_bar.isVisible())

    print("\n== path tracing ==")
    names = sorted(w.graph.nodes())
    w.set_path_source(names[0])
    w.trace_path_to(names[-1])
    for _ in range(3):
        app.processEvents()
    check("a path was found and highlighted", bool(w._path_nodes), str(w._path_nodes))
    if w._path_nodes:
        focused = [n for n, it in w._node_items.items() if it._emphasis == "focus"]
        check("only the path is emphasised", set(focused) == set(w._path_nodes))
    w.clear_path()

    print("\n== density, without smallness ==")
    # A band, not a target. Pinning 20px/8.5pt shipped type too small to read
    # comfortably; pinning the old 22px/9pt would equally stop it getting
    # dense. Bounds keep it inside the range that is both scannable and
    # readable, and nowhere else.
    from style import ROW_HEIGHT, FONT_PT
    check("rows are dense but not cramped", 22 <= ROW_HEIGHT <= 26, str(ROW_HEIGHT))
    check("body face is readable but not roomy", 9.0 <= FONT_PT <= 10.0, str(FONT_PT))
    check("result rows actually render at ROW_HEIGHT",
          w.results_table.rowHeight(0) == ROW_HEIGHT, str(w.results_table.rowHeight(0)))

    print("\n== theme switch still safe ==")
    w.theme_action.setChecked(True)
    for _ in range(8):
        app.processEvents()
    check("light palette live", P.NAME == "light", P.NAME)
    check("graph survived", w.graph.number_of_nodes() == 10)
    w.theme_action.setChecked(False)
    for _ in range(8):
        app.processEvents()
    check("back to dark", P.NAME == "dark", P.NAME)
    check("graph still intact", len(w._node_items) == w.graph.number_of_nodes())

    w.grab().save(os.path.join(OUT, "shell.png"))
    w.focus_graph_tab()
    for _ in range(6):
        app.processEvents()
    w.grab().save(os.path.join(OUT, "shell_canvas.png"))
    print("\n     screenshots written")
    w.close()
except Exception:
    traceback.print_exc()
    failures.append("EXCEPTION")
finally:
    shutil.copy2(BACKUP, DATA)
    os.remove(BACKUP)

print("\n" + ("ALL CHECKS PASSED" if not failures else f"FAILURES ({len(failures)}): {failures}"))
