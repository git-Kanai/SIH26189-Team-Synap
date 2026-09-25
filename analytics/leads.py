"""
Investigative leads: connections the data implies but does not record.

Two people who share four associates but have no recorded contact are either
genuinely unconnected or connected in a way nothing has evidenced yet. The
second case is what needs surfacing.

Scoring uses Adamic-Adar, which weights each shared associate by the inverse
log of that associate's degree: a shared obscure contact is far more telling
than a shared hub everyone knows. Jaccard is reported alongside it as a plain
neighbourhood-overlap figure.

Output is hypothesis, never fact. Leads enter the ledger (if at all) with
method "inference" and the lowest confidence tier, and the graph draws them as
dotted lines, so a predicted link cannot be mistaken for an evidenced one.
"""

MIN_COMMON_NEIGHBOURS = 2


def predict_links(graph, min_common=MIN_COMMON_NEIGHBOURS, limit=25):
    """Ranked candidate links between people not currently connected."""
    if graph is None or graph.number_of_nodes() < 3:
        return []
    import networkx as nx

    nodes = list(graph.nodes())
    results = []
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            u, v = nodes[i], nodes[j]
            if graph.has_edge(u, v):
                continue
            common = sorted(nx.common_neighbors(graph, u, v))
            if len(common) < min_common:
                continue

            adamic = 0.0
            import math
            for w in common:
                degree = graph.degree(w)
                if degree > 1:
                    adamic += 1.0 / math.log(degree)

            union_size = len(set(graph.neighbors(u)) | set(graph.neighbors(v)))
            jaccard = len(common) / union_size if union_size else 0.0

            results.append({
                "u": u,
                "v": v,
                "common_neighbors": common,
                "common_count": len(common),
                "adamic_adar": round(adamic, 4),
                "jaccard": round(jaccard, 4),
            })

    results.sort(key=lambda r: (-r["adamic_adar"], -r["common_count"]))
    return results[:limit]


def lead_confidence(lead):
    """Maps a lead's strength onto the ledger's inference confidence band.
    Capped well below any evidenced tier, since even a strong lead remains
    unevidenced."""
    base = min(0.45, 0.15 + 0.06 * lead["common_count"] + 0.05 * lead["adamic_adar"])
    return round(base, 3)


def describe_lead(lead):
    shared = ", ".join(lead["common_neighbors"][:4])
    if lead["common_count"] > 4:
        shared += f" (+{lead['common_count'] - 4} more)"
    return (
        f"{lead['u']} and {lead['v']} have no recorded contact but share "
        f"{lead['common_count']} associates: {shared}. "
        f"Adamic-Adar {lead['adamic_adar']:.2f}, overlap {lead['jaccard']:.0%}."
    )


def to_recommendations(leads, max_items=5):
    """Formats leads for the prioritised recommendation list."""
    items = []
    for lead in leads[:max_items]:
        priority = "High" if lead["adamic_adar"] >= 2.0 else "Medium"
        items.append({
            "priority": priority,
            "score": lead["adamic_adar"],
            "entity": lead["u"],
            "title": f"Possible unrecorded link: {lead['u']} — {lead['v']}",
            "justification": describe_lead(lead),
            "action": (
                f"Check call records, financial transfers and known associates for direct "
                f"contact between {lead['u']} and {lead['v']}; interview shared associates "
                f"({', '.join(lead['common_neighbors'][:2])})."
            ),
        })
    return items
