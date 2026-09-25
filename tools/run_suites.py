"""Run every suite in tools/suites and say plainly what passed.

    python tools/run_suites.py              # all of them
    python tools/run_suites.py t_ui t_theme # just these

These are scripts rather than pytest tests by design: they drive a real
QApplication, take real font metrics off the Windows platform plugin, and check
things like "is this row tall enough for the text in it". Half of them assert,
half print a report a human reads. Wrapping that in a framework would mostly
mean rewriting them.

Two conventions make them machine-readable anyway: a failing check prints a
line containing FAIL, and every suite exits non-zero if it raised. This runner
trusts both, and adds one guarantee none of them can make individually: after
the whole run, `data/cases.json` is byte-for-byte what it was. That is the
project's central invariant (derived state never goes back into the source
file), and a suite that violated it would corrupt the demo data for every later
run.
"""
import hashlib
import io
import os
import subprocess
import sys
import time

# A suite's own output is UTF-8; this console is not, and a failing suite's
# traceback would then die in the runner rather than be reported.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SUITES = os.path.join(HERE, "suites")
CASES = os.path.join(REPO, "data", "cases.json")

# Order matters only in that the cheap ones run first, so a broken engine is
# reported in seconds rather than after every window has been built.
ORDER = ["t_engine", "t_pipeline", "t_resolve", "t_geo", "t_isolated", "t_layouts",
         "t_api", "t_web_assets", "t_canvas", "t_web_shell",
         "t_all", "t_casefilter", "t_dossier", "t_gui", "t_ribbon", "t_shell",
         "t_tabs", "t_theme", "t_ui"]


def digest(path):
    with io.open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def run(name):
    started = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, os.path.join(SUITES, name + ".py")],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=REPO)
    elapsed = time.perf_counter() - started
    output = (proc.stdout or "") + (proc.stderr or "")

    lines = output.splitlines()
    checks = sum(1 for line in lines if line.strip()[:5].lower().startswith(("ok", "fail")))
    failed = [line.strip() for line in lines if "FAIL" in line]
    crashed = proc.returncode != 0

    skipped = any(line.strip().startswith("SKIPPED") for line in lines)
    if crashed or failed:
        status = "CRASH" if crashed else "FAIL "
    elif skipped:
        status = "skip "          # a missing optional tool, e.g. no browser
    elif checks:
        status = "pass "
    else:
        status = "ran  "          # a report script, nothing asserted
    detail = f"{checks} checks" if checks else ("not run" if skipped else "report only")
    print(f"  {status} {name:14} {detail:12} {elapsed:5.1f}s")
    for line in failed[:8]:
        print(f"         {line}")
    if crashed:
        for line in lines[-6:]:
            print(f"         {line}")
    return not (crashed or failed)


def main():
    wanted = sys.argv[1:] or ORDER
    unknown = [n for n in wanted if not os.path.exists(os.path.join(SUITES, n + ".py"))]
    if unknown:
        sys.exit("no such suite: " + ", ".join(unknown))

    before = digest(CASES)
    print(f"running {len(wanted)} suites\n")
    results = {name: run(name) for name in wanted}
    after = digest(CASES)

    print()
    if before != after:
        print("cases.json CHANGED during the run — a suite wrote to the source data")
        sys.exit(1)
    print("cases.json unchanged")

    bad = [name for name, ok in results.items() if not ok]
    if bad:
        print(f"\n{len(bad)} suite(s) failed: " + ", ".join(bad))
        sys.exit(1)
    print(f"\nall {len(results)} suites clean")


if __name__ == "__main__":
    main()
