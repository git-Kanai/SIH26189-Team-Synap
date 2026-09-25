"""
The HTTP surface over the intelligence engine.

`core.engine.IntelligenceEngine` was already the service boundary: raw dicts
in, derived state out, no Qt anywhere, so this is a wrapper, not a rewrite.
That is the whole claim of this phase and it is checked, not asserted:
`web/conformance.py` builds the engine directly the way the desktop does,
queries the same things over HTTP, and fails if a single figure differs.

Three rules hold here.

**No route computes anything.** A route parses its query string, opens a
projection, reads what the engine already derived, and serialises it. Any
threshold, ranking or band that appears in this file is a rule the desktop does
not have, and the two front ends would then disagree about the same case file
while both looking correct. Building this surface turned up five such rules
still living in widget files; all five moved to `core/` rather than being
retyped here.

**The projection is a query string, because it already was a parameter.**
`min_confidence` and the case filter are settings on the engine, applied
together in `project_to_graph()`. They are not alternatives and not modes:
they compose, and they map onto the URL directly.

**Mutations write raw sources and analyst decisions, never derived state.** The
derivation invariant is what makes an old `cases.json` load losslessly and
every merge reversible, and it does not stop being true over HTTP.
"""

import json
import os
import secrets
import tempfile
from collections import OrderedDict

from fastapi import Body, Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

import ai_assistant
import ai_providers
import analysis
import fir_extraction
import ingestion
import persistence
from analytics import temporal
from core import casefile, caserefs, navigation, roster
from core import subject as subject_facts

from . import serialise
from .session import EngineSession

app = FastAPI(
    title="Criminal Network Analysis API",
    version="1.0.0",
    description=__doc__,
)

SESSION = EngineSession()


# ---------------------------------------------------------------------------
# Projection parameters
# ---------------------------------------------------------------------------

def parse_cases(raw):
    """The case filter's tri-state, as a query string.

    | URL | means |
    |---|---|
    | (absent) | every case |
    | `?cases=1/24,2/24` | those cases |
    | `?cases=` | **nothing at all** |

    The third row is the one worth being careful about. An analyst who
    deselects every FIR must be shown an empty graph, not the whole network.
    Reading "no cases named" as "no filter applied" fails in the direction that
    looks like the filter is broken. `core.caserefs.describe_case_filter` holds
    the same distinction in words.
    """
    if raw is None:
        return None
    return {part.strip() for part in raw.split(",") if part.strip()}


def projection_params(
    min_confidence: float = Query(
        0.0, ge=0.0, le=1.0,
        description="Hide links whose combined confidence is below this."),
    cases: str = Query(
        None,
        description="Comma-separated FIR numbers. Omit for every case; "
                    "pass empty to select none."),
    hypotheses: bool = Query(
        False,
        description="Overlay predicted links. Display only — they never feed "
                    "back into centrality or the next round of prediction."),
    k: int = Query(3, ge=1, le=12, description="Key-player set size."),
):
    return {"min_confidence": min_confidence, "cases": parse_cases(cases),
            "hypotheses": hypotheses, "k": k}


Proj = Depends(projection_params)


def _anomalies(engine):
    """The Suspicious Patterns panel. Composed in `analysis.compute_anomalies`
    so this and the desktop produce the same ranked list."""
    return analysis.compute_anomalies(
        SESSION.data.get("ingested_records", []),
        engine.network_analysis,
        engine.graph,
        engine.extra_recommendations(),
    )


def _photo_path(name):
    """Absolute path of `name`'s stored photo, or None.

    The map is written by the desktop app on Windows, so its relative paths
    use backslashes ("photos\\kavita_roy.jpeg"). On a Linux host a backslash is
    an ordinary filename character, and joining that path would look for a file
    literally named `photos\\kavita_roy.jpeg`, so every photo would silently
    vanish at deploy time. Normalised here, once.

    The resolved path must also sit inside the photos directory. The map is
    server-side data, but a path that escapes it is refused rather than served.
    """
    return _inside(persistence.PHOTOS_DIR, persistence.load_photos().get(name))


def _photos_on_file():
    """name -> version for every photo that will actually be served.

    The version is the file's modification time. Photos are served with a
    cache lifetime, so without it a replaced photo would keep showing the old
    face until the cache expired.
    """
    out = {}
    for name in persistence.load_photos():
        path = _photo_path(name)
        if path:
            out[name] = int(os.path.getmtime(path) * 1000)
    return out


def _inside(root, rel):
    """`rel` (written by either front end, with either separator) resolved
    under DATA_DIR, or None if it escapes `root` or is not a file."""
    if not rel:
        return None
    rel = str(rel).replace("\\", "/")
    root = os.path.realpath(root)
    path = os.path.realpath(os.path.join(persistence.DATA_DIR, *rel.split("/")))
    if os.path.commonpath([root, path]) != root or not os.path.isfile(path):
        return None
    return path


# Uploads are read whole into memory, so they are capped. A scanned FIR PDF or
# a month of CDR rows sits well inside this.
MAX_UPLOAD = 25 * 1024 * 1024
PHOTO_TYPES = {".png": b"\x89PNG", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8", ".webp": b"RIFF"}


def _upload_name(filename, allowed):
    """The file's own name, stripped of any path, if its extension is one of
    `allowed`. The name matters: a CSV adapter records it as the source."""
    name = os.path.basename(str(filename or "").replace("\\", "/")).strip()
    ext = os.path.splitext(name)[1].lower()
    if not name or ext not in allowed:
        raise HTTPException(422, f"Expected a {', '.join(sorted(allowed))} file, got {name or 'nothing'!r}.")
    return name, ext


def _check_size(data):
    if not data:
        raise HTTPException(422, "The file is empty.")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, f"The file is larger than {MAX_UPLOAD // (1024 * 1024)} MB.")


