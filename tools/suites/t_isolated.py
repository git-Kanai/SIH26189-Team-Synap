"""A person a case names but nothing links must still reach the graph.

Every case-derived claim is *between* two people (co-accused, accused-victim),
so a case with one accused and no victims produces no assertion at all. That
person was created in the entity store, indexed against their FIR, and then
silently missing from the graph and from every analysis built on it: present in
the case file and invisible in the tool.

It never showed on the sample data because every case there happens to name two
or more accused, and a single-accused FIR is one of the commonest kinds there
is. This suite pins the fixed behaviour.

Runs entirely on the engine: no Qt, no window, nothing written to disk.
"""
import copy
import sys

from _bootstrap import DEMO, OUT  # noqa: F401

import persistence
from core.engine import IntelligenceEngine

failures = []


def check(label, condition, extra=""):
    print(("  ok   " if condition else "  FAIL ") + label + (f"  {extra}" if extra else ""))
    if not condition:
        failures.append(label)


def build(data, case_filter=None):
    engine = IntelligenceEngine()
    engine.rebuild(cases=data["cases"], unlinked_people=data["unlinked_people"],
                   manual_links=data["manual_links"],
                   ingested_records=data["ingested_records"],
                   person_details_extra=data["person_details_extra"],
                   decisions=data["decisions"])
    if case_filter is not None:
        engine.case_filter = case_filter
        engine.rebuild_graph()
    return engine


LONE_CASE = {
    "fir_number": "99/26", "date": "2026-01-05", "police_station": "Test PS",
    "district": "Test", "sections_of_law": ["420 IPC"],
    "complainant": {"name": "Sole Complainant", "address": "Nowhere"},
    "accused": [{"name": "Lone Accused", "relation": "Unknown"}],
    "victims": [], "summary": "One accused, no victims — generates no assertion.",
}

base = persistence.load_data()
baseline = build(copy.deepcopy(base))
baseline_nodes = set(baseline.graph.nodes())

data = copy.deepcopy(base)
data["cases"].append(copy.deepcopy(LONE_CASE))
engine = build(data)
nodes = set(engine.graph.nodes())

print("== a case with one accused and no victims ==")
check("the lone accused reaches the graph", "Lone Accused" in nodes)
check("  -> as exactly one new node", nodes - baseline_nodes == {"Lone Accused"},
      ", ".join(sorted(nodes - baseline_nodes)))
check("  -> with no edges, because nothing links them",
      engine.graph.degree("Lone Accused") == 0)
check("the complainant stays off the graph", "Sole Complainant" not in nodes)

print("\n== they answer to their own case filter ==")
only = build(copy.deepcopy(data), case_filter={"99/26"})
check("selecting 99/26 shows them", set(only.graph.nodes()) == {"Lone Accused"},
      ", ".join(sorted(only.graph.nodes())))
other = build(copy.deepcopy(data), case_filter={"05/17"})
check("selecting a different FIR does not", "Lone Accused" not in other.graph)
check("  -> and that FIR is unchanged by any of this",
      set(other.graph.nodes()) == {"Anil Sharma", "Rakesh Adhikary", "Ramesh Kumar"},
      ", ".join(sorted(other.graph.nodes())))
none = build(copy.deepcopy(data), case_filter=set())
check("deselecting everything still shows nothing",
      none.graph.number_of_nodes() == 0, f"{none.graph.number_of_nodes()} nodes")

print("\n== a standalone person still has no FIR to be selected by ==")
standalone = copy.deepcopy(base)
standalone["unlinked_people"] = list(standalone.get("unlinked_people", [])) + \
    [["Walk In", "Informant"]]
unfiltered = build(copy.deepcopy(standalone))
check("shown when unfiltered", "Walk In" in unfiltered.graph)
filtered = build(copy.deepcopy(standalone), case_filter={"05/17"})
check("hidden when a case filter is active, since no FIR could include them",
      "Walk In" not in filtered.graph)

print("\n== the sample data is not changed by any of it ==")
check("same nodes as before the fix", baseline.graph.number_of_nodes() == 10,
      f"{baseline.graph.number_of_nodes()} nodes")
check("same edges as before the fix", baseline.graph.number_of_edges() == 18,
      f"{baseline.graph.number_of_edges()} edges")

print()
if failures:
    print(f"{len(failures)} FAILED: " + "; ".join(failures))
    sys.exit(1)
print("ALL CHECKS PASSED")
