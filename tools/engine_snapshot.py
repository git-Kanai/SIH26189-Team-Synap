"""Canonical snapshot of every engine output, for checking refactors.

Capture before a change, capture after, compare. The check is not speed but
that the answers are *identical*: the same key players in the same order with
the same fragmentation figures, the same merge proposals with the same scores
in bits, the same evidence tiers on the same edges.

Written for the Phase 0 performance work, where a plausible-looking fix could
have silently changed which people the tool recommends arresting. The web API's
conformance test needs the same shape, same data in and same answers out, so
this stays current as the engine grows.

    python tools/engine_snapshot.py before      # capture, then change the engine
    python tools/engine_snapshot.py after
    python tools/engine_snapshot.py compare     # asserts nothing moved
"""
import json
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)          # tools/ sits one level under the repo root
SNAPS = os.path.join(HERE, "snapshots")
sys.path.insert(0, REPO)


def scaled_inputs(data, factor):
    """factor copies of the sample data with disjoint names, so the graph grows
    without the identity resolver collapsing everything back together."""
    if factor == 1:
        return data["cases"], data["ingested_records"]
    cases = [dict(c, fir_number=f"{c['fir_number']}-{i}")
             for i in range(factor) for c in data["cases"]]
    records = []
    for i in range(factor):
        for r in data["ingested_records"]:
            rr = json.loads(json.dumps(r))
            rr["source_file"] = f"{r['source_file']}.{i}"
            for ev in rr["events"]:
                ev["from"] = f"{ev['from']} {i}"
                ev["to"] = f"{ev['to']} {i}"
            for en in rr["entities"]:
                en["name"] = f"{en['name']} {i}"
            records.append(rr)
    return cases, records


def snapshot(factor):
    import persistence
    from core.engine import IntelligenceEngine

    data = persistence.load_data()
    cases, records = scaled_inputs(data, factor)

    engine = IntelligenceEngine()
    started = time.perf_counter()
    engine.rebuild(cases=cases, unlinked_people=data["unlinked_people"],
                   manual_links=data["manual_links"], ingested_records=records,
                   person_details_extra=data["person_details_extra"],
                   decisions=data["decisions"])
    elapsed_ms = round((time.perf_counter() - started) * 1000)

    disruption = engine.disruption or {}
    return {
        "factor": factor,
        "rebuild_ms": elapsed_ms,
        "nodes": engine.graph.number_of_nodes(),
        "edges": engine.graph.number_of_edges(),
        "assertions": len(engine.model.ledger.all()),
        # what key_players_negative decides; order matters
        "kpp_neg": [
            {k: s[k] for k in ("rank", "node", "cumulative_set",
                               "fragmentation_before", "fragmentation_after",
                               "gain", "components_after", "largest_component_after")}
            for s in disruption.get("steps", [])
        ],
        "kpp_pos": [
            {k: s.get(k) for k in ("rank", "node", "new_reach", "cumulative_coverage")}
            for s in (disruption.get("reach") or [])
        ],
        "baseline": disruption.get("baseline"),
        # what indic_phonetic_key feeds; scores must not move
        "merge_candidates": sorted(
            [{"a": c.id_a, "b": c.id_b, "score": round(c.score, 6),
              "probability": round(c.probability, 6)}
             for c in engine.merge_candidates],
            key=lambda c: (c["a"], c["b"])),
        "roles": {n: v["role"] for n, v in sorted(engine.role_map.items())},
        "covert": {n: round(v.get("covert_ratio", 0), 6)
                   for n, v in sorted(engine.role_map.items())},
        "leads": sorted([f"{l['u']}|{l['v']}|{round(l['adamic_adar'], 6)}"
                         for l in engine.leads]),
        "colocations": len(engine.colocations),
        "notable_colocations": len(engine.notable_colocations),
        "case_links": len(engine.case_links),
        "succession": len(engine.succession),
        "tiers": sorted(f"{u}|{v}|{d['tier']}|{d['confidence']}"
                        for u, v, d in engine.graph.edges(data=True)),
    }


def phonetic_probe():
    """The pairs the Indic key exists to collide, checked directly."""
    from core.resolution import indic_phonetic_key as k
    pairs = [("Dutta", "Dutt"), ("Adhikary", "Adhikari"), ("Sharma", "Sarma"),
             ("Mohammed", "Muhammad"), ("Vikram", "Wikram"), ("Jaiswal", "Zaiswal"),
             ("Bhattacharya", "Bhattacharjee"), ("Krishna", "Krishnaa"),
             ("Rakesh", "Rakesh"), ("Sunita", "Sunitha")]
    return {f"{a}/{b}": [k(a), k(b), k(a) == k(b)] for a, b in pairs}


def run(label):
    out = {"phonetic": phonetic_probe(), "scales": {}}
    for factor in (1, 25):
        print(f"  rebuilding at {factor}x ...", flush=True)
        snap = snapshot(factor)
        out["scales"][str(factor)] = snap
        print(f"    {snap['rebuild_ms']:>7} ms · {snap['nodes']} nodes,"
              f" {snap['edges']} edges, {snap['assertions']} assertions")
    os.makedirs(SNAPS, exist_ok=True)
    path = os.path.join(SNAPS, f"{label}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print(f"  written -> {os.path.basename(path)}")


def compare():
    with open(os.path.join(SNAPS, "before.json"), encoding="utf-8") as f:
        before = json.load(f)
    with open(os.path.join(SNAPS, "after.json"), encoding="utf-8") as f:
        after = json.load(f)

    failures = []
    print("\n== behaviour must be identical ==")
    if before["phonetic"] != after["phonetic"]:
        failures.append("phonetic keys changed")
        print("  FAIL  phonetic keys changed")
    else:
        collide = sum(1 for v in after["phonetic"].values() if v[2])
        print(f"  ok    phonetic keys unchanged ({collide}/{len(after['phonetic'])} pairs collide)")

    for factor in ("1", "25"):
        b, a = before["scales"][factor], after["scales"][factor]
        for key in ("nodes", "edges", "assertions", "kpp_neg", "kpp_pos", "baseline",
                    "merge_candidates", "roles", "covert", "leads", "colocations",
                    "notable_colocations", "case_links", "succession", "tiers"):
            same = b[key] == a[key]
            if not same:
                failures.append(f"{factor}x {key}")
            mark = "ok   " if same else "FAIL "
            detail = ""
            if key == "kpp_neg":
                detail = " -> " + ", ".join(s["node"] for s in a[key])
            elif key in ("nodes", "edges", "assertions", "colocations", "case_links"):
                detail = f" = {a[key]}"
            elif isinstance(a[key], list):
                detail = f" ({len(a[key])} items)"
            print(f"  {mark} {factor + 'x':<4} {key}{detail}")

    print("\n== speed ==")
    for factor in ("1", "25"):
        b, a = before["scales"][factor]["rebuild_ms"], after["scales"][factor]["rebuild_ms"]
        speedup = (b / a) if a else 0
        print(f"  {factor + 'x':<4} {b:>7} ms  ->  {a:>6} ms   ({speedup:.1f}x faster)")

    print()
    if failures:
        print(f"BEHAVIOUR CHANGED in {len(failures)} place(s): " + "; ".join(failures))
        sys.exit(1)
    print("IDENTICAL OUTPUT, FASTER")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "before"
    if mode == "compare":
        compare()
    else:
        print(f"capturing '{mode}' ...")
        run(mode)