def _require_node(engine, name):
    if engine.graph is None or name not in engine.graph:
        raise HTTPException(404, f"{name!r} is not in the current projection — "
                                 f"the confidence filter or case filter may have removed it")


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

@app.get("/api/health", tags=["status"])
def health():
    return {"status": "ok", "data_version": SESSION.data_version}


@app.get("/api/overview", tags=["status"])
def overview(params: dict = Proj):
    """Everything a shell needs on first paint: counts, the analysis log, the
    FIR list for the case filter, and the engine's own run report."""
    with SESSION.projection(**params) as engine:
        data = SESSION.data
        return {
            "data_version": SESSION.data_version,
            "stats": engine.stats(),
            "tiers": casefile.tier_counts(engine),
            "counts": {
                "cases": len(data.get("cases", [])),
                "sources": len(data.get("ingested_records", [])),
                "entities": len(engine.model.store.canonical_entities()) if engine.model else 0,
                "assertions": len(engine.model.ledger.all()) if engine.model else 0,
                "merge_candidates": len(engine.merge_candidates),
                "accepted_merges": sum(1 for d in engine.decisions.get("merges", [])
                                       if d.get("decision") == "accepted"),
            },
            "firs": engine.available_fir_numbers(),
            # The desktop's wording for this selection, the sentence, the
            # Cases button and the status segment, from the one module that
            # knows the tri-state.
            "case_filter_text": caserefs.describe_case_filter(engine.case_filter),
            "case_filter_label": caserefs.case_filter_label(
                engine.case_filter, len(engine.available_fir_numbers())),
            "case_filter_status": caserefs.case_filter_status(
                engine.case_filter, len(engine.available_fir_numbers())),
            "ai_status": ai_providers.status_text(),
            "run_log": serialise.run_log_payload(engine.run_log),
        }


# ---------------------------------------------------------------------------
# The graph
# ---------------------------------------------------------------------------

LAYOUT_PATTERN = "^(organic|hierarchy|circular|grid|radial)$"


def _canvas_payload(engine, layout, known=None, root=None, depth=1, year=None):
    """What the canvas draws: the projection, or an ego network inside it.

    One path for every graph route, so the plain graph, the ego view and the
    pinned-position request cannot disagree about what a node payload holds.
    `root` is also the radial layout's centre, exactly as on the desktop.

    `year` swaps the projection for the network as known at the end of that
    year, which is what the desktop's timeline slider does to its canvas. An
    ego view then explores inside that year, as the desktop's does.
    """
    whole = engine.graph
    if year is not None:
        match = next((s for s in engine.timeline if s["year"] == year), None)
        if match is None:
            years = [s["year"] for s in engine.timeline]
            raise HTTPException(404, f"no slice for {year}; have {years}")
        whole = match["graph"]
    if root:
        if whole is None or root not in whole:
            where = ("the current projection — the confidence filter or case filter may "
                     "have removed it" if year is None
                     else f"the network as known at the end of {year}")
            raise HTTPException(404, f"{root!r} is not in {where}")
        sub = navigation.ego_subgraph(whole, root, depth)
        view = _WithGraph(engine, sub, whole=whole)
    elif year is not None:
        sub, view = whole, _WithGraph(engine, whole, whole=whole)
    else:
        sub, view = whole, engine
    payload = serialise.graph_payload(
        view, layout=layout, known=known, center=root, photos=_photos_on_file())
    payload["year"] = year
    payload["ego"] = None
    if root:
        payload["ego"] = {
            "root": root,
            "depth": depth,
            "shown": sub.number_of_nodes(),
            "total": whole.number_of_nodes(),
            "hidden": whole.number_of_nodes() - sub.number_of_nodes(),
        }
    return payload


@app.get("/api/graph", tags=["graph"])
def graph(params: dict = Proj,
          layout: str = Query("organic", pattern=LAYOUT_PATTERN)):
    """The projected graph with server-computed layout coordinates.

    Layouts are computed here rather than in the browser because `hierarchy`
    ranks rows by brokerage rather than degree. That is the covert-network
    argument drawn, not a cosmetic choice, and it belongs in one language.
    """
    with SESSION.projection(**params) as engine:
        return _canvas_payload(engine, layout)


@app.get("/api/ego", tags=["graph"])
def ego(root: str, depth: int = Query(1, ge=1, le=6), params: dict = Proj,
        layout: str = Query("organic", pattern=LAYOUT_PATTERN)):
    """The ego network around one entity, out to `depth` hops.

    Progressive disclosure: an investigation proceeds from a name outward, not
    from the whole dataset inward. The caller is told what was hidden: a view
    that silently drops most of the network is a trap.
    """
    with SESSION.projection(**params) as engine:
        return _canvas_payload(engine, layout, root=root, depth=depth)


class CanvasRequest(BaseModel):
    layout: str = Field("organic", pattern=LAYOUT_PATTERN)
    # Normalised layout-space positions the analyst has dragged or already
    # seen, keyed by node name. Honoured by `organic` as fixed points.
    known: dict[str, tuple[float, float]] = Field(default_factory=dict)
    root: str | None = None
    depth: int = Field(1, ge=1, le=6)
    # The timeline: show the network as known at the end of this year.
    year: int | None = None


@app.post("/api/graph/view", tags=["graph"])
def graph_view(body: CanvasRequest, params: dict = Proj):
    """The canvas's own request: projection, layout, pinned positions, ego.

    A POST because of `known`. When the projection changes (a case filter
    toggled, the confidence floor moved) the desktop re-runs the layout with
    every card the analyst already has on screen pinned in place, so only the
    genuinely new cards move. That is what makes a dragged arrangement survive
    a data change, and it needs the client to send the positions it holds.
    Positions are the client's to own; the layout that fills in the rest stays
    in Python.
    """
    known = {name: tuple(point) for name, point in body.known.items()}
    with SESSION.projection(**params) as engine:
        return _canvas_payload(engine, body.layout, known=known or None,
                               root=body.root, depth=body.depth, year=body.year)


