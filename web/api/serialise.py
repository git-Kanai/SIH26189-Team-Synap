"""
Engine objects to JSON, and nothing more.

Every function here is a pure translation: a networkx graph, a dataclass, a set
of tuples, into shapes `json.dumps` accepts. **No function in this module
decides anything.** If a value needs rounding, banding, ranking or a threshold
applied, that belongs in `core/` where the desktop can see it too. A rule
computed on the way out of the API is a rule the desktop does not have, and
then the two front ends disagree about the same case file.

The one judgement call that *is* made here: the graph payload carries each
node's role and centrality alongside its edges. That is denormalisation, not
derivation: the canvas needs a node's classified role to draw its subtitle,
and a round trip per card to fetch it would be absurd. The numbers are the
engine's own, unmodified.
"""

import graph_layouts


def assertion_payload(assertion):
    """One claim, with the provenance that makes it a claim rather than a fact."""
    data = assertion.to_dict()
    # Properties, not fields, so to_dict() does not carry them, and they are
    # exactly what a reader needs to interpret the row.
    data["method_label"] = assertion.method_label
    data["source_key"] = assertion.source_key
    data["effective_confidence"] = assertion.effective_confidence()
    data["is_hypothesis"] = assertion.is_hypothesis
    return data


def entity_payload(entity):
    if entity is None:
        return None
    return entity.to_dict()


def candidate_payload(candidate):
    """A merge proposal. `strength` is a property of the dataclass, derived
    from the score in bits against the Fellegi-Sunter thresholds."""
    return {
        "id_a": candidate.id_a,
        "id_b": candidate.id_b,
        "name_a": candidate.name_a,
        "name_b": candidate.name_b,
        "score": candidate.score,
        "probability": candidate.probability,
        "strength": candidate.strength,
        "reasons": list(candidate.reasons),
    }


def graph_payload(engine, layout="organic", known=None, center=None, photos=None):
    """The projected graph plus layout coordinates.

    Coordinates are computed server-side and shipped, per the architecture's
    one rule: every algorithm stays in Python. `hierarchy` in particular ranks
    rows by brokerage rather than degree, which is `analytics/roles.py`'s
    argument drawn; reimplementing its barycentre sweeps in TypeScript would
    put that argument in two places.

    Layout space is the normalised ~[-1, 1] that `spring_layout` produces, with
    **y pointing up, the maths convention**. The renderer negates it. That is
    the desktop's convention too (`refresh_graph_view` negates on the way into
    the scene), and two layouts once shipped upside down for getting it wrong,
    putting the gatekeepers along the bottom edge, the exact inversion the
    hierarchy layout exists to argue against.
    """
    graph = engine.graph
    if graph is None:
        return {"nodes": [], "edges": [], "layout": layout, "stats": {}}

    positions = graph_layouts.compute(
        layout, graph, network_analysis=engine.network_analysis,
        known=known, center=center)
    # An arrangement the analyst has touched survives a projection change under
    # every layout, not only organic. `compute` feeds `known` to spring_layout
    # as `fixed=`, which is how the desktop pins cards, but the other four
    # layouts derive their coordinates and ignore it, so moving the confidence
    # slider would throw away a hand-arranged board. The client clears its
    # pinned positions whenever the analyst asks for a new arrangement (a
    # layout change, exploring, clearing the explore), so a non-empty `known`
    # always means "keep what is on screen where it is".
    for name, point in (known or {}).items():
        if name in positions:
            positions[name] = point

    analysis = engine.network_analysis or {}
    # name -> version of the stored photo; a version changes when a photo is
    # replaced, which is what lets a browser cache the image and still notice.
    photos = photos or {}
    # Degree is a position in the whole network, like centrality. An ego view
    # draws a slice but must not shrink "7 links" to the three on screen.
    whole = getattr(engine, "whole_graph", None)
    whole = graph if whole is None else whole
    nodes = []
    for name in graph.nodes():
        attrs = dict(graph.nodes[name])
        x, y = positions.get(name, (0.0, 0.0))
        node_analysis = analysis.get(name, {})
        nodes.append({
            "name": name,
            "node_type": attrs.get("node_type", "person"),
            "attributes": attrs,
            "degree": whole.degree(name) if name in whole else graph.degree(name),
            "x": round(float(x), 6),
            "y": round(float(y), 6),
            "role": node_analysis.get("role"),
            "betweenness": node_analysis.get("betweenness"),
            "eigenvector": node_analysis.get("eigenvector"),
            "covert_ratio": node_analysis.get("covert_ratio"),
            "community": node_analysis.get("community"),
            "is_bridge": node_analysis.get("is_bridge", False),
            "flags": node_analysis.get("flags", []),
            "merged_names": engine.merged_names(name) or [name],
            # Whether /api/photos/{name} will answer. The card draws initials
            # otherwise, which is the normal case, so the client must not
            # fire a request per card just to learn there is nothing there.
            "has_photo": name in photos,
            "photo_version": photos.get(name),
        })

    edges = []
    for u, v, data in graph.edges(data=True):
        edge = dict(data)
        edge["u"] = u
        edge["v"] = v
        edges.append(edge)

    return {
        "layout": layout,
        "nodes": sorted(nodes, key=lambda n: n["name"]),
        "edges": sorted(edges, key=lambda e: (e["u"], e["v"])),
        "stats": engine.stats(),
    }


