import os
import sys
from _bootstrap import DEMO, OUT  # noqa: F401

from persistence import load_data
from ingestion import normalize_cdr_csv
from core.engine import IntelligenceEngine

data = load_data()            # read-only; nothing is written back
records = list(data.get("ingested_records", []))
records.append(normalize_cdr_csv(
    os.path.join(DEMO, "information", "cdr_messy_sample.csv")))

eng = IntelligenceEngine()
eng.rebuild(cases=data["cases"],
            unlinked_people=[tuple(x) for x in data.get("unlinked_people", [])],
            manual_links=[tuple(x) for x in data.get("manual_links", [])],
            ingested_records=records,
            person_details_extra=data.get("person_details_extra", {}),
            decisions={"merges": [], "verifications": []})

print("=== BEFORE RESOLUTION ===")
print("graph:", eng.graph.number_of_nodes(), "nodes,", eng.graph.number_of_edges(), "edges")
print("nodes:", sorted(eng.graph.nodes()))

print("\n=== MERGE PROPOSALS ===")
for c in eng.merge_candidates:
    print(f"  [{c.strength:6}] {c.name_a:20} <-> {c.name_b:20} {c.score:6.2f} bits p={c.probability:.3f}")
    for r in c.reasons:
        print(f"           - {r}")

print("\n=== ACCEPT ALL 'strong' + phonetic proposals ===")
accepted = [c for c in eng.merge_candidates if c.score >= 6.0]
for c in accepted:
    eng.accept_merge(c)
    print("  accepted:", c.name_a, "<->", c.name_b)

eng.rebuild(cases=data["cases"],
            unlinked_people=[tuple(x) for x in data.get("unlinked_people", [])],
            manual_links=[tuple(x) for x in data.get("manual_links", [])],
            ingested_records=records,
            person_details_extra=data.get("person_details_extra", {}),
            decisions=eng.decisions)

print("\n=== AFTER RESOLUTION ===")
print("graph:", eng.graph.number_of_nodes(), "nodes,", eng.graph.number_of_edges(), "edges")
print("nodes:", sorted(eng.graph.nodes()))
print("\nmerged groups:")
for n in sorted(eng.graph.nodes()):
    grp = eng.merged_names(n)
    if len(grp) > 1:
        print(f"   {n}  <=  {grp}")

print("\n=== EVIDENCE ON A MERGED LINK ===")
s = eng.evidence_for_pair("Anil Sharma", "Manoj Dutta")
if s:
    print(f"  {s['pair']} conf={s['confidence']} tier={s['tier']}")
    print("  sources:", s["sources"])
    for a in s["assertions"][:5]:
        print(f"    - [{a.method_label}] {a.source_ref} {a.locator} conf={a.confidence}")

print("\n=== DISRUPTION AFTER RESOLUTION ===")
for st in eng.disruption["steps"]:
    print(f"  {st['rank']}. {st['node']}: components -> {st['components_after']}, "
          f"largest -> {st['largest_component_after']} (F +{st['gain']})")

print("\n=== ROLES / COVERT ===")
for name, d in sorted(eng.role_map.items(), key=lambda kv: -kv[1]["covert_ratio"])[:5]:
    print(f"  {name:20} {d['role']:12} covert={d['covert_ratio']:+.2f} deg={d['degree']} {d['flags']}")

print("\n=== CONFIDENCE FILTER ===")
for thr in (0.0, 0.9, 0.96):
    eng.min_confidence = thr
    eng.rebuild_graph()
    print(f"  min_conf={thr}: {eng.graph.number_of_nodes()} nodes, {eng.graph.number_of_edges()} edges")

eng.min_confidence = 0.0
eng.show_hypotheses = True
eng.rebuild_graph()
print(f"  with hypotheses: {eng.graph.number_of_edges()} edges")

print("\nOK")