@app.get("/api/photos/{name}", tags=["graph"])
def photo(name: str):
    """The stored photograph for one entity, if there is one.

    The graph payload's `has_photo` says in advance which names will answer,
    so the canvas never asks for a photo that does not exist.
    """
    path = _photo_path(name)
    if path is None:
        raise HTTPException(404, f"no photo on file for {name!r}")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=300",
                                       "X-Content-Type-Options": "nosniff"})


class _WithGraph:
    """An engine view with a different graph attached.

    The ego endpoint needs the node payload builder, which reads roles,
    centrality and merged names off the engine, to run over a subgraph.
    Centrality is deliberately *not* recomputed on the subgraph: the numbers
    describe a person's position in the whole network, and recomputing them
    over the visible slice would make an entity's betweenness change when the
    analyst zoomed in, which is not a thing betweenness means.

    Degree follows the same rule, via `whole_graph`. The desktop card's
    subtitle reads `self.graph.degree(name)` over the whole projection while it
    draws the ego slice, so "7 links" stays 7 when exploring shows only three
    of them. `whole` is overridable for the timeline, where the year's own
    network *is* the whole.
    """

    def __init__(self, engine, graph, whole=None):
        self._engine = engine
        self.graph = graph
        self.whole_graph = engine.graph if whole is None else whole

    def __getattr__(self, item):
        return getattr(self._engine, item)

    def stats(self):
        from analytics import disruption
        return disruption.network_stats(self.graph)


@app.get("/api/path", tags=["graph"])
def path(source: str, target: str, params: dict = Proj):
    """Shortest path between two entities, with its weakest link.

    The weakest link is the point: a four-hop connection resting on one 0.55
    tower co-location is a very different claim from one where every hop is
    corroborated, and the route alone hides that completely.
    """
    with SESSION.projection(**params) as engine:
        traced = navigation.trace_path(engine.graph, source, target)
        if traced is None:
            raise HTTPException(
                404,
                f"No path between {source!r} and {target!r} in this projection — "
                f"they may be in separate components, or the confidence filter "
                f"may have removed a link.")
        return {
            "source": traced["source"],
            "target": traced["target"],
            "path": traced["path"],
            "hops": [list(hop) for hop in traced["hops"]],
            "weakest": list(traced["weakest"]) if traced["weakest"] else None,
            "weakest_confidence": traced["confidence"],
            "weakest_tier": traced["tier"],
        }


# ---------------------------------------------------------------------------
# Entities
# ---------------------------------------------------------------------------

@app.get("/api/entities", tags=["entities"])
def entities():
    """Every entity in the case file, with how it got there."""
    data = SESSION.data
    rows = roster.entity_rows(data.get("cases", []),
                              [tuple(x) for x in data.get("unlinked_people", [])],
                              data.get("ingested_records", []))
    with SESSION.engine() as engine:
        return [{"name": name, "role": role, "source": source,
                 "canonical_name": engine.canonical_name(name)}
                for name, role, source in rows]


@app.get("/api/entities/{name}", tags=["entities"])
def entity(name: str, params: dict = Proj):
    """The inspector: around thirty facts under five headings, and the
    subject's direct links strongest first, every one already derived."""
    with SESSION.projection(**params) as engine:
        data = SESSION.data
        details = subject_facts.person_details(
            name,
            entity_info=roster.entity_info(data.get("cases", []),
                                           data.get("ingested_records", [])),
            cases=data.get("cases", []),
            person_details_extra=data.get("person_details_extra", {}),
            graph=engine.graph,
            network_analysis=engine.network_analysis,
        )
        rows = subject_facts.profile_rows(
            name, engine=engine, graph=engine.graph,
            network_analysis=engine.network_analysis, details=details)
        return {
            "name": name,
            "canonical_name": engine.canonical_name(name),
            "entity": serialise.entity_payload(engine.entity_for(name)),
            "details": details,
            "rows": [{"kind": r[0], "title": r[1]} if r[0] == "section"
                     else {"kind": "row", "label": r[1], "value": r[2], "mono": r[3]}
                     for r in rows],
            "associates": subject_facts.associate_rows(engine.graph, name),
        }


@app.get("/api/entities/{name}/dossier", tags=["entities"])
def dossier(name: str, params: dict = Proj):
    """Everything on file for one subject: calls, transactions, co-locations,
    the assertion ledger and the anomaly findings.

    Every section is present even when empty. Absence of evidence is reported,
    not omitted. On an investigative document a missing section cannot be told
    apart from a search nobody ran.
    """
    with SESSION.projection(**params) as engine:
        data = SESSION.data
        gathered = subject_facts.person_dossier(
            name, engine=engine,
            ingested_records=data.get("ingested_records", []),
            anomalies=_anomalies(engine))
        details = subject_facts.person_details(
            name,
            entity_info=roster.entity_info(data.get("cases", []),
                                           data.get("ingested_records", [])),
            cases=data.get("cases", []),
            person_details_extra=data.get("person_details_extra", {}),
            graph=engine.graph,
            network_analysis=engine.network_analysis,
        )
        return serialise.dossier_payload(
            gathered,
            associates=subject_facts.associate_rows(engine.graph, name),
            evidence=subject_facts.evidence_rows(gathered, engine=engine),
            details=details,
        )


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------

