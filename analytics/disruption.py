"""
Network disruption: which arrests actually break the network.

Ranking individuals by betweenness answers "who is most central", which is
not the operational question. What matters is which *set* of people, removed
together, does the most damage, and the best set is usually not the top-k
individuals: the second-most-central person often sits on the same paths as
the first, so removing both buys little more than removing one.

This is Borgatti's Key Player Problem. KPP-Neg asks which k nodes to remove to
maximally fragment the network; KPP-Pos asks which k nodes to watch to reach
the most of it. Both are NP-hard, so both are solved greedily here: repeatedly
take whichever node adds the most. That is the standard approach, and for the
coverage objective in KPP-Pos it carries the usual (1 - 1/e) guarantee.

Fragmentation is Borgatti's F:

    F = 1 - sum_i s_i(s_i - 1) / n(n - 1)

over the residual network, where s_i are component sizes. F = 0 means everyone
still reaches everyone; F = 1 means total isolation.
"""


def fragmentation(graph):
    """Borgatti's fragmentation measure over the graph as given."""
    n = graph.number_of_nodes()
    if n < 2:
        return 0.0
    import networkx as nx
    reachable_pairs = sum(len(c) * (len(c) - 1) for c in nx.connected_components(graph))
    return 1.0 - (reachable_pairs / (n * (n - 1)))


def _stats_without(graph, skip):
    """`network_stats()` for the graph with one node removed, computed without
    building anything.

    The greedy search below evaluates every remaining node at every step, so
    this runs O(k * n) times. Two cheaper-looking shapes are both slow:

      * `graph.copy()` then `remove_node()` copies a 200-node, 4,700-edge
        graph 626 times in a single rebuild, the largest single cost in the
        engine;
      * `nx.restricted_view()` removes the copying but routes every neighbour
        lookup through a filter, turning one traversal into 6.2 million slow
        dict accesses.

    The cost is in the object traversed, not in the traversal. This walks
    `graph.adj` directly with the removed node held in the seen set, a
    plain-dict depth-first sweep, and derives the counts arithmetically.
    Results are identical to `network_stats(copy_without_node)` by
    construction: same components, same sizes, same rounding.
    """
    seen = {skip}
    sizes = []
    adj = graph.adj
    for start in graph:
        if start in seen:
            continue
        seen.add(start)
        stack = [start]
        size = 0
        while stack:
            node = stack.pop()
            size += 1
            for neighbour in adj[node]:
                if neighbour not in seen:
                    seen.add(neighbour)
                    stack.append(neighbour)
        sizes.append(size)

    sizes.sort(reverse=True)
    n = graph.number_of_nodes() - 1
    if n < 2:
        frag = 0.0
    else:
        reachable_pairs = sum(s * (s - 1) for s in sizes)
        frag = 1.0 - (reachable_pairs / (n * (n - 1)))
    stats = {
        "nodes": n,
        "edges": graph.number_of_edges() - graph.degree(skip),
        "components": len(sizes),
        "largest_component": sizes[0] if sizes else 0,
        "component_sizes": sizes,
        "fragmentation": round(frag, 4),
    }
    # The exact value is returned alongside because the greedy search picks its
    # winner on the *unrounded* score, as `fragmentation()` does. Ranking on
    # the rounded figure would let two candidates separated in the fifth
    # decimal place tie, leaving iteration order to break it.
    return stats, frag


def network_stats(graph):
    import networkx as nx
    components = list(nx.connected_components(graph))
    sizes = sorted((len(c) for c in components), reverse=True)
    return {
        "nodes": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "components": len(components),
        "largest_component": sizes[0] if sizes else 0,
        "component_sizes": sizes,
        "fragmentation": round(fragmentation(graph), 4),
    }


def simulate_removal(graph, nodes):
    """What the network looks like before and after removing `nodes`."""
    before = network_stats(graph)
    residual = graph.copy()
    residual.remove_nodes_from([n for n in nodes if n in residual])
    after = network_stats(residual)
    return {
        "removed": list(nodes),
        "before": before,
        "after": after,
        "fragmentation_gain": round(after["fragmentation"] - before["fragmentation"], 4),
        "isolated_by_removal": after["components"] - before["components"],
        "largest_component_drop": before["largest_component"] - after["largest_component"],
    }


def key_players_negative(graph, k=3):
    """Greedy KPP-Neg: the k-node removal set that maximises fragmentation.

    Returns one entry per step, each recording what that specific arrest
    bought on top of the ones before it, so the result is explainable rather
    than a bare ranked list.
    """
    if graph is None or graph.number_of_nodes() < 3:
        return []

    residual = graph.copy()
    chosen = []
    steps = []
    k = min(k, max(0, residual.number_of_nodes() - 1))

    for _ in range(k):
        best_node, best_score, best_stats = None, None, None
        for node in list(residual.nodes()):
            # One sweep per candidate, over the real graph, with the candidate
            # held out. No copy, no view. See _stats_without().
            stats, score = _stats_without(residual, node)
            if best_score is None or score > best_score:
                best_node, best_score, best_stats = node, score, stats
        if best_node is None:
            break

        before_stats = network_stats(residual)
        residual.remove_node(best_node)
        chosen.append(best_node)
        steps.append({
            "rank": len(chosen),
            "node": best_node,
            "cumulative_set": list(chosen),
            "fragmentation_before": before_stats["fragmentation"],
            "fragmentation_after": best_stats["fragmentation"],
            "gain": round(best_stats["fragmentation"] - before_stats["fragmentation"], 4),
            "components_after": best_stats["components"],
            "largest_component_after": best_stats["largest_component"],
            "component_sizes_after": best_stats["component_sizes"],
        })

    return steps


def key_players_positive(graph, k=3):
    """Greedy KPP-Pos: the k nodes whose combined direct contacts cover the
    most of the network, i.e. who to put under surveillance for maximum
    reach."""
    if graph is None or graph.number_of_nodes() == 0:
        return []

    total = graph.number_of_nodes()
    covered = set()
    chosen = []
    steps = []
    k = min(k, total)

    for _ in range(k):
        best_node, best_gain, best_reach = None, 0, None
        for node in graph.nodes():
            if node in chosen:
                continue
            reach = set(graph.neighbors(node)) | {node}
            gain = len(reach - covered)
            if gain > best_gain:
                best_node, best_gain, best_reach = node, gain, reach
        if best_node is None:
            break

        covered |= best_reach
        chosen.append(best_node)
        steps.append({
            "rank": len(chosen),
            "node": best_node,
            "new_reach": best_gain,
            "cumulative_reach": len(covered),
            "coverage": round(len(covered) / total, 4) if total else 0.0,
            "cumulative_set": list(chosen),
        })

    return steps


def summarize_disruption(graph, k=3):
    """One bundle for the Disruption tab: the removal set, the before/after
    picture for the whole set, and the reach set."""
    steps = key_players_negative(graph, k=k)
    removal_set = [s["node"] for s in steps]
    return {
        "baseline": network_stats(graph) if graph is not None else {},
        "steps": steps,
        "set_effect": simulate_removal(graph, removal_set) if removal_set else None,
        "reach": key_players_positive(graph, k=k),
    }
