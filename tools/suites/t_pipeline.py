import sys
from _bootstrap import DEMO, OUT  # noqa: F401

from persistence import load_data
from core.derive import derive
from core.assertions import project_to_graph
from core.resolution import propose_merges
from analytics import disruption, leads, roles, linkage, temporal

data = load_data()
model = derive(
    cases=data["cases"],
    unlinked_people=[tuple(x) for x in data.get("unlinked_people", [])],
    manual_links=[tuple(x) for x in data.get("manual_links", [])],
    ingested_records=data.get("ingested_records", []),
    person_details_extra=data.get("person_details_extra", {}),
)

print("=== DERIVED ===")
print("entities:", len(model.store.canonical_entities()))
print("assertions:", len(model.ledger.all()))
print("pairs:", len(model.ledger.pairs()))

g = project_to_graph(model.ledger,
                     isolated_names=model.canonical_isolated(),
                     entity_types=model.canonical_entity_types())
print("graph:", g.number_of_nodes(), "nodes,", g.number_of_edges(), "edges")

print("\n=== EDGE EVIDENCE ===")
for u, v, d in list(g.edges(data=True))[:6]:
    print(f"  {u} -- {v}: conf={d['confidence']} tier={d['tier']} "
          f"sources={d['source_count']} rel={d['relation']}")

print("\n=== EXPLAIN ONE LINK ===")
u, v = list(g.edges())[0]
s = model.ledger.summary_for_pair(u, v)
print(f"  {s['pair']}  confidence={s['confidence']}  tier={s['tier']}")
for a in s["assertions"][:4]:
    print(f"    - [{a.method_label}] {a.source_ref} {a.locator} conf={a.confidence}")

print("\n=== MERGE PROPOSALS (real data) ===")
props = propose_merges(model.store)
print(f"  {len(props)} proposals")
for c in props[:5]:
    print(f"   [{c.strength}] {c.name_a} <-> {c.name_b}  {c.score} bits p={c.probability}")
    for r in c.reasons:
        print(f"        - {r}")

print("\n=== DISRUPTION (KPP) ===")
summary = disruption.summarize_disruption(g, k=3)
print("  baseline:", summary["baseline"])
for s in summary["steps"]:
    print(f"   {s['rank']}. remove {s['node']}: F {s['fragmentation_before']} -> "
          f"{s['fragmentation_after']} (+{s['gain']}), components {s['components_after']}, "
          f"largest {s['largest_component_after']}")
if summary["set_effect"]:
    e = summary["set_effect"]
    print(f"  SET {e['removed']}: components {e['before']['components']} -> {e['after']['components']}, "
          f"largest {e['before']['largest_component']} -> {e['after']['largest_component']}")
print("  reach (KPP-Pos):")
for s in summary["reach"]:
    print(f"   {s['rank']}. {s['node']} -> covers {s['coverage']:.0%}")

print("\n=== LEADS ===")
ls = leads.predict_links(g)
print(f"  {len(ls)} leads")
for l in ls[:5]:
    print("   ", leads.describe_lead(l))

print("\n=== ROLES ===")
rm = roles.classify(g)
for name, d in sorted(rm.items(), key=lambda kv: -kv[1]["betweenness"])[:6]:
    print(f"   {name:20} {d['role']:12} btw={d['betweenness']:.3f} deg={d['degree']} "
          f"covert={d['covert_ratio']:+.2f} {d['flags']}")
print("  low-visibility brokers:", [n for n, _ in roles.low_visibility_brokers(rm)])

print("\n=== CRIME LINKAGE ===")
lk = linkage.link_cases(data["cases"])
print(f"  {len(lk)} linked pairs")
for l in lk:
    print(f"   FIR {l['fir_a']} <-> {l['fir_b']} score={l['score']} :: {'; '.join(l['reasons'])}")

print("\n=== TIMELINE ===")
tl = temporal.build_timeline(model.ledger, model.canonical_entity_types(), model.canonical_isolated())
for row in temporal.growth_summary(tl):
    print("   ", row)
succ = temporal.detect_succession(tl)
print(f"  succession candidates: {len(succ)}")
for e in succ[:3]:
    print("   ", e["summary"])

print("\nOK")
