"""
Moving through the network: ego expansion, path tracing, command ranking.

These three were methods on the canvas and the command palette, and none of
them touched Qt. They answer questions about the graph and about text, not
about pixels, and they are the questions an investigator actually asks: show
me this person's world, show me how these two connect, find me that command.

Keeping them out of the widget files matters for one specific reason: the
weakest-link rule in `trace_path` is a claim about evidence, not a drawing
instruction. Re-implemented by someone reading a screenshot it would very
plausibly come back as "the shortest path", which is the part every link chart
already gets right and the part that carries the least information.
"""

import networkx as nx


def ego_subgraph(graph, root, depth):
    """The ego network around `root`, out to `depth` hops.

    With no root this is the whole graph, and that is deliberate: the
    confidence slider and the Cases filter have already done their work
    upstream in `project_to_graph`, and this must not second-guess them. With a
    root, it is how an investigation actually proceeds, from a name outward,
    not from the whole dataset inward.

    Returns a copy rather than a view because callers lay it out and annotate
    it, and a view over a graph that is about to be rebuilt is a trap.
    """
    if graph is None:
        return graph
    if not root or root not in graph:
        return graph
    reachable = nx.single_source_shortest_path_length(
        graph, root, cutoff=max(1, int(depth))
    )
    return graph.subgraph(set(reachable)).copy()


def trace_path(graph, source, target):
    """Shortest path between two entities, reported with its weakest link.

    The path itself is what every link-analysis tool shows. **The weakest link
    is the part that matters here**: a four-hop connection resting on one 0.55
    tower co-location is a very different claim from one where every hop is
    corroborated, and a picture of the path alone hides that difference
    completely. A chain is exactly as good as its worst evidence, so the worst
    hop is reported alongside the route rather than left for the analyst to
    find by clicking each edge.

    Returns None when there is no path, which on this graph usually means the
    confidence filter removed a link rather than that no connection exists, so
    callers should say so.
    """
    if graph is None or not source or source == target:
        return None
    try:
        path = nx.shortest_path(graph, source, target)
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return None

    hops = list(zip(path, path[1:]))
    weakest = min(
        hops,
        key=lambda pair: graph.edges[pair].get("confidence", 1.0),
        default=None,
    )
    result = {
        "source": source,
        "target": target,
        "path": path,
        "hops": hops,
        "weakest": weakest,
        "confidence": None,
        "tier": None,
    }
    if weakest is not None:
        result["confidence"] = graph.edges[weakest].get("confidence", 0.0)
        result["tier"] = graph.edges[weakest].get("tier", "?")
    return result


def fuzzy_score(query, text):
    """Subsequence match with a bonus for hits at word starts.

    Deliberately not a library: the command list is a few dozen entries, and
    the only property that matters is that typing the initials of a command
    ("kps" for "Key player set") finds it. Returns None for no match so the
    caller can filter on identity rather than on a magic sentinel score.
    """
    if not query:
        return 0
    query = query.lower()
    lowered = text.lower()
    score = 0
    index = 0
    for char in query:
        found = lowered.find(char, index)
        if found < 0:
            return None
        # a hit at the start of a word is worth much more than one mid-word
        if found == 0 or lowered[found - 1] in " ·/-–—:":
            score += 10
        else:
            score += 1
        # consecutive characters read as a real prefix match
        if found == index:
            score += 4
        index = found + 1
    # prefer shorter targets when the score would otherwise tie
    return score * 100 - len(text)