@app.get("/api/analytics/disruption", tags=["analytics"])
def disruption(params: dict = Proj):
    """Borgatti's Key Player Problem: which arrests actually break the network.

    The best *set* is not the top-k individuals: the second-most-central
    person often sits on the same paths as the first, so each step
    reports what that specific arrest bought on top of the ones before it.
    """
    with SESSION.projection(**params) as engine:
        return engine.disruption or {}


@app.get("/api/analytics/roles", tags=["analytics"])
def roles(params: dict = Proj):
    """Role classification and the covert ratio.

    Per Morselli's efficiency/security trade-off, a criminal leader suppresses
    their own degree because every contact is an arrest risk, so raw degree
    centrality systematically understates leadership. `covert_ratio`, the
    betweenness percentile minus the degree percentile, surfaces the
    low-visibility brokers that a hub-ranked list misses.
    """
    with SESSION.projection(**params) as engine:
        return engine.role_map


@app.get("/api/analytics/leads", tags=["analytics"])
def leads(params: dict = Proj):
    """Link prediction over non-adjacent pairs (Adamic-Adar, Jaccard).

    Explicitly hypotheses. They are overlaid on the graph after the analytics
    run and never fed back into centrality or the next round of prediction.
    The tool must not start treating its own guesses as evidence.
    """
    with SESSION.projection(**params) as engine:
        return engine.leads


@app.get("/api/analytics/linkage", tags=["analytics"])
def linkage(params: dict = Proj):
    """Behavioural crime linkage: cases matched on offence sections, station
    and timing. Reports only pairs with **no person in common**, since pairs
    sharing an accused are already linked by evidence."""
    with SESSION.projection(**params) as engine:
        return engine.case_links


@app.get("/api/analytics/timeline", tags=["analytics"])
def timeline(params: dict = Proj):
    """Cumulative year slices: everything known by the end of year Y, because
    an investigation's knowledge accumulates, plus succession detection.

    The slices carry each year's shape, not each year's graph; fetch one year's
    network from `/api/analytics/timeline/{year}` when a client shows it.
    """
    with SESSION.projection(**params) as engine:
        return {
            "slices": serialise.timeline_payload(engine.timeline),
            "growth": temporal.growth_summary(engine.timeline),
            "succession": engine.succession,
        }


@app.get("/api/analytics/timeline/{year}", tags=["analytics"])
def timeline_year(year: int, params: dict = Proj,
                  layout: str = Query("organic", pattern=LAYOUT_PATTERN)):
    """The network as it stood at the end of one year.

    Cumulative, not a single year's activity: an investigation's knowledge
    accumulates, and "what did we know by the end of 2019" is the question an
    analyst actually has.
    """
    with SESSION.projection(**params) as engine:
        match = next((s for s in engine.timeline if s["year"] == year), None)
        if match is None:
            years = [s["year"] for s in engine.timeline]
            raise HTTPException(404, f"no slice for {year}; have {years}")
        payload = serialise.graph_payload(
            _WithGraph(engine, match["graph"], whole=match["graph"]),
            layout=layout, photos=_photos_on_file())
        payload["year"] = year
        return payload


@app.get("/api/analytics/movement", tags=["analytics"])
def movement(params: dict = Proj):
    """Tower-dump co-location.

    Only the caller is located: a CDR's serving-cell field identifies the tower
    that handled the subscriber whose records were pulled, and pinging both
    sides fabricates meetings between people who were never in the same city.
    `notable` drops any pair that already has a call, transaction or shared
    case. Those are the phone corroborating itself, not hidden contact.
    """
    with SESSION.projection(**params) as engine:
        return {
            "pings": engine.location_pings,
            "colocations": engine.colocations,
            "notable": engine.notable_colocations,
        }


@app.get("/api/analytics/patterns", tags=["analytics"])
def patterns(params: dict = Proj):
    """Suspicious Patterns: frequency spikes, financial outliers, and the
    ranked action list that combines them with the engine's structural
    findings. Each item states the metric it rests on, not a bare flag."""
    with SESSION.projection(**params) as engine:
        return _anomalies(engine)


# ---------------------------------------------------------------------------
# Evidence and resolution
# ---------------------------------------------------------------------------

@app.get("/api/evidence", tags=["evidence"])
def evidence(u: str, v: str):
    """The assertion ledger behind one link: every claim, its source, the
    method it was obtained by, and the confidence that follows.

    Confidence combines **max within a source, noisy-OR across sources**. A
    thousand calls in one CSV is still one source saying one thing, but two
    mediocre independent sources should beat one good one.
    """
    with SESSION.engine() as engine:
        summary = engine.evidence_for_pair(u, v)
        if summary is None or not summary["assertions"]:
            raise HTTPException(404, f"no evidence on file linking {u!r} and {v!r}")
        return serialise.pair_payload(summary)


@app.get("/api/resolution/candidates", tags=["resolution"])
def candidates():
    """The identity-resolution review queue.

    Scored by Fellegi-Sunter probabilistic record linkage: each comparable
    field contributes log2(m/u) on agreement, a missing field contributes
    nothing rather than counting against the match, and the total is in bits
    against a 1:100 prior. **Nothing merges automatically**: this is a queue
    for an analyst, and every decision is reversible.
    """
    with SESSION.engine() as engine:
        return [serialise.candidate_payload(c) for c in engine.merge_candidates]


class MergeDecision(BaseModel):
    id_a: str
    id_b: str
    decision: str = Field(pattern="^(accepted|rejected)$")


