"""
Does the API say exactly what the desktop says?

This is Phase 1's gate, and it is the only honest way to claim "the engine is
unchanged". The claim is not that the code looks the same, it is that the same
`cases.json` produces the same key players in the same order, the same merge
proposals with the same scores in bits, the same roles, the same confidences,
the same dossier figures. A screenshot cannot check that. A changed tie-break
or a rounding applied on the way out of a route would pass every visual review
and be wrong in exactly the way that matters.

So both sides are built here in one process: an `IntelligenceEngine` driven
directly, the way `MainWindow` drives it, and the same questions asked over
HTTP. Anything that differs is printed with both values.

    python web/conformance.py

Run it after any change to the engine, the API, or anything in `core/`.
"""

import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

from fastapi.encoders import jsonable_encoder      # noqa: E402
from fastapi.testclient import TestClient          # noqa: E402

import analysis                                    # noqa: E402
import persistence                                 # noqa: E402
from analytics import temporal                     # noqa: E402
from core import casefile, caserefs, navigation, roster   # noqa: E402
from core import subject as subject_facts          # noqa: E402
from core.engine import IntelligenceEngine, empty_decisions   # noqa: E402
from web.api.main import app                       # noqa: E402

FAILURES = []
CHECKS = [0]


def check(label, desktop, web, show=False):
    """Compare one figure computed both ways."""
    CHECKS[0] += 1
    same = desktop == web
    if not same:
        FAILURES.append(label)
        print(f"  FAIL  {label}")
        print(f"          desktop: {_brief(desktop)}")
        print(f"          web    : {_brief(web)}")
    else:
        extra = f"  {_brief(desktop)}" if show else ""
        print(f"  ok    {label}{extra}")
    return same


def _brief(value, limit=110):
    text = json.dumps(value, sort_keys=True, default=str)
    return text if len(text) <= limit else text[:limit] + "…"


def desktop_engine(data):
    """The engine as `MainWindow._rebuild_engine` builds it."""
    engine = IntelligenceEngine()
    engine.rebuild(
        cases=data.get("cases", []),
        unlinked_people=data.get("unlinked_people", []),
        manual_links=data.get("manual_links", []),
        ingested_records=data.get("ingested_records", []),
        person_details_extra=data.get("person_details_extra", {}),
        decisions=data.get("decisions") or empty_decisions(),
    )
    return engine


def project(engine, min_confidence=0.0, cases=None, hypotheses=False, k=3):
    engine.min_confidence = min_confidence
    engine.case_filter = cases
    engine.show_hypotheses = hypotheses
    engine.key_player_count = k
    engine.rebuild_graph()
    return engine


def roundtrip(value):
    """What a value looks like after a trip through the API's own encoder.

    Comparing a Python object against a parsed response would otherwise fail on
    differences that belong to the transport rather than to the engine: tuples
    become lists, dict keys become strings, and a `datetime` becomes ISO-8601
    rather than `str(dt)`. Using `jsonable_encoder`, the same encoder FastAPI
    applies on the way out, means both sides are encoded identically, so a
    failure here is always about the data.

    This is deliberately *not* a licence to normalise away a real difference.
    The first run of this test reported five failures: three were this, and two
    were the timeline shipping a whole networkx graph per year slice. Widening
    the normalisation until everything matches would have hidden the second
    kind, which is the kind worth finding.
    """
    return json.loads(json.dumps(jsonable_encoder(value), sort_keys=True))


