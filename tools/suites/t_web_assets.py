"""The web client's generated assets must match the desktop modules they come from.

`tools/export_web_assets.py` derives the palette, the 72 glyphs, the card
geometry and the layout labels from style.py, icons.py, graph_view.py and
graph_layouts.py. If someone retunes a card on the desktop and forgets to
re-export, the two front ends quietly draw different cards; this suite is what
makes that loud.
"""
import os
import subprocess
import sys

from _bootstrap import DEMO, OUT  # noqa: F401

result = subprocess.run(
    [sys.executable, os.path.join(DEMO, "tools", "export_web_assets.py"), "--check"],
    capture_output=True, text=True, cwd=DEMO)
output = (result.stdout + result.stderr).strip()
if result.returncode == 0:
    print(f"  ok   generated web assets are current  {output}")
    print("\nALL CHECKS PASSED")
else:
    print(f"  FAIL generated web assets are stale  {output}")
    sys.exit(1)