@app.post("/api/resolution/decide", tags=["resolution"])
def decide(body: MergeDecision):
    """Accept or reject a merge proposal.

    Recorded as a *decision*, never by rewriting the underlying records, which
    is what makes it reversible: undoing one deletes a decision rather than
    repairing mangled data.
    """
    with SESSION.engine() as engine:
        match = next((c for c in engine.merge_candidates
                      if {c.id_a, c.id_b} == {body.id_a, body.id_b}), None)
        if match is None:
            raise HTTPException(404, "no such merge candidate in the current queue")
        with SESSION.mutate() as data:
            if body.decision == "accepted":
                engine.accept_merge(match)
            else:
                engine.reject_merge(match)
            data["decisions"] = engine.decisions
    with SESSION.engine() as engine:
        return {"ok": True, "data_version": SESSION.data_version,
                "remaining_candidates": len(engine.merge_candidates)}


class Verification(BaseModel):
    u: str
    v: str
    state: str = Field(pattern="^(confirmed|rejected|unverified)$")


@app.post("/api/links/verify", tags=["evidence"])
def verify(body: Verification):
    """Record an analyst's verdict on a link. Analyst assertion outranks every
    automated method, so a confirmed link reads at confidence 1.0."""
    with SESSION.engine() as engine:
        with SESSION.mutate() as data:
            engine.set_verification(body.u, body.v, body.state)
            data["decisions"] = engine.decisions
    return {"ok": True, "data_version": SESSION.data_version}


@app.get("/api/evidence/links", tags=["evidence"])
def evidence_links(params: dict = Proj):
    """Every link in the projection, strongest first, with its status and the
    sources behind it: the Evidence Ledger table."""
    with SESSION.projection(**params) as engine:
        ledger = engine.model.ledger if engine.model is not None else None
        return casefile.link_rows(engine.graph, ledger)


class Link(BaseModel):
    u: str
    v: str
    relation: str = "associate"
    # A confirmed lead refuses a link the analyst has already drawn; Link
    # Mode, like the desktop's, does not.
    unique: bool = False


@app.post("/api/links", tags=["evidence"])
def add_link(body: Link):
    """Assert a link: Link Mode, or a predicted link confirmed.

    Written to `manual_links`, a raw source, and re-derived like any other: it
    enters the ledger as an analyst assertion at confidence 1.00, which is
    evidence the analyst created and is labelled as such.
    """
    u, v = body.u.strip(), body.v.strip()
    relation = body.relation.strip() or "associate"
    if not u or not v or u == v:
        raise HTTPException(422, "A link needs two different entities.")
    with SESSION.mutate() as data:
        with SESSION.engine() as engine:
            store = engine.model.store if engine.model is not None else None
            unknown = [n for n in (u, v) if store is None or not store.has_name(n)]
        if unknown:
            # A link to a name nobody has recorded would create that person.
            raise HTTPException(404, f"{unknown[0]!r} is not an entity on file.")
        links = data.setdefault("manual_links", [])
        if body.unique and roster.link_exists(links, u, v):
            raise HTTPException(409, "That link already exists.")
        links.append([u, v, relation])
    return {"ok": True, "data_version": SESSION.data_version}


class UndoMerge(BaseModel):
    name: str


@app.get("/api/resolution/resolved", tags=["resolution"])
def resolved():
    """Identities already merged from several records, with the identifiers
    that justified it."""
    with SESSION.engine() as engine:
        return casefile.resolved_identities(engine)


@app.post("/api/resolution/undo", tags=["resolution"])
def undo_merge(body: UndoMerge):
    """Undo every accepted merge behind one identity.

    Deletes decisions and re-derives; the mention-level records were never
    changed, so what comes back is the case file as it was before the merge.
    """
    with SESSION.mutate() as data:
        with SESSION.engine() as engine:
            if not engine.undo_merge(body.name):
                raise HTTPException(404, f"{body.name!r} is not a resolved identity.")
            data["decisions"] = engine.decisions
    return {"ok": True, "data_version": SESSION.data_version}


# ---------------------------------------------------------------------------
# The case file as a whole
# ---------------------------------------------------------------------------

@app.get("/api/nodes", tags=["graph"])
def nodes(params: dict = Proj):
    """Every entity in the projection with its type, role and degree: what the
    navigator's type tree and the entity tables need, without a layout."""
    photos = _photos_on_file()
    with SESSION.projection(**params) as engine:
        graph, analysis_ = engine.graph, engine.network_analysis or {}
        if graph is None:
            return []
        return [{
            "name": name,
            "node_type": graph.nodes[name].get("node_type", "person"),
            "role": (analysis_.get(name) or {}).get("role"),
            "degree": graph.degree(name),
            "has_photo": name in photos,
            "photo_version": photos.get(name),
        } for name in sorted(graph.nodes())]


@app.get("/api/analytics/overview", tags=["analytics"])
def overview_facts(params: dict = Proj):
    """The Overview tab: five key figures and four findings, worded once."""
    with SESSION.projection(**params) as engine:
        return casefile.overview(engine)


@app.get("/api/analytics/disruption/summary", tags=["analytics"])
def disruption_summary(params: dict = Proj):
    """The Disruption tab's headline sentence."""
    with SESSION.projection(**params) as engine:
        return {"text": casefile.disruption_summary(engine.disruption)}


@app.get("/api/analytics/bridges", tags=["analytics"])
def bridges(params: dict = Proj):
    """Structural bridges: entities whose removal splits the network."""
    with SESSION.projection(**params) as engine:
        return casefile.bridges(engine.graph, engine.network_analysis)


@app.get("/api/report", tags=["analytics"])
def report(params: dict = Proj):
    """The printable Case Intelligence Report.

    Lines arrive as `[text, bold]` runs rather than markup: names in them come
    from case files, CSVs and model output, and must reach the page as text.
    """
    with SESSION.projection(**params) as engine:
        return casefile.report(engine, SESSION.data.get("cases", []))


