"""Layouts spread only as far as their cards need.

`graph_layouts.compute()` scales a layout beyond [-1, 1] when cards would
otherwise overlap on the canvas. Two things have to stay true: a network that
already fits is returned exactly as it was (the demo case file's layouts are
what the demo is shown with), and a large one no longer piles its cards up.

The card size and spread it reasons with are copies of graph_view's, because
graph_view imports Qt. This suite stops those copies drifting; that coupling
broke the canvas twice before.
"""
import copy
import itertools
import math
import os
import sys

from _bootstrap import DEMO, OUT  # noqa: F401

sys.path.insert(0, os.path.join(DEMO, "tools"))

import graph_layouts as gl
import persistence
from core.engine import IntelligenceEngine
from engine_snapshot import scaled_inputs

failures = []


def check(label, condition, extra=""):
    print(("  ok   " if condition else "  FAIL ") + label + (f"  {extra}" if extra else ""))
    if not condition:
        failures.append(label)


def engine_for(factor):
    base = persistence.load_data()
    cases, records = scaled_inputs(base, factor)
    e = IntelligenceEngine()
    e.rebuild(cases=cases, unlinked_people=base["unlinked_people"],
              manual_links=base["manual_links"], ingested_records=records,
              person_details_extra=base["person_details_extra"],
              decisions=copy.deepcopy(base["decisions"]))
    return e


def plain(positions):
    """Positions as float tuples: spring_layout returns numpy arrays, which do
    not compare with ==."""
    return {n: (float(x), float(y)) for n, (x, y) in positions.items()}


def overlapping(positions):
    pts = [(x * gl.SPREAD_X, y * gl.SPREAD_Y) for x, y in positions.values()]
    return sum(1 for a, b in itertools.combinations(pts, 2)
               if abs(a[0] - b[0]) < gl.CARD_W and abs(a[1] - b[1]) < gl.CARD_H)


print("== the copies of graph_view's geometry agree with it ==")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import graph_view as gv  # noqa: E402

for mine, theirs, value in (("CARD_W", "NODE_MAX_W", gv.NODE_MAX_W),
                            ("CARD_H", "NODE_H", gv.NODE_H),
                            ("SPREAD_X", "LAYOUT_SPREAD_X", gv.LAYOUT_SPREAD_X),
                            ("SPREAD_Y", "LAYOUT_SPREAD_Y", gv.LAYOUT_SPREAD_Y)):
    check(f"graph_layouts.{mine} == graph_view.{theirs}", getattr(gl, mine) == value,
          f"{getattr(gl, mine)} vs {value}")

print("\n== a network that fits is left exactly as it was ==")
demo = engine_for(1)
g, na = demo.graph, demo.network_analysis
import networkx as nx  # noqa: E402

check("organic at the demo's size is plain spring_layout",
      plain(gl.compute("organic", g, na)) == plain(nx.spring_layout(g, seed=42, k=0.9)))
check("grid is unspread", plain(gl.compute("grid", g, na)) == plain(gl.grid(g)))
check("circular is unspread", plain(gl.compute("circular", g, na)) == plain(gl.circular(g)))
check("hierarchy is unspread",
      plain(gl.compute("hierarchy", g, na)) == plain(gl._normalise(gl.hierarchy(g, na))))
for kind in ("hierarchy", "circular", "grid", "radial"):
    check(f"{kind}: no overlapping cards at the demo's size",
          overlapping(gl.compute(kind, g, na)) == 0)
check("the one organic overlap the desktop leaves for dragging is still there",
      overlapping(gl.compute("organic", g, na)) == 1)

print("\n== a large network no longer piles up ==")
big = engine_for(25)
G, NA = big.graph, big.network_analysis
pairs = G.number_of_nodes() * (G.number_of_nodes() - 1) // 2
for kind in ("hierarchy", "circular", "grid", "radial"):
    check(f"{kind} at 25x: no overlapping cards",
          overlapping(gl.compute(kind, G, NA)) == 0, f"{G.number_of_nodes()} entities")
organic_bad = overlapping(gl.compute("organic", G, NA))
check("organic at 25x overlaps under 5% of pairs",
      organic_bad < 0.05 * pairs, f"{organic_bad} of {pairs} ({organic_bad / pairs:.1%})")

print("\n== the hierarchy's argument survives wrapping ==")
laid = gl.compute("hierarchy", G, NA)
top = {n: y for n, (x, y) in laid.items()}
brokers = [n for n in G if (NA.get(n) or {}).get("role") in ("Gatekeeper", "Broker")]
hubs = [n for n in G if (NA.get(n) or {}).get("role") == "Hub"]
check("every broker sits above every hub (layout y is maths-up)",
      bool(brokers and hubs) and min(top[b] for b in brokers) > max(top[h] for h in hubs),
      f"{len(brokers)} brokers, {len(hubs)} hubs")
widest = max(sum(1 for y in top.values() if abs(y - row) < 1e-9) for row in set(top.values()))
cap = max(gl.MIN_ROW_CAP, math.ceil(2 * math.sqrt(G.number_of_nodes())))
check("long tiers wrap instead of becoming one strip", widest <= cap,
      f"widest line {widest}, cap {cap}")

print("\n== pinned positions stay pinned at scale ==")
first = gl.compute("organic", G, NA)
names = sorted(first)
pinned = {n: first[n] for n in names[: len(names) // 2]}
again = gl.compute("organic", G, NA, known=pinned)
check("every pinned entity is exactly where it was",
      all(plain({n: again[n]})[n] == plain({n: pinned[n]})[n] for n in pinned), f"{len(pinned)} pinned")
free = [n for n in names if n not in pinned]


def median_nearest(positions):
    pts = list(plain(positions).values())
    nearest = [min(math.hypot(a[0] - b[0], a[1] - b[1]) for j, b in enumerate(pts) if j != i)
               for i, a in enumerate(pts)]
    return sorted(nearest)[len(nearest) // 2]


fresh, refilled = median_nearest(first), median_nearest(again)
check("the rest are laid out at the network's own density",
      abs(refilled - fresh) / fresh < 0.3, f"median spacing {refilled:.3f} vs {fresh:.3f} fresh")
reach = max(abs(v) for n in free for v in plain(again)[n])
extent = max(abs(v) for v in (c for p in plain(first).values() for c in p))
check("  -> and within reach of it, not flung to the edges",
      extent * 0.5 < reach < extent * 2.5, f"new cards reach {reach:.2f}, network spans {extent:.2f}")

print()
if failures:
    print(f"{len(failures)} FAILED: " + "; ".join(failures))
    sys.exit(1)
print("ALL CHECKS PASSED")
