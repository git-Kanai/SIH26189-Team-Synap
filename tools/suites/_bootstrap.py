"""Shared setup for the suites: find the repo, and give screenshots a home.

Every suite used to open with an absolute path to one machine's checkout. That
made them unrunnable anywhere else and, worse, put the project's only
regression gate inside a temp directory that a cleanup could remove without
anybody noticing until a refactor went unverified.

Importing this module puts the repo root on `sys.path`, so a suite can
`import fir_network_gui_modern` from wherever it is launched.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
#: The repo root; tools/suites/ sits two levels under it.
DEMO = os.path.dirname(os.path.dirname(HERE))

#: Where suites write the PNGs they grab. Deliberately outside the repo: they
#: are evidence for the run that produced them, not artefacts worth versioning.
OUT = os.environ.get("SUITE_OUT") or os.path.join(
    tempfile.gettempdir(), "cna-suite-shots")
os.makedirs(OUT, exist_ok=True)

if DEMO not in sys.path:
    sys.path.insert(0, DEMO)
