import os
import sys
from _bootstrap import DEMO, OUT  # noqa: F401

from persistence import load_data
from ingestion import normalize_cdr_csv
from core.engine import IntelligenceEngine
from analytics.geospatial import find_colocations, location_pings

data = load_data()
records = list(data.get("ingested_records", []))
tower_rec = normalize_cdr_csv(
    os.path.join(DEMO, "information", "cdr_tower_sample.csv"))
records.append(tower_rec)

print("=== tower CSV parsed ===")
for e in tower_rec["events"]:
    print(" ", e["from"], "->", e["to"], e["timestamp"], e["attributes"].get("tower_id"),
          e["attributes"].get("tower_lat"), e["attributes"].get("tower_lon"))

pings = location_pings(records)
print(f"\n=== {len(pings)} pings ===")
for p in pings:
    print(" ", p["entity"], p["time"], p["tower_id"])

colocations = find_colocations(records)
print(f"\n=== {len(colocations)} colocations ===")
for c in colocations:
    print(f"  {c['a']} <-> {c['b']}  dist={c['distance_km']}km gap={c['gap_minutes']}min tower={c['tower_id']}")

eng = IntelligenceEngine()
eng.rebuild(cases=data["cases"],
            unlinked_people=[tuple(x) for x in data.get("unlinked_people", [])],
            manual_links=[tuple(x) for x in data.get("manual_links", [])],
            ingested_records=records,
            person_details_extra=data.get("person_details_extra", {}),
            decisions={"merges": [], "verifications": []})

print("\n=== engine.colocations ===", len(eng.colocations))
print("=== engine.location_pings ===", len(eng.location_pings))

print("\n=== graph includes co-located pair as an edge? ===")
print("Rakesh Adhikary - Manoj Dutta edge:", eng.graph.has_edge("Rakesh Adhikary", "Manoj Dutta"))
if eng.graph.has_edge("Rakesh Adhikary", "Manoj Dutta"):
    d = eng.graph.edges["Rakesh Adhikary", "Manoj Dutta"]
    print("  data:", d)

summary = eng.evidence_for_pair("Rakesh Adhikary", "Manoj Dutta")
print("\n=== evidence summary ===")
print(" tier:", summary["tier"], "confidence:", summary["confidence"])
for a in summary["assertions"]:
    print("  -", a.method_label, a.source_ref, a.locator, a.predicate)

# There is deliberately no `eng.case_locations()` any more, and this script
# asked for one until the call was removed here. The station gazetteer and the
# map projection existed to feed a scatter plot that has since gone, and
# hand-typed approximate coordinates presented as locations were a poor fit for
# a tool whose whole argument is that every claim states its provenance.
# Distance between towers is still real evidence, which is why `haversine_km`
# survived and this did not.

print("\n=== notable (deduped, filtered) colocations ===")
for c in eng.notable_colocations:
    print(f"  {c['a']} <-> {c['b']}  dist={c['distance_km']}km gap={c['gap_minutes']}min")

print("\n=== recommendations include geospatial? ===")
recs = eng.extra_recommendations()
geo_recs = [r for r in recs if "meeting" in r["title"].lower()]
for r in geo_recs:
    print(" ", r["title"])
    print("   ", r["justification"])

print("\nOK")
