"""How much of the app is pure logic, measured by whether it imports PyQt5.

The plan quotes this split, so it has to be recomputed whenever code moves
between the two halves rather than left as a number someone once wrote down.
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(HERE)
SKIP = {"__pycache__", ".git", "data", "information", "backups", "tools"}

pure_lines = qt_lines = 0
pure_files = qt_files = 0
rows = []
for root, dirs, files in os.walk(REPO):
    dirs[:] = [d for d in dirs if d not in SKIP]
    for name in sorted(files):
        if not name.endswith(".py"):
            continue
        path = os.path.join(root, name)
        text = io.open(path, encoding="utf-8", errors="replace").read()
        count = text.count("\n")
        rel = os.path.relpath(path, REPO).replace(os.sep, "/")
        if "PyQt5" in text:
            qt_lines += count
            qt_files += 1
            rows.append(("qt", rel, count))
        else:
            pure_lines += count
            pure_files += 1
            rows.append(("pure", rel, count))

total = pure_lines + qt_lines
print(f"pure logic : {pure_files:3} files {pure_lines:6} lines  {pure_lines / total * 100:4.1f}%")
print(f"Qt-bound   : {qt_files:3} files {qt_lines:6} lines  {qt_lines / total * 100:4.1f}%")
print("\nQt-bound, largest first:")
for kind, rel, count in sorted(rows, key=lambda r: -r[2]):
    if kind == "qt":
        print(f"  {rel:32} {count:5}")
print("\npure, largest first:")
for kind, rel, count in sorted(rows, key=lambda r: -r[2]):
    if kind == "pure":
        print(f"  {rel:32} {count:5}")