# ---------------------------------------------------------------------------
# Sources
# ---------------------------------------------------------------------------

@app.get("/api/cases", tags=["sources"])
def cases():
    return SESSION.data.get("cases", [])


def _find_case(data, fir):
    return next((c for c in data.get("cases", []) if c.get("fir_number") == fir), None)


def _source_document(case):
    """The stored FIR document behind a case, if it is still on disk."""
    return _inside(persistence.SOURCES_DIR, (case or {}).get("source_document"))


@app.get("/api/cases/detail", tags=["sources"])
def case_detail(fir: str, params: dict = Proj):
    """Case Detail: the FIR's fields and the people it names, with what the
    network analysis says about each."""
    with SESSION.projection(**params) as engine:
        data = SESSION.data
        case = _find_case(data, fir)
        if case is None:
            raise HTTPException(404, f"no case FIR {fir} on file")
        return {
            "case": case,
            "fields": [{"label": label, "value": value, "mono": mono}
                       for label, value, mono in casefile.case_fields(case)],
            "people": casefile.case_people(
                case, engine=engine, graph=engine.graph,
                network_analysis=engine.network_analysis,
                entity_info=roster.entity_info(data.get("cases", []),
                                               data.get("ingested_records", []))),
            "has_source": _source_document(case) is not None,
        }


@app.get("/api/cases/source", tags=["sources"])
def case_source(fir: str):
    """The scanned FIR a case was extracted from."""
    path = _source_document(_find_case(SESSION.data, fir))
    if path is None:
        raise HTTPException(
            404, "This case has no source document on file — either it was created "
                 "manually, or the saved copy is missing.")
    return FileResponse(path, content_disposition_type="inline",
                        filename=os.path.basename(path),
                        headers={"X-Content-Type-Options": "nosniff"})


