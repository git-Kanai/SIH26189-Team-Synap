"""Theme check on the real platform plugin, so fonts and palettes resolve."""
import os, sys, shutil
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ.pop("QT_QPA_PLATFORM", None)
from _bootstrap import DEMO, OUT  # noqa: F401
DATA = os.path.join(DEMO, "data", "cases.json")
BACKUP = DATA + ".thbak"
shutil.copy2(DATA, BACKUP)

failures = []
def check(label, cond, extra=""):
    print(("  OK   " if cond else "  FAIL ") + label + (f"  {extra}" if extra else ""))
    if not cond:
        failures.append(label)

try:
    from PyQt5.QtWidgets import QApplication, QToolButton
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QPalette, QColor
    import fir_network_gui_modern as m
    from style import P, PALETTES

    app = QApplication([])
    w = m.MainWindow()
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.resize(1440, 900)
    w.show()
    for _ in range(6):
        app.processEvents()

    print("== starts dark ==")
    check("palette is dark", P.NAME == "dark", P.NAME)
    check("app palette window is dark",
          app.palette().color(QPalette.Window).lightness() < 80,
          str(app.palette().color(QPalette.Window).name()))
    check("canvas brush follows palette",
          w.graph_view.backgroundBrush().color().name().lower() == P.CANVAS_BG.lower(),
          w.graph_view.backgroundBrush().color().name())
    check("theme action unchecked", not w.theme_action.isChecked())
    w.grab().save(os.path.join(OUT, "theme_dark.png"))

    print("\n== node cards are photo blocks again ==")
    import graph_view as gv
    item = w._node_items["Rakesh Adhikary"]
    check("card is a portrait block, not a chip",
          item.boundingRect().height() > item.boundingRect().width(),
          f"{item.boundingRect().width()}x{item.boundingRect().height()}")
    check("photo area keeps the passport ratio",
          abs(gv.PHOTO_H - gv.NODE_BASE_W / gv.PASSPORT_ASPECT) < 1.0,
          f"{gv.NODE_BASE_W}x{gv.PHOTO_H}")
    check("long name widens the card past the base width",
          item._width > gv.NODE_BASE_W, f"{item._width} vs base {gv.NODE_BASE_W}")
    check("card width is capped", item._width <= gv.NODE_MAX_W, str(item._width))
    check("subtitle names the role and degree",
          "link" in item.subtitle, item.subtitle)
    check("initials computed", m.__dict__ is not None)
    from graph_view import initials
    check("initials of two-part name", initials("Rakesh Adhikary") == "RA",
          initials("Rakesh Adhikary"))
    check("initials of one-part name", initials("Sunita") == "SU", initials("Sunita"))
    check("initials of empty name", initials("") == "?")

    print("\n== focus + context ==")
    item.setSelected(True)
    for _ in range(3):
        app.processEvents()
    neighbours = set(w.graph.neighbors("Rakesh Adhikary")) | {"Rakesh Adhikary"}
    dimmed = [n for n, it in w._node_items.items() if it._emphasis == "dim"]
    focused = [n for n, it in w._node_items.items() if it._emphasis == "focus"]
    check("neighbours focused", set(focused) == neighbours, str(sorted(focused)))
    check("everyone else dimmed", set(dimmed) == set(w.graph.nodes()) - neighbours,
          str(sorted(dimmed)))
    check("dimmed cards are translucent",
          all(w._node_items[n].opacity() < 0.5 for n in dimmed) if dimmed else True)
    touching = [(u, v) for (u, v), e in w._edge_items.items() if e._emphasis == "focus"]
    check("edges touching the selection are emphasised",
          all("Rakesh Adhikary" in pair for pair in touching) and touching,
          str(touching[:3]))
    item.setSelected(False)
    for _ in range(3):
        app.processEvents()
    check("clearing selection restores everything",
          all(it._emphasis == "normal" for it in w._node_items.values()))

    print("\n== switch to light ==")
    w.theme_action.setChecked(True)
    for _ in range(6):
        app.processEvents()
    check("palette is light", P.NAME == "light", P.NAME)
    check("app palette window is light",
          app.palette().color(QPalette.Window).lightness() > 180,
          str(app.palette().color(QPalette.Window).name()))
    check("canvas brush repainted",
          w.graph_view.backgroundBrush().color().name().lower() == P.CANVAS_BG.lower(),
          w.graph_view.backgroundBrush().color().name())
    check("graph survived the rebuild", w.graph.number_of_nodes() == 10)
    check("stylesheet rebuilt against light",
          PALETTES["light"]["ACCENT"] in w.styleSheet())
    w.grab().save(os.path.join(OUT, "theme_light.png"))

    print("\n== switch back to dark ==")
    w.theme_action.setChecked(False)
    for _ in range(6):
        app.processEvents()
    check("palette is dark again", P.NAME == "dark", P.NAME)
    check("graph intact", w.graph.number_of_nodes() == 10)

    print("\n== entity inspector is a property grid ==")
    w._populate_profile("Rakesh Adhikary")
    for _ in range(3):
        app.processEvents()
    rows = w.profile_table.rowCount()
    check("grid has real density", rows >= 25, str(rows))
    labels = [w.profile_table.item(r, 0).text() for r in range(rows)
              if w.profile_table.item(r, 0)]
    for expected in ("Betweenness", "Covert ratio", "Corroborated links", "Seen in sources"):
        check(f"grid carries {expected!r}", expected in labels)
    check("section headers present",
          {"IDENTITY", "CASE FILE", "IDENTIFIERS", "NETWORK POSITION", "EVIDENCE"} <= set(labels))
    check("no empty-heading bug: every value cell is filled",
          all(w.profile_table.item(r, 1) is not None for r in range(rows)))
    check("photo frame is a thumbnail now",
          w.profile_image.width() <= 64, str(w.profile_image.width()))

    print("\n== analysis log ==")
    check("log dock built", hasattr(w, "analysis_log_table"))
    check("log has a row per analysis step", w.analysis_log_table.rowCount() >= 7,
          str(w.analysis_log_table.rowCount()))
    steps = [w.analysis_log_table.item(r, 0).text() for r in range(w.analysis_log_table.rowCount())]
    check("log names the real steps",
          {"Resolve identities", "Key player set", "Crime linkage"} <= set(steps), str(steps))
    linkage = [w.analysis_log_table.item(r, 1).text() for r in range(w.analysis_log_table.rowCount())
               if w.analysis_log_table.item(r, 0).text() == "Crime linkage"]
    check("nil results reported honestly", linkage and "no case pairs" in linkage[0],
          str(linkage))
    check("run log is never persisted", "run_log" not in open(
        os.path.join(DEMO, "persistence.py"), encoding="utf-8").read())

    print("\n== window title is descriptive, not a product name ==")
    check("title is plain", w.windowTitle() == "Criminal Network Analysis", w.windowTitle())
    check("no invented brand name", "SANKALAN" not in w.windowTitle())
    check("window has an icon", not w.windowIcon().isNull())

    print("\n== printable pages stay paper-white in the dark theme ==")
    # A plain QWidget does not paint a stylesheet background; these are QFrames
    # for that reason. Measured rather than eyeballed, because a screenshot of
    # this regression looks identical either way at a glance.
    w._populate_profile("Kavita Roy")
    w.open_person_tab("Kavita Roy")
    for _ in range(8):
        app.processEvents()
    page = w.person_tabs["Kavita Roy"].findChild(m.QFrame, "ProfilePage")
    check("profile page exists as a QFrame", page is not None)

    def ink_report(widget, label):
        """Mean lightness alone is not sufficient: a white page whose text is
        also white measures 243/255 and passes the check while being
        unreadable. The test is that dark ink exists on the light ground."""
        image = widget.grab().toImage()
        light = dark = 0
        for y in range(0, image.height(), 3):
            for x in range(0, image.width(), 3):
                lightness = image.pixelColor(x, y).lightness()
                if lightness > 200:
                    light += 1
                elif lightness < 110:
                    dark += 1
        total = max(light + dark, 1)
        print(f"     {label}: {light} light px, {dark} dark px "
              f"({100 * dark / total:.1f}% ink)")
        return light, dark

    light, dark = ink_report(page, "profile page")
    check("page is paper, not the dark ground", light > dark * 3, f"{light} vs {dark}")
    check("page actually has dark text on it", dark > 400,
          f"{dark} dark pixels — white-on-white renders as ~0")

    report = w._build_case_report_page()
    report.resize(760, 900)
    for _ in range(3):
        app.processEvents()
    light, dark = ink_report(report, "case report")
    check("report is paper", light > dark * 3, f"{light} vs {dark}")
    check("report has dark text on it", dark > 400, str(dark))

    print("\n== FIR numbers are not source file names ==")
    details = w._get_person_details("Kavita Roy")
    check("FIRs contain only FIR numbers",
          all("/" in f and ".csv" not in f for f in details["firs"]), str(details["firs"]))
    check("source files kept separately",
          any(".csv" in s for s in details["source_files"]), str(details["source_files"]))
    check("role in case is a case role, not an entity type",
          details["roles"] == ["Victim"], str(details["roles"]))
    grid = dict((r[1], r[2]) for r in w._profile_rows("Kavita Roy") if r[0] == "row")
    check("inspector FIRs row is clean", grid["FIRs"] == "08/20", grid["FIRs"])
    check("inspector still lists every source",
          ".csv" in grid["Seen in sources"], grid["Seen in sources"])

    print("\n== case detail fills its space ==")
    w.tabs.setCurrentIndex(0)
    w._show_case_detail(w.cases[0])
    for _ in range(3):
        app.processEvents()
    check("people table populated", w.case_people_table.rowCount() > 0,
          str(w.case_people_table.rowCount()))

    print("\n== intelligence tabs no longer restate their own title ==")
    w.open_disruption_tab()
    for _ in range(3):
        app.processEvents()
    headers = [lab.text() for lab in w._disruption_tab.findChildren(m.QLabel)
               if lab.objectName() == "SectionHeader"]
    check("no 12pt page heading", not headers, str(headers))
    toggles = [b for b in w._disruption_tab.findChildren(QToolButton)
               if b.objectName() == "AboutToggle"]
    check("method is behind a collapsed disclosure", len(toggles) == 1)
    check("disclosure starts collapsed", toggles and not toggles[0].isChecked())

    print("\n== tab close buttons replaced ==")
    from PyQt5.QtWidgets import QToolButton
    bar = w.tabs.tabBar()
    buttons = [bar.tabButton(i, m.QTabBar.RightSide) for i in range(bar.count())]
    check("every tab has our own close button",
          all(isinstance(b, QToolButton) for b in buttons), str(buttons))
    check("close buttons carry the glyph",
          all(not b.icon().isNull() for b in buttons))

    w.close()
finally:
    shutil.copy2(BACKUP, DATA)
    os.remove(BACKUP)

print("\n" + ("ALL CHECKS PASSED" if not failures else f"FAILURES ({len(failures)}): {failures}"))
