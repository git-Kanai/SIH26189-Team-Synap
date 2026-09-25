"""Ribbon fit check. Must run on the REAL platform plugin.

The offscreen plugin's font metrics are far wider than Windows', so a width
budget measured under QT_QPA_PLATFORM=offscreen is meaningless (the same five
groups measure 2185px there and 1188px here). Leaving QT_QPA_PLATFORM unset and
setting WA_DontShowOnScreen instead gives real layout and real font metrics
without putting a window on screen.
"""
import os, sys, shutil
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ.pop("QT_QPA_PLATFORM", None)

from _bootstrap import DEMO, OUT  # noqa: F401
DATA = os.path.join(DEMO, "data", "cases.json")
BACKUP = DATA + ".ribbak"
shutil.copy2(DATA, BACKUP)

failures = []
def check(label, cond, extra=""):
    print(("  OK   " if cond else "  FAIL ") + label + (f"  {extra}" if extra else ""))
    if not cond:
        failures.append(label)

try:
    from PyQt5.QtWidgets import QApplication, QToolBar
    from PyQt5.QtCore import Qt
    import fir_network_gui_modern as m

    app = QApplication([])
    dpi = app.primaryScreen().logicalDotsPerInch()
    print(f"platform={app.platformName()}  logicalDPI={dpi}  "
          f"ratio={app.primaryScreen().devicePixelRatio()}\n")

    w = m.MainWindow()
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.show()
    for _ in range(6):
        app.processEvents()

    bar = w.findChildren(QToolBar)[0]

    def page_groups(index):
        """Groups on one ribbon page.

        Measuring every group in the toolbar at once is what the old
        single-row check did, and it is meaningless now: the pages are a
        QStackedWidget, so three of the four are legitimately hidden at any
        moment. Each page only has to fit on its own.
        """
        page = w.ribbon.pages.widget(index)
        return [g for g in page.findChildren(m.QFrame)
                if g.objectName() == "RibbonGroup"]

    names = [w.ribbon.tab_bar.tabText(i) for i in range(w.ribbon.tab_bar.count())]

    # 1380px is MainWindow's minimum width, so the widest page has to fit
    # there. That is the binding constraint now that the default is 1480.
    for width in (1380, 1440, 1600, 1920):
        w.resize(width, 860)
        widest = 0
        worst = ""
        for index, name in enumerate(names):
            w.ribbon.tab_bar.setCurrentIndex(index)
            for _ in range(3):
                app.processEvents()
            used = sum(g.width() for g in page_groups(index))
            if used > widest:
                widest, worst = used, name
        ext = bar.findChild(m.QToolButton, "qt_toolbar_ext_button")
        overflowed = bool(ext and ext.isVisible())
        check(f"{width}px: widest page fits with room to spare",
              widest <= width - 40 and not overflowed,
              f"widest={worst} at {widest}px of {width}px")

    w.resize(1380, 880)
    for index, name in enumerate(names):
        w.ribbon.tab_bar.setCurrentIndex(index)
        for _ in range(3):
            app.processEvents()
        groups = page_groups(index)
        used = sum(g.width() for g in groups)
        print(f"  {name:<10} {len(groups)} groups, {used}px of 1380px "
              f"({1380 - used}px headroom)")
    w.ribbon.tab_bar.setCurrentIndex(0)

    w.close()
finally:
    shutil.copy2(BACKUP, DATA)
    os.remove(BACKUP)

print("\n" + ("ALL CHECKS PASSED" if not failures else f"FAILURES ({len(failures)}): {failures}"))