class CasePerson(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str
    relation: str = "Unknown"


class Complainant(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str = ""
    address: str = ""


class CaseRecord(BaseModel):
    """A case as `CaseDialog.get_data()` shapes it. Extra keys are kept."""
    model_config = ConfigDict(extra="allow")
    fir_number: str = Field(min_length=1)
    district: str = ""
    police_station: str = ""
    year: str = ""
    sections_of_law: list[str] = Field(default_factory=list)
    complainant: Complainant = Field(default_factory=Complainant)
    accused: list[CasePerson] = Field(default_factory=list)
    victims: list[CasePerson] = Field(default_factory=list)


class CaseBody(BaseModel):
    case: CaseRecord
    # Editing: the FIR number the case was opened under. The number itself can
    # be corrected, which is why the case is found by this and not by the new one.
    original_fir: str | None = None
    # A new case: refuse a number already on file rather than replacing it.
    create: bool = False
    # An FIR document uploaded to /api/ai/extract, to keep beside the case.
    source_token: str | None = None


# Documents uploaded for extraction, held until the reviewed case is saved.
# Bounded, because an analyst who extracts and then cancels leaves one behind.
_PENDING_SOURCES = OrderedDict()
_PENDING_LIMIT = 8


def _stash_upload(data, ext):
    token = secrets.token_urlsafe(16)
    _PENDING_SOURCES[token] = (data, ext)
    while len(_PENDING_SOURCES) > _PENDING_LIMIT:
        _PENDING_SOURCES.popitem(last=False)
    return token


def _write_atomic(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


@app.post("/api/cases", tags=["sources"])
def add_case(body: CaseBody):
    """Create, replace or edit a case, keyed on its FIR number.

    A case keeps its place in the file when it is replaced: the navigator
    lists cases in file order, and an edit should not move one to the bottom.
    """
    record = body.case.model_dump()
    fir = record["fir_number"] = record["fir_number"].strip()
    if not fir:
        raise HTTPException(422, "FIR Number is required.")
    warning = None
    with SESSION.mutate() as data:
        cases_ = data.setdefault("cases", [])
        index = {c.get("fir_number"): i for i, c in enumerate(cases_)}
        if body.original_fir is not None:
            if body.original_fir not in index:
                raise HTTPException(404, f"no case FIR {body.original_fir} on file")
            if fir != body.original_fir and fir in index:
                raise HTTPException(409, f"FIR {fir} already exists.")
            position = index[body.original_fir]
            # The form has no field for it, so an edit would otherwise detach
            # the case from its scanned document.
            old = cases_[position]
            if "source_document" in old and "source_document" not in record:
                record["source_document"] = old["source_document"]
        elif body.create and fir in index:
            raise HTTPException(409, f"FIR {fir} already exists.")
        else:
            position = index.get(fir)

        if body.source_token:
            pending = _PENDING_SOURCES.pop(body.source_token, None)
            if pending is None:
                warning = "The uploaded document had expired, so no copy of it was kept."
            else:
                blob, ext = pending
                name = f"{persistence._slugify(fir)}{ext}"
                try:
                    _write_atomic(os.path.join(persistence.SOURCES_DIR, name), blob)
                    record["source_document"] = f"sources/{name}"
                except OSError as exc:
                    # Not fatal: the case still saves, without a document.
                    warning = f"Case saved, but a copy of the source document could not be kept: {exc}"

        if position is None:
            cases_.append(record)
        else:
            cases_[position] = record
    return {"ok": True, "data_version": SESSION.data_version, "fir": fir, "warning": warning}


class NewPerson(BaseModel):
    name: str
    role: str = Field("Accused", pattern="^(Accused|Victim)$")
    fir: str | None = None
    address: str = ""
    phone: str = ""
    aliases: str = ""
    notes: str = ""


@app.post("/api/people", tags=["sources"])
def add_person(body: NewPerson):
    """Add a person no source has named, into a case or standing alone."""
    person = body.model_dump()
    person["name"] = person["name"].strip()
    person["fir"] = (person["fir"] or "").strip() or None
    for key in ("address", "phone", "aliases", "notes"):
        person[key] = person[key].strip()
    if not person["name"]:
        raise HTTPException(422, "Name is required.")
    with SESSION.mutate() as data:
        # The desktop checks against the graph it is showing; the unfiltered
        # projection is the one that holds everybody.
        with SESSION.projection() as engine:
            taken = roster.name_taken(
                person["name"],
                entity_info=roster.entity_info(data.get("cases", []),
                                               data.get("ingested_records", [])),
                graph=engine.graph)
        if taken:
            raise HTTPException(409, f"{person['name']} already exists in the network.")
        raw = {"cases": data.setdefault("cases", []),
               "unlinked_people": data.setdefault("unlinked_people", []),
               "person_details_extra": data.setdefault("person_details_extra", {})}
        if not roster.add_person(raw, person):
            raise HTTPException(404, f"no case FIR {person['fir']} on file")
    return {"ok": True, "data_version": SESSION.data_version}


@app.get("/api/sources", tags=["sources"])
def sources():
    """Ingested records, without their events: the list, not the contents."""
    return [{"source_file": r.get("source_file"),
             "source_type": r.get("source_type"),
             "entities": len(r.get("entities", [])),
             "events": len(r.get("events", []))}
            for r in SESSION.data.get("ingested_records", [])]


@app.get("/api/sources/types", tags=["sources"])
def source_types():
    """What can be imported, from `ingestion.SOURCE_TYPES`."""
    return [{"key": key, "label": meta["label"], "kind": meta["kind"]}
            for key, meta in ingestion.SOURCE_TYPES.items()]


def _source_type(key, kind):
    meta = ingestion.SOURCE_TYPES.get(key)
    if meta is None or meta["kind"] != kind:
        raise HTTPException(422, f"{key!r} is not a {kind} source type")
    return meta


@app.post("/api/sources/preview/file", tags=["sources"])
def preview_file(source_type: str, filename: str,
                 data: bytes = Body(..., media_type="application/octet-stream")):
    """Run a file adapter over an upload and return the record it produced.

    Nothing is added: the record comes back to be shown and confirmed, and is
    committed through `POST /api/sources`, the same review-before-it-lands
    step as the desktop dialog.
    """
    meta = _source_type(source_type, "file")
    name, _ext = _upload_name(filename, {".csv"})
    _check_size(data)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, name)
        with open(path, "wb") as f:
            f.write(data)
        try:
            return meta["adapter"](path)
        except (RuntimeError, ValueError, OSError, UnicodeDecodeError) as exc:
            raise HTTPException(422, ai_providers.mask(str(exc)))


class TextSource(BaseModel):
    source_type: str = "unstructured_text"
    text: str


@app.post("/api/sources/preview/text", tags=["sources"])
def preview_text(body: TextSource):
    """Extract entities and relationships from pasted text with the model."""
    meta = _source_type(body.source_type, "text")
    if not body.text.strip():
        raise HTTPException(422, "Enter some text first.")
    try:
        return meta["adapter"](body.text, source_label="Pasted text")
    except json.JSONDecodeError as exc:
        raise HTTPException(502, f"Could not parse the model's response as JSON: {exc}")
    except RuntimeError as exc:
        raise HTTPException(503, ai_providers.mask(str(exc)))
    except ValueError as exc:
        raise HTTPException(422, ai_providers.mask(str(exc)))


class SourceBody(BaseModel):
    record: dict


@app.post("/api/sources", tags=["sources"])
def add_source(body: SourceBody):
    """Add one normalised source record.

    The shape is `ingestion.py`'s common one: entities plus **events**, not a
    collapsed edge list. Keeping the per-event history is what lets the anomaly
    detectors work on timestamps; the graph keeps one collapsed edge per pair
    for display only.
    """
    record = body.record
    if not record.get("source_file") or not record.get("source_type"):
        raise HTTPException(422, "a source record needs source_file and source_type")
    if not isinstance(record.get("entities", []), list) or \
            not isinstance(record.get("events", []), list):
        raise HTTPException(422, "a source record's entities and events must be lists")
    record.setdefault("entities", [])
    record.setdefault("events", [])
    with SESSION.mutate() as data:
        data.setdefault("ingested_records", []).append(record)
    return {"ok": True, "data_version": SESSION.data_version,
            "entities": len(record["entities"]), "events": len(record["events"])}


@app.post("/api/photos/{name}", tags=["graph"])
def set_photo(name: str, filename: str,
              data: bytes = Body(..., media_type="application/octet-stream")):
    """Attach a photograph to an entity.

    Stored beside the desktop's, in `data/photos/`, and indexed in
    `photos.json` rather than `cases.json`: a photo is keyed by person, not by
    case, and rewriting the case file for one is a risk with no benefit.
    """
    _name, ext = _upload_name(filename, set(PHOTO_TYPES))
    _check_size(data)
    if not data.startswith(PHOTO_TYPES[ext]) or (ext == ".webp" and data[8:12] != b"WEBP"):
        raise HTTPException(422, f"That file is not a {ext[1:].upper()} image.")
    with SESSION.engine() as engine:
        known = engine.model is not None and engine.model.store.has_name(name)
    if not known:
        raise HTTPException(404, f"{name!r} is not an entity on file.")
    filename_ = f"{persistence._slugify(name)}{ext}"
    _write_atomic(os.path.join(persistence.PHOTOS_DIR, filename_), data)
    photos = persistence.load_photos()
    photos[name] = f"photos/{filename_}"
    persistence.save_photos(photos)
    return {"ok": True, "photo_version": _photos_on_file().get(name)}


# ---------------------------------------------------------------------------
# AI
# ---------------------------------------------------------------------------

def _ai_status():
    return dict(ai_providers.active(), status_text=ai_providers.status_text())


@app.get("/api/ai/status", tags=["ai"])
def ai_status():
    """Which provider and model are configured. Never the key.

    The key is held in process memory for the session and written nowhere, so
    it cannot leak through a backup, a screenshot of `data/`, or the archive
    this project is submitted as.
    """
    return _ai_status()


@app.get("/api/ai/providers", tags=["ai"])
def ai_provider_list():
    """Every provider the settings form offers, with its caveats."""
    out = []
    for key in ai_providers.PROVIDER_ORDER:
        spec = ai_providers.PROVIDERS[key]
        env_value, env_name = ai_providers.env_key_for(key)
        out.append({
            "key": key, "label": spec.label, "models": list(spec.models),
            "default_model": spec.default_model, "base_url": spec.base_url,
            "notes": spec.notes, "key_url": spec.key_url,
            "supports_pdf": spec.supports_pdf, "supports_images": spec.supports_images,
            "env_var": spec.env_vars[0] if spec.env_vars else "",
            "env_present": bool(env_value), "env_name": env_name,
        })
    return out


class AiSettings(BaseModel):
    provider: str
    model: str = ""
    # Sent once, to be held in this process's memory. Omitted or empty means
    # "use the environment's key", exactly as on the desktop.
    api_key: str | None = None
    base_url: str | None = None


def _apply_ai(body):
    try:
        ai_providers.set_credentials(body.provider, body.model,
                                     api_key=body.api_key, base_url=body.base_url)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.post("/api/ai/settings", tags=["ai"])
def ai_settings(body: AiSettings):
    """Use this provider, model and key for the rest of the session.

    Provider and model are remembered; the key is not. Note what "session"
    means here: the server process, shared by everyone who can reach it.
    """
    _apply_ai(body)
    ai_providers.save_preferences()
    return _ai_status()


@app.post("/api/ai/test", tags=["ai"])
def ai_test(body: AiSettings):
    """Apply the form's settings and make one real round trip."""
    _apply_ai(body)
    try:
        return {"ok": True, "message": ai_providers.test_connection(), "status": _ai_status()}
    except Exception as exc:  # the vendor's own message, masked
        return {"ok": False, "message": ai_providers.mask(str(exc)), "status": _ai_status()}


@app.post("/api/ai/forget", tags=["ai"])
def ai_forget():
    """Drop the key from memory without changing the provider."""
    ai_providers.clear_key()
    return _ai_status()


class Question(BaseModel):
    question: str


@app.post("/api/ai/ask", tags=["ai"])
def ask(body: Question, params: dict = Proj):
    """Answer a question strictly from the evidence base.

    The context is the serialised ledger (entities, links with their sources,
    disruption results) and the prompt instructs the model to cite the FIR or
    file behind each claim. That is only possible because links carry
    provenance: the retrieval base is structured evidence, not free text.
    """
    with SESSION.projection(**params) as engine:
        context = engine.ai_context()
    try:
        return {"answer": ai_assistant.answer_question(body.question, context)}
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(503, ai_providers.mask(str(exc)))


class Subject(BaseModel):
    subject: str


@app.post("/api/ai/brief", tags=["ai"])
def brief(body: Subject, params: dict = Proj):
    """A written briefing on one subject, grounded in the same context."""
    with SESSION.projection(**params) as engine:
        context = engine.ai_context()
    try:
        return {"briefing": ai_assistant.generate_briefing(body.subject, context)}
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(503, ai_providers.mask(str(exc)))


class Pair(BaseModel):
    id_a: str
    id_b: str


@app.post("/api/ai/adjudicate", tags=["ai"])
def adjudicate(body: Pair, params: dict = Proj):
    """A model's second opinion on one merge proposal: advice, never an
    action. The analyst still decides through `/api/resolution/decide`."""
    with SESSION.projection(**params) as engine:
        match = next((c for c in engine.merge_candidates
                      if {c.id_a, c.id_b} == {body.id_a, body.id_b}), None)
        if match is None:
            raise HTTPException(404, "no such merge candidate in the current queue")
        entity_a = engine.model.store.get(match.id_a)
        entity_b = engine.model.store.get(match.id_b)
        context = engine.ai_context()
    try:
        return ai_assistant.adjudicate_merge(match, entity_a, entity_b, context)
    except RuntimeError as exc:
        raise HTTPException(503, ai_providers.mask(str(exc)))


@app.post("/api/ai/extract", tags=["ai"])
def extract(filename: str, data: bytes = Body(..., media_type="application/octet-stream")):
    """Read a scanned FIR with the model and return the case it describes.

    Never saved from here. The case comes back for the analyst to review and
    correct, and the document is held under `source_token` until the reviewed
    case is saved with it. The review step is mandatory, as on the desktop.
    """
    name, ext = _upload_name(filename, set(fir_extraction._MIME_TYPES))
    _check_size(data)
    try:
        ai_providers.require_ready()
    except RuntimeError as exc:
        raise HTTPException(503, ai_providers.mask(str(exc)))
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, name)
        with open(path, "wb") as f:
            f.write(data)
        try:
            case = fir_extraction.extract_case_from_image(path)
        except json.JSONDecodeError as exc:
            raise HTTPException(502, f"Could not parse the model's response as JSON: {exc}")
        except RuntimeError as exc:
            raise HTTPException(503, ai_providers.mask(str(exc)))
        except ValueError as exc:
            raise HTTPException(422, ai_providers.mask(str(exc)))
    if not isinstance(case, dict):
        raise HTTPException(502, "The model did not return a case record.")
    return {"case": case, "source_token": _stash_upload(data, ext)}