def dossier_payload(dossier, associates, evidence, details):
    """The printable subject page as data.

    `notable_pairs` arrives as a set of tuples and becomes a list of pairs;
    everything else is already JSON-shaped except the entity and the raw
    assertions. What is *not* done here is dropping empty sections: absence of
    evidence is reported, not omitted, and a section that silently disappears
    leaves the reader unable to tell whether nothing was found or nobody
    looked. That rule belongs to the document, so the payload always carries
    every key.
    """
    return {
        "subject": dossier["subject"],
        "entity": entity_payload(dossier["entity"]),
        "details": details,
        "role": dossier["role"],
        "calls": dossier["calls"],
        "contacts": dossier["contacts"],
        "transactions": dossier["transactions"],
        "counterparties": dossier["counterparties"],
        "colocations": dossier["colocations"],
        "notable_pairs": sorted(list(pair) for pair in dossier["notable_pairs"]),
        "assertions": [assertion_payload(a) for a in dossier["assertions"]],
        "spikes": dossier["spikes"],
        "outliers": dossier["outliers"],
        "associates": associates,
        "evidence": evidence,
    }


def pair_payload(summary):
    """`ledger.summary_for_pair()` with its assertions serialised."""
    if summary is None:
        return None
    return {
        "pair": list(summary["pair"]),
        "confidence": summary["confidence"],
        "tier": summary["tier"],
        "sources": summary["sources"],
        "assertions": [assertion_payload(a) for a in summary["assertions"]],
    }


def timeline_payload(timeline):
    """Year slices without their graphs.

    Each slice carries a whole networkx `Graph`, the cumulative network as of
    the end of that year, because the desktop's timeline slider swaps the
    canvas to it directly and `detect_succession` compares consecutive ones.
    Over HTTP that would mean every timeline request shipping the entire
    network once per year, and a JSON encoder left to its own devices renders
    it as networkx internals (`_adj`, `__networkx_cache__`), which is both
    enormous and unusable.

    So the list carries the shape of each year and `/api/analytics/timeline/
    {year}` serves the graph for the one year a client is actually showing.
    """
    return [{"year": slice_["year"], "stats": slice_["stats"]}
            for slice_ in timeline or []]


def run_log_payload(run_log):
    """The analysis log: one line per analysis per rebuild, nil results
    included. In memory only: it describes a derivation, and derived state is
    never persisted."""
    return [{"step": step, "detail": detail} for step, detail in run_log]
