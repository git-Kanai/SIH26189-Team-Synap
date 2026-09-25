"""Render the data-heavy tabs.

The Case Detail / Graph screen is the one that keeps getting screenshotted, but
it is also the least colourful by construction, since the demo data is nine
people and one company. The evidence tiers, the priority ramp and the confidence
columns live on the analysis tabs, so those are what exercise the semantic
palette.
"""
import os, sys, shutil, traceback

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ.pop("QT_QPA_PLATFORM", None)
from _bootstrap import DEMO, OUT  # noqa: F401
DATA = os.path.join(DEMO, "data", "cases.json")
BACKUP = DATA + ".tabsbak"
shutil.copy2(DATA, BACKUP)

try:
    from PyQt5.QtWidgets import QApplication
    from PyQt5.QtCore import Qt
    import fir_network_gui_modern as m

    app = QApplication([])
    w = m.MainWindow()
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.resize(1480, 920)
    w.show()
    for _ in range(10):
        app.processEvents()

    for name, opener in (("evidence", w.open_evidence_tab),
                         ("overview", w.open_overview_tab),
                         ("patterns", w.open_anomalies_tab),
                         ("disruption", w.open_disruption_tab)):
        opener()
        for _ in range(8):
            app.processEvents()
        w.grab().save(os.path.join(OUT, f"tab_{name}.png"))
        print(f"  wrote tab_{name}.png")

    # Sidebar and search box were clipping at the larger face; confirm the
    # widened versions actually hold their longest real label.
    tree = w.sidebar_tree
    longest = max((tree.topLevelItem(0).child(i).child(j).child(k).text(0)
                   for i in range(tree.topLevelItem(0).childCount())
                   for j in range(tree.topLevelItem(0).child(i).childCount())
                   for k in range(tree.topLevelItem(0).child(i).child(j).childCount())),
                  key=len, default="")
    need = tree.fontMetrics().horizontalAdvance(longest) + 80   # indent + padding
    print(f"\n  sidebar {tree.width()}px, longest row {longest!r} needs ~{need}px "
          f"-> {'fits' if tree.width() >= need else 'CLIPS'}")
    box = w.ribbon_search
    need = box.fontMetrics().horizontalAdvance(box.placeholderText()) + 24
    print(f"  search box {box.width()}px, placeholder needs {need}px "
          f"-> {'fits' if box.width() >= need else 'CLIPS'}")
    w.close()
except Exception:
    traceback.print_exc()
finally:
    shutil.copy2(BACKUP, DATA)
    os.remove(BACKUP)
