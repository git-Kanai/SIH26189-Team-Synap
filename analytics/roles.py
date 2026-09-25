"""
Structural roles: what position someone occupies, not just how central.

The governing idea comes from the covert-networks literature (Morselli's
efficiency/security trade-off): criminal networks are not ordinary social
networks. A legitimate organisation's leader is highly visible and highly
connected, because connections are useful. A criminal organisation's leader
deliberately suppresses their own degree, because every direct contact is a
liability: an arrest risk, a wiretap, a witness.

The practical consequence is that raw degree centrality systematically
UNDERSTATES leadership in exactly the networks this tool exists to analyse. The
signal that survives is the mismatch: someone whose betweenness is far higher
than their degree would predict is routing traffic they are not visibly part
of. That is the low-visibility broker, usually a higher-value target than
whoever has the most contacts.

`covert_ratio` below is that mismatch, expressed as a percentile gap. A person
in the 90th percentile for betweenness but the 30th for degree scores +0.6 and
is flagged.
"""

ROLE_HUB = "Hub"
ROLE_BROKER = "Broker"
ROLE_GATEKEEPER = "Gatekeeper"
ROLE_CORE = "Core member"
ROLE_PERIPHERAL = "Peripheral"

ROLE_DESCRIPTION = {
    ROLE_HUB: "Many direct contacts — visible, well-connected, easy to observe.",
    ROLE_BROKER: "Connects groups that otherwise would not reach each other.",
    ROLE_GATEKEEPER: "Sole connection between parts of the network; removing them splits it.",
    ROLE_CORE: "Embedded in the densest, best-connected part of the network.",
    ROLE_PERIPHERAL: "Few contacts, on the edge of the network.",
}

COVERT_FLAG_THRESHOLD = 0.35


def _percentiles(values):
    """Fractional rank in [0, 1] for each key, ties sharing the lower rank."""
    if not values:
        return {}
    ordered = sorted(values.items(), key=lambda kv: kv[1])
    n = len(ordered)
    if n == 1:
        return {ordered[0][0]: 1.0}
    ranks = {}
    for idx, (key, _value) in enumerate(ordered):
        ranks[key] = idx / (n - 1)
    return ranks


def classify(graph):
    """Returns name -> role/metrics for every node."""
    if graph is None or graph.number_of_nodes() == 0:
        return {}
    import networkx as nx

    betweenness = nx.betweenness_centrality(graph)
    degree = {n: graph.degree(n) for n in graph.nodes()}
    try:
        eigenvector = nx.eigenvector_centrality(graph, max_iter=1000)
    except Exception:
        eigenvector = {n: 0.0 for n in graph.nodes()}
    clustering = nx.clustering(graph)
    articulation = set(nx.articulation_points(graph)) if graph.number_of_nodes() > 2 else set()

    betweenness_pct = _percentiles(betweenness)
    degree_pct = _percentiles(degree)
    eigenvector_pct = _percentiles(eigenvector)

    out = {}
    for node in graph.nodes():
        b_pct = betweenness_pct.get(node, 0.0)
        d_pct = degree_pct.get(node, 0.0)
        e_pct = eigenvector_pct.get(node, 0.0)
        covert_ratio = round(b_pct - d_pct, 4)

        if node in articulation:
            role = ROLE_GATEKEEPER
        elif b_pct >= 0.75 and d_pct < 0.6:
            role = ROLE_BROKER
        elif d_pct >= 0.75:
            role = ROLE_HUB
        elif e_pct >= 0.6:
            role = ROLE_CORE
        else:
            role = ROLE_PERIPHERAL

        flags = []
        if covert_ratio >= COVERT_FLAG_THRESHOLD and betweenness.get(node, 0) > 0:
            flags.append("low-visibility broker")
        if clustering.get(node, 0) == 0 and degree.get(node, 0) >= 3:
            flags.append("contacts do not know each other (cell structure)")

        out[node] = {
            "role": role,
            "role_description": ROLE_DESCRIPTION[role],
            "betweenness": round(betweenness.get(node, 0.0), 4),
            "degree": degree.get(node, 0),
            "eigenvector": round(eigenvector.get(node, 0.0), 4),
            "clustering": round(clustering.get(node, 0.0), 4),
            "betweenness_pct": round(b_pct, 3),
            "degree_pct": round(d_pct, 3),
            "covert_ratio": covert_ratio,
            "is_gatekeeper": node in articulation,
            "flags": flags,
        }
    return out


def low_visibility_brokers(role_map, limit=5):
    """Highest covert_ratio nodes: high brokerage, low visible connectivity."""
    candidates = [
        (name, data) for name, data in (role_map or {}).items()
        if data["covert_ratio"] >= COVERT_FLAG_THRESHOLD and data["betweenness"] > 0
    ]
    candidates.sort(key=lambda item: -item[1]["covert_ratio"])
    return candidates[:limit]


def to_recommendations(role_map, max_items=4):
    items = []
    for name, data in low_visibility_brokers(role_map, limit=max_items):
        items.append({
            "priority": "High",
            "score": data["covert_ratio"],
            "entity": name,
            "title": f"Low-visibility broker: {name}",
            "justification": (
                f"{name} ranks in the {data['betweenness_pct']:.0%} percentile for brokerage "
                f"but only the {data['degree_pct']:.0%} percentile for number of contacts "
                f"({data['degree']} direct links). In covert networks this mismatch is "
                f"characteristic of someone directing activity while limiting their own exposure."
            ),
            "action": (
                f"Treat {name} as a priority intelligence target rather than a peripheral "
                f"contact. Map indirect communications and check whether their few direct "
                f"links are themselves well-connected."
            ),
        })
    return items
