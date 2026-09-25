import sys
from _bootstrap import DEMO, OUT  # noqa: F401

from core.entity import EntityStore
from core.resolution import (propose_merges, indic_phonetic_key, normalize_name,
                             token_set_similarity, initials_compatible)

print("-- phonetic keys --")
for a, b in [("Dutta", "Dutt"), ("Adhikary", "Adhikari"), ("Sharma", "Sarma"),
             ("Mohammed", "Muhammad"), ("Meena", "Mina"), ("Yadav", "Yadaw"),
             ("Sharma", "Verma")]:
    print(f"  {a:12} {indic_phonetic_key(a):8} | {b:12} {indic_phonetic_key(b):8} "
          f"{'MATCH' if indic_phonetic_key(a) == indic_phonetic_key(b) else 'differ'}")

print("\n-- normalize --")
for n in ["Shri Anil Sharma", "Md. Rakesh Adhikary", "Anil Sharma S/o D. Sharma", "A. Sharma"]:
    print(f"  {n!r:35} -> {normalize_name(n)!r}")

print("\n-- initials --")
print("  A. Sharma / Anil Sharma:", initials_compatible("A. Sharma", "Anil Sharma"))
print("  A. Sharma / Manoj Dutta:", initials_compatible("A. Sharma", "Manoj Dutta"))
print("  sim Anil Sharma/Sharma Anil:", round(token_set_similarity("Anil Sharma", "Sharma Anil"), 3))

store = EntityStore()
store.upsert("Anil Sharma", "person", {"phone": "9876500001"}, source_ref="FIR 05/17")
store.upsert("A. Sharma", "person", {"phone": "9876500001"}, source_ref="cdr.csv")
store.upsert("Anil Kumar Sharma", "person", {}, source_ref="FIR 09/21")
store.upsert("Manoj Dutta", "person", {"phone": "9876500002"}, source_ref="FIR 12/18")
store.upsert("Manoj Dutt", "person", {}, source_ref="statement.txt")
store.upsert("Rakesh Adhikary", "person", {}, source_ref="FIR 05/17")
store.upsert("Rakesh Adhikari", "person", {}, source_ref="fin.csv")
store.upsert("Sarbani Das", "person", {}, source_ref="FIR 08/20")
store.upsert("Suresh Yadav", "person", {}, source_ref="FIR 21/19")

print("\n-- merge proposals --")
for c in propose_merges(store):
    print(f"  [{c.strength:6}] {c.name_a}  <->  {c.name_b}   "
          f"{c.score:6.2f} bits  p={c.probability:.3f}")
    for r in c.reasons:
        print(f"            - {r}")

print("\n-- after accepting top proposal --")
cands = propose_merges(store)
if cands:
    store.merge(cands[0].id_a, cands[0].id_b)
print("  canonical for 'A. Sharma':", store.canonical_name_for("A. Sharma"))
print("  group:", store.merged_group("Anil Sharma"))
print("  n canonical entities:", len(store.canonical_entities()))