def main():
    data = persistence.load_data()
    engine = desktop_engine(data)
    client = TestClient(app)

    print("== the graph, at three projections ==")
    for label, params, query in (
        ("default", {}, ""),
        ("min_confidence=0.9", {"min_confidence": 0.9}, "?min_confidence=0.9"),
        ("hypotheses on", {"hypotheses": True}, "?hypotheses=true"),
    ):
        project(engine, **params)
        web = client.get("/api/graph" + query).json()
        check(f"node set [{label}]",
              sorted(engine.graph.nodes()),
              sorted(n["name"] for n in web["nodes"]), show=True)
        check(f"edge set [{label}]",
              sorted(tuple(sorted((u, v))) for u, v in engine.graph.edges()),
              sorted(tuple(sorted((e["u"], e["v"]))) for e in web["edges"]))
        check(f"edge confidences [{label}]",
              roundtrip(sorted(f"{min(u, v)}|{max(u, v)}|{d.get('confidence')}|{d.get('tier')}"
                               for u, v, d in engine.graph.edges(data=True))),
              sorted(f"{min(e['u'], e['v'])}|{max(e['u'], e['v'])}|"
                     f"{e.get('confidence')}|{e.get('tier')}" for e in web["edges"]))

    print("\n== the case filter's tri-state ==")
    firs = engine.available_fir_numbers()
    project(engine, cases=None)
    all_nodes = sorted(engine.graph.nodes())
    project(engine, cases=set())
    none_nodes = sorted(engine.graph.nodes())
    project(engine, cases={firs[0]})
    one_nodes = sorted(engine.graph.nodes())

    check("no ?cases -> every case", all_nodes,
          sorted(n["name"] for n in client.get("/api/graph").json()["nodes"]),
          show=True)
    check("?cases= -> nothing at all", none_nodes,
          sorted(n["name"] for n in client.get("/api/graph?cases=").json()["nodes"]),
          show=True)
    check(f"?cases={firs[0]} -> that case", one_nodes,
          sorted(n["name"] for n in
                 client.get(f"/api/graph?cases={firs[0]}").json()["nodes"]), show=True)

    project(engine)

    print("\n== every analysis ==")
    check("disruption (key players, in order, with fragmentation)",
          roundtrip(engine.disruption),
          client.get("/api/analytics/disruption").json(), show=False)
    check("  -> the removal set itself",
          [s["node"] for s in engine.disruption["steps"]],
          [s["node"] for s in client.get("/api/analytics/disruption").json()["steps"]],
          show=True)
    check("roles and covert ratios", roundtrip(engine.role_map),
          client.get("/api/analytics/roles").json())
    check("leads (link prediction)", roundtrip(engine.leads),
          client.get("/api/analytics/leads").json())
    check("crime linkage", roundtrip(engine.case_links),
          client.get("/api/analytics/linkage").json())
    web_timeline = client.get("/api/analytics/timeline").json()
    check("timeline slices (shape per year, not the graph)",
          roundtrip([{"year": s["year"], "stats": s["stats"]} for s in engine.timeline]),
          web_timeline["slices"])
    check("timeline growth summary",
          roundtrip(temporal.growth_summary(engine.timeline)),
          web_timeline["growth"])
    check("succession", roundtrip(engine.succession), web_timeline["succession"])

    # The year graphs are served separately rather than inlined per slice,
    # so check one actually matches the slice the desktop would swap the canvas to.
    year = engine.timeline[-1]["year"]
    web_year = client.get(f"/api/analytics/timeline/{year}").json()
    check(f"timeline {year}: node set",
          sorted(engine.timeline[-1]["graph"].nodes()),
          sorted(n["name"] for n in web_year["nodes"]), show=True)
    check(f"timeline {year}: edge count",
          engine.timeline[-1]["graph"].number_of_edges(), len(web_year["edges"]),
          show=True)

    movement = client.get("/api/analytics/movement").json()
    check("located pings", roundtrip(engine.location_pings), movement["pings"])
    check("co-locations", roundtrip(engine.colocations), movement["colocations"])
    check("notable co-locations only", roundtrip(engine.notable_colocations),
          movement["notable"])

    desktop_patterns = analysis.compute_anomalies(
        data.get("ingested_records", []), engine.network_analysis, engine.graph,
        engine.extra_recommendations())
    web_patterns = client.get("/api/analytics/patterns").json()
    check("frequency spikes", roundtrip(desktop_patterns["frequency_spikes"]),
          web_patterns["frequency_spikes"])
    check("financial outliers", roundtrip(desktop_patterns["financial_outliers"]),
          web_patterns["financial_outliers"])
    check("recommendations, in priority order",
          roundtrip(desktop_patterns["recommendations"]),
          web_patterns["recommendations"])

    print("\n== identity resolution ==")
    web_candidates = client.get("/api/resolution/candidates").json()
    check("merge candidates with scores in bits",
          roundtrip([{"id_a": c.id_a, "id_b": c.id_b, "score": c.score,
                      "probability": c.probability, "strength": c.strength}
                     for c in engine.merge_candidates]),
          [{"id_a": c["id_a"], "id_b": c["id_b"], "score": c["score"],
            "probability": c["probability"], "strength": c["strength"]}
           for c in web_candidates])
    check("  -> count", len(engine.merge_candidates), len(web_candidates), show=True)

    print("\n== one subject, end to end ==")
    subject = sorted(engine.graph.nodes())[0]
    entity_info = roster.entity_info(data.get("cases", []),
                                     data.get("ingested_records", []))
    details = subject_facts.person_details(
        subject, entity_info=entity_info, cases=data.get("cases", []),
        person_details_extra=data.get("person_details_extra", {}),
        graph=engine.graph, network_analysis=engine.network_analysis)
    web_entity = client.get(f"/api/entities/{subject}").json()
    check(f"details for {subject!r}", roundtrip(details), web_entity["details"])
    check("  -> risk band", details["risk"],
          web_entity["details"]["risk"], show=True)

    gathered = subject_facts.person_dossier(
        subject, engine=engine, ingested_records=data.get("ingested_records", []),
        anomalies=desktop_patterns)
    web_dossier = client.get(f"/api/entities/{subject}/dossier").json()
    check("dossier: call records", roundtrip(gathered["calls"]), web_dossier["calls"])
    check("dossier: transactions", roundtrip(gathered["transactions"]),
          web_dossier["transactions"])
    check("dossier: co-locations", roundtrip(gathered["colocations"]),
          web_dossier["colocations"])
    check("dossier: assertion count", len(gathered["assertions"]),
          len(web_dossier["assertions"]), show=True)
    check("dossier: associates",
          roundtrip(subject_facts.associate_rows(engine.graph, subject)),
          web_dossier["associates"])
    check("dossier: every section present even when empty",
          sorted(["subject", "entity", "details", "role", "calls", "contacts",
                  "transactions", "counterparties", "colocations",
                  "notable_pairs", "assertions", "spikes", "outliers",
                  "associates", "evidence"]),
          sorted(web_dossier.keys()))

    print("\n== evidence for one link ==")
    u, v = sorted(engine.graph.edges())[0]
    summary = engine.evidence_for_pair(u, v)
    web_evidence = client.get("/api/evidence", params={"u": u, "v": v}).json()
    check(f"confidence for {u} — {v}", summary["confidence"],
          web_evidence["confidence"], show=True)
    check("  -> tier", summary["tier"], web_evidence["tier"], show=True)
    check("  -> independent sources", summary["sources"], web_evidence["sources"])
    check("  -> assertion count", len(summary["assertions"]),
          len(web_evidence["assertions"]), show=True)

    print("\n== path tracing keeps its weakest link ==")
    nodes = sorted(engine.graph.nodes())
    traced = None
    for target in nodes[1:]:
        traced = navigation.trace_path(engine.graph, nodes[0], target)
        if traced and len(traced["hops"]) > 1:
            break
    web_path = client.get("/api/path",
                          params={"source": traced["source"],
                                  "target": traced["target"]}).json()
    check("path", traced["path"], web_path["path"], show=True)
    check("weakest link", list(traced["weakest"]), web_path["weakest"], show=True)
    check("  -> its confidence", traced["confidence"],
          web_path["weakest_confidence"], show=True)

    print("\n== ego expansion does not recompute centrality ==")
    root = max(engine.graph.nodes(), key=lambda n: engine.graph.degree(n))
    sub = navigation.ego_subgraph(engine.graph, root, 1)
    web_ego = client.get("/api/ego", params={"root": root, "depth": 1}).json()
    check(f"ego({root}, 1) node set", sorted(sub.nodes()),
          sorted(n["name"] for n in web_ego["nodes"]), show=True)
    check("  -> hidden count reported",
          engine.graph.number_of_nodes() - sub.number_of_nodes(),
          web_ego["ego"]["hidden"], show=True)
    check("  -> betweenness is the whole network's, not the slice's",
          roundtrip(engine.network_analysis[root]["betweenness"]),
          [n for n in web_ego["nodes"] if n["name"] == root][0]["betweenness"],
          show=True)

    print("\n== the roster ==")
    check("entity rows",
          roundtrip([list(r) for r in roster.entity_rows(
              data.get("cases", []),
              [tuple(x) for x in data.get("unlinked_people", [])],
              data.get("ingested_records", []))]),
          [[e["name"], e["role"], e["source"]]
           for e in client.get("/api/entities").json()])
    check("available FIRs", engine.available_fir_numbers(),
          client.get("/api/overview").json()["firs"], show=True)

    print("\n== the shell's panels ==")
    project(engine)
    check("overview figures and findings", roundtrip(casefile.overview(engine)),
          client.get("/api/analytics/overview").json())
    check("disruption headline", casefile.disruption_summary(engine.disruption),
          client.get("/api/analytics/disruption/summary").json()["text"])
    check("structural bridges",
          roundtrip(casefile.bridges(engine.graph, engine.network_analysis)),
          client.get("/api/analytics/bridges").json(), show=True)
    check("evidence table rows, in order",
          roundtrip(casefile.link_rows(engine.graph, engine.model.ledger)),
          client.get("/api/evidence/links").json())
    check("resolved identities", roundtrip(casefile.resolved_identities(engine)),
          client.get("/api/resolution/resolved").json(), show=True)
    web_report = client.get("/api/report").json()
    check("case report sections",
          roundtrip(casefile.report_sections(engine, data.get("cases", []))),
          web_report["sections"])
    check("  -> and footer", casefile.REPORT_FOOTER, web_report["footer"])
    entity_info = roster.entity_info(data.get("cases", []), data.get("ingested_records", []))
    for fir in firs:
        case = next(c for c in data["cases"] if c["fir_number"] == fir)
        web_case = client.get("/api/cases/detail", params={"fir": fir}).json()
        check(f"FIR {fir}: people and their network roles",
              roundtrip(casefile.case_people(
                  case, engine=engine, graph=engine.graph,
                  network_analysis=engine.network_analysis, entity_info=entity_info)),
              web_case["people"])
    check("entity types for the navigator",
          sorted((n, d.get("node_type", "person")) for n, d in engine.graph.nodes(data=True)),
          sorted((n["name"], n["node_type"]) for n in client.get("/api/nodes").json()))
    for selection in (None, set(), {firs[0]}, set(firs[:2])):
        project(engine, cases=selection)
        query = "" if selection is None else "?cases=" + ",".join(sorted(selection))
        web_view = client.get("/api/overview" + query).json()
        check(f"Cases wording for {sorted(selection) if selection is not None else 'all'}",
              [caserefs.case_filter_label(selection, len(firs)),
               caserefs.case_filter_status(selection, len(firs))],
              [web_view["case_filter_label"], web_view["case_filter_status"]], show=True)
    project(engine)

    print("\n== the source file was not touched ==")
    after = persistence.load_data()
    check("cases.json unchanged by a read-only run",
          json.dumps(data, sort_keys=True), json.dumps(after, sort_keys=True))

    print()
    if FAILURES:
        print(f"CONFORMANCE FAILED in {len(FAILURES)} of {CHECKS[0]} checks:")
        for name in FAILURES:
            print(f"  - {name}")
        sys.exit(1)
    print(f"API MATCHES DESKTOP — {CHECKS[0]} checks")


if __name__ == "__main__":
    main()
