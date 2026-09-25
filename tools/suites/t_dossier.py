"""The subject dossier: the data it gathers, the sections it prints, and the
promise that building it changes nothing on disk."""
import hashlib
import os
import shutil
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ.pop("QT_QPA_PLATFORM", None)

from _bootstrap import DEMO, OUT  # noqa: F401
DATA = os.path.join(DEMO, "data", "cases.json")
BACKUP = DATA + ".dossbak"
shutil.copy2(DATA, BACKUP)

failures = []


def check(label, condition, detail=""):
    print(("  ok   " if condition else "  FAIL ") + label + (f"  {detail}" if detail else ""))
    if not condition:
        failures.append(label)


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


try:
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QPixmap, QPainter
    from PyQt5.QtWidgets import QApplication, QLabel, QFrame
    import fir_network_gui_modern as m

    app = QApplication([])
    w = m.MainWindow()
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.resize(1480, 980)
    w.show()
    for _ in range(10):
        app.processEvents()

    before = digest(DATA)

    print("\n== the dossier finds every record for its subject ==")
    d = w._person_dossier("Manoj Dutta")
    check("call detail records", len(d["calls"]) == 20, str(len(d["calls"])))
    check("distinct call contacts", len(d["contacts"]) == 2, str(len(d["contacts"])))
    check("transactions", len(d["transactions"]) == 7, str(len(d["transactions"])))
    check("tower co-locations", len(d["colocations"]) == 3, str(len(d["colocations"])))
    check("ledger assertions", len(d["assertions"]) == 34, str(len(d["assertions"])))
    check("call-frequency spike found", len(d["spikes"]) == 1)
    check("transaction outlier found", len(d["outliers"]) == 1)
    check("role classified", d["role"].get("role") == "Gatekeeper", str(d["role"].get("role")))

    print("\n== every event is attributed to the right side of the subject ==")
    check("every call involves the subject",
          all(c["other"] != "Manoj Dutta" for c in d["calls"]))
    check("direction recorded on every call",
          all(isinstance(c["outgoing"], bool) for c in d["calls"]))
    outgoing = sum(1 for t in d["transactions"] if t["outgoing"])
    check("all seven transactions are outgoing payments", outgoing == 7, str(outgoing))
    check("the outlier is the ₹450,000 payment",
          float(d["outliers"][0]["amount"]) == 450000.0, str(d["outliers"][0]["amount"]))

    print("\n== the ledger is grouped, not restated row by row ==")
    evidence = w._dossier_evidence_rows(d)
    check("34 assertions collapse to a readable set",
          1 < len(evidence) < len(d["assertions"]), str(len(evidence)))
    check("every group names a source",
          all(row["source_ref"] for row in evidence))
    check("every group names a method",
          all(row["method"] for row in evidence))
    check("item counts add back up to the assertion total",
          sum(row["count"] for row in evidence) == len(d["assertions"]),
          str(sum(row["count"] for row in evidence)))
    check("strongest evidence is listed first",
          evidence[0]["confidence"] >= evidence[-1]["confidence"])
    check("confidence colour bands by its own value, not the pair",
          w._confidence_colour(0.95) != w._confidence_colour(0.55))

    print("\n== associates carry their evidence, not just a name ==")
    associates = w._associate_rows("Manoj Dutta")
    check("seven direct links", len(associates) == 7, str(len(associates)))
    check("sorted strongest first",
          associates[0]["confidence"] >= associates[-1]["confidence"])
    check("each carries a tier", all(a["tier"] for a in associates))
    check("each carries a source count", all(a["sources"] >= 1 for a in associates))

    print("\n== the page prints every section ==")
    w.open_person_tab("Manoj Dutta")
    for _ in range(12):
        app.processEvents()
    page = w.tabs.currentWidget().findChild(QFrame, "ProfilePage")
    check("the printable page exists", page is not None)
    page.adjustSize()
    texts = " | ".join(lab.text() for lab in page.findChildren(QLabel))
    for heading in ("IDENTITY", "CASE INVOLVEMENT", "FLAGS AND ANOMALIES",
                    "NETWORK POSITION", "KNOWN ASSOCIATES", "COMMUNICATIONS",
                    "CALL LOG", "FINANCIAL ACTIVITY", "MOVEMENT AND CO-LOCATION",
                    "EVIDENCE LEDGER"):
        check(f"section {heading.title()}", heading in texts)

    print("\n== the evidence actually reaches the page ==")
    check("the outlier amount is printed", "450,000" in texts)
    check("the Tukey fence is stated", "1,575" in texts)
    check("the call-spike baseline is stated", "1.89" in texts)
    check("the phone number is printed", "9876500002" in texts)
    check("the account number is printed", "MD-ACC-2201" in texts)
    check("a source file is cited", "cdr_sample.csv" in texts)
    check("a row locator is cited", "row 2" in texts)
    check("undocumented contact is flagged", "undocumented contact" in texts)

    print("\n== nothing is clipped ==")
    clipped = [lab.text()[:40] for lab in page.findChildren(QLabel)
               if lab.wordWrap() and lab.width() > 0
               and lab.height() < lab.heightForWidth(lab.width())]
    check("every wrapping label is tall enough for its content",
          not clipped, "; ".join(clipped[:2]))

    print("\n== a subject with no ingested records says so ==")
    w.open_person_tab("Provash Halder")
    for _ in range(10):
        app.processEvents()
    sparse = w.tabs.currentWidget().findChild(QFrame, "ProfilePage")
    sparse_texts = " | ".join(lab.text() for lab in sparse.findChildren(QLabel))
    check("absence of call records is stated",
          "No call detail records on file" in sparse_texts)
    check("absence of financial records is stated",
          "No financial records on file" in sparse_texts)
    check("absence of co-locations is stated",
          "No tower co-locations on file" in sparse_texts)
    check("the section headings are still printed",
          "COMMUNICATIONS" in sparse_texts and "FINANCIAL ACTIVITY" in sparse_texts)

    print("\n== it renders to a printer surface ==")
    sparse.adjustSize()
    pixmap = QPixmap(sparse.size())
    painter = QPainter(pixmap)
    sparse.render(painter)
    painter.end()
    check("renders at full content height without error",
          pixmap.height() == sparse.height() and pixmap.height() > 800,
          f"{pixmap.width()}x{pixmap.height()}")

    print("\n== building a dossier is read-only ==")
    check("cases.json is byte-identical", digest(DATA) == before)

    w.close()
finally:
    shutil.copy2(BACKUP, DATA)
    os.remove(BACKUP)
    print("\n(cases.json restored)")

print()
if failures:
    print(f"FAILURES ({len(failures)}): " + "; ".join(failures))
    sys.exit(1)
print("ALL CHECKS PASSED")
