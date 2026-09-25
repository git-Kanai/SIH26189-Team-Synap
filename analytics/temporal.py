"""
Temporal analysis: the network as it was, not just as it is.

Collapsing four years of cases into one static picture hides how the structure
moved: who appeared after whom, which connections formed around which
incident, and who inherited a role when someone stopped appearing.

Slices are CUMULATIVE ("everything known by the end of year Y") rather than
per-period, because an investigation's knowledge accumulates: a link evidenced
in 2018 does not stop being true in 2019. Undated assertions are present in
every slice, since "date unknown" is not the same as "has not happened yet".

Succession detection is deliberately conservative. It reports a candidate only
when someone leaves the picture, someone else's brokerage rises in the very
next slice, and the two shared contacts. That is correlation with a plausible
mechanism, flagged as a pattern to check rather than a conclusion.
"""

import re

SUCCESSION_MIN_RISE = 0.05
SUCCESSION_MIN_SHARED = 1


def year_of(timestamp):
    if not timestamp:
        return None
    match = re.search(r"(19|20)\d{2}", str(timestamp))
    return int(match.group(0)) if match else None


def available_years(ledger):
    years = set()
    for assertion in ledger.all():
        year = year_of(assertion.timestamp)
        if year:
            years.add(year)
    return sorted(years)


def graph_at(ledger, year, entity_types=None, isolated_names=None,
             include_hypotheses=False):
    """The cumulative network as known by the end of `year`."""
    import networkx as nx
    from core.assertions import combine_confidence

    entity_types = entity_types or {}
    graph = nx.Graph()
    for name in (isolated_names or []):
        if name:
            graph.add_node(name, node_type=entity_types.get(name, "person"))

    for (u, v) in ledger.pairs():
        assertions = []
        for assertion in ledger.for_pair(u, v):
            if assertion.verification == "rejected":
                continue
            if assertion.is_hypothesis and not include_hypotheses:
                continue
            stamp = year_of(assertion.timestamp)
            if stamp is None or stamp <= year:
                assertions.append(assertion)
        if not assertions:
            continue

        strongest = max(assertions, key=lambda a: a.effective_confidence())
        for name in (u, v):
            if name not in graph:
                graph.add_node(name, node_type=entity_types.get(name, "person"))
        graph.add_edge(
            u, v,
            relation=strongest.predicate,
            source=strongest.source_ref,
            confidence=combine_confidence(assertions),
            source_count=len({a.source_key for a in assertions}),
            event_count=len(assertions),
            tier=ledger.tier_for_pair(u, v),
            method=strongest.method,
            verification="unverified",
        )
    return graph


def build_timeline(ledger, entity_types=None, isolated_names=None):
    """One cumulative snapshot per year with activity, as
    [{year, graph, stats}]."""
    from analytics.disruption import network_stats

    years = available_years(ledger)
    timeline = []
    for year in years:
        graph = graph_at(ledger, year, entity_types, isolated_names)
        timeline.append({
            "year": year,
            "graph": graph,
            "stats": network_stats(graph),
        })
    return timeline


def growth_summary(timeline):
    rows = []
    previous = None
    for slice_ in timeline:
        stats = slice_["stats"]
        new_nodes = stats["nodes"] - (previous["stats"]["nodes"] if previous else 0)
        new_edges = stats["edges"] - (previous["stats"]["edges"] if previous else 0)
        rows.append({
            "year": slice_["year"],
            "nodes": stats["nodes"],
            "edges": stats["edges"],
            "new_nodes": new_nodes,
            "new_edges": new_edges,
            "components": stats["components"],
            "largest_component": stats["largest_component"],
        })
        previous = slice_
    return rows


def detect_succession(timeline):
    """Candidates for 'X stepped into Y's role'.

    Looks for a broker who stops appearing between consecutive snapshots while
    another person's brokerage rises in the same step and the two shared
    contacts. Reported as a pattern to verify, never as a finding.
    """
    import networkx as nx

    events = []
    for idx in range(1, len(timeline)):
        before, after = timeline[idx - 1], timeline[idx]
        g_before, g_after = before["graph"], after["graph"]
        if g_before.number_of_nodes() == 0 or g_after.number_of_nodes() == 0:
            continue

        bc_before = nx.betweenness_centrality(g_before)
        bc_after = nx.betweenness_centrality(g_after)

        departed = [
            n for n in g_before.nodes()
            if n not in g_after or g_after.degree(n) == 0
        ]
        departed = [n for n in departed if bc_before.get(n, 0) > 0]

        risers = []
        for node in g_after.nodes():
            rise = bc_after.get(node, 0.0) - bc_before.get(node, 0.0)
            if rise >= SUCCESSION_MIN_RISE:
                risers.append((node, rise))
        risers.sort(key=lambda item: -item[1])

        for gone in departed:
            gone_contacts = set(g_before.neighbors(gone))
            for riser, rise in risers:
                if riser == gone:
                    continue
                shared = gone_contacts & set(g_after.neighbors(riser))
                if len(shared) < SUCCESSION_MIN_SHARED:
                    continue
                events.append({
                    "year": after["year"],
                    "departed": gone,
                    "successor": riser,
                    "betweenness_before": round(bc_before.get(gone, 0.0), 4),
                    "successor_rise": round(rise, 4),
                    "inherited_contacts": sorted(shared),
                    "summary": (
                        f"{gone} drops out of the picture in {after['year']}; "
                        f"{riser}'s brokerage rises by {rise:.3f} and they pick up "
                        f"{len(shared)} of {gone}'s contacts "
                        f"({', '.join(sorted(shared)[:3])})."
                    ),
                })

    events.sort(key=lambda e: -e["successor_rise"])
    return events


def to_recommendations(succession_events, max_items=3):
    items = []
    for event in succession_events[:max_items]:
        items.append({
            "priority": "Medium",
            "score": event["successor_rise"],
            "entity": event["successor"],
            "title": f"Possible role succession: {event['successor']} after {event['departed']}",
            "justification": event["summary"],
            "action": (
                f"Check whether {event['departed']} was arrested, died or absconded around "
                f"{event['year']}, and whether {event['successor']} took over their function. "
                f"Re-interview the inherited contacts."
            ),
        })
    return items
