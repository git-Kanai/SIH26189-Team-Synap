"""
Graph layouts for the canvas.

Every function here returns `{node: (x, y)}` in the same normalised roughly
[-1, 1] space that `networkx.spring_layout` produces, because that is what
`graph_view` already caches in `_node_positions` and scales by
`LAYOUT_SPREAD_X/Y`. Returning anything else couples a layout to the card
geometry, which has silently broken the canvas twice.

The exception is a network too big for the box. A layout normalised to
[-1, 1] packs any number of entities into the same area: at 25x the demo
data, 209 cards landed in a disc 1,200 units across and a quarter of all
card pairs overlapped, a third of them under the radial layout. `compute()`
therefore spreads a layout beyond [-1, 1] when, and only when, its cards
would otherwise collide (see `_spread`). A network that already fits comes
back exactly as before, leaving the demo case file's grid, circular and
hierarchy layouts unchanged.

Spreading needs the card's size, so that coupling is explicit rather than
hidden: `CARD_*` and `SPREAD_*` below mirror `graph_view`, which cannot be
imported here because it imports Qt, and `tools/suites/t_layouts.py` fails
if the two disagree.

Four of the five layouts are standard. `hierarchy` is not: it ranks rows by
brokerage rather than by degree. A generic link chart draws the
most-connected node at the top, which for a criminal network is close to
backwards. Under Morselli's efficiency/security trade-off a leader
suppresses their own contact count because every contact is an arrest risk,
so the person with the most links is usually a hub (a dispatcher, a driver,
a runner) while the person directing things sits on the paths between
clusters with few visible links. Ranking the rows by the app's own
classified role puts brokers and gatekeepers above hubs, which is
`analytics/roles.py`'s finding drawn instead of tabulated.
"""

import math

try:
    import networkx as nx
    HAS_NX = True
except ImportError:  # the canvas already degrades without networkx
    HAS_NX = False


# Row order for the hierarchy layout, top to bottom. Brokers and gatekeepers
# outrank hubs; see the module docstring.
HIERARCHY_TIERS = (
    ("Gatekeeper", "Broker"),
    ("Hub",),
    ("Core member",),
)

# The canvas's card and spread, in scene units. Mirrors of graph_view's
# NODE_MAX_W, NODE_H and LAYOUT_SPREAD_X/Y, pinned equal by t_layouts.
CARD_W = 190
CARD_H = 202
SPREAD_X = 580
SPREAD_Y = 460
# Clear space between two cards once a layout has been spread.
CARD_GAP = 40

# The number of entities the organic layout's density was tuned on. Beyond it,
# the force-directed arrangement is scaled by sqrt(n / this), which restores
# the spacing it has at the demo's size.
REFERENCE_ENTITIES = 12

# The widest a hierarchy row may be before it wraps onto another line. At the
# demo's size no tier is near it, so the demo's rows never wrap.
MIN_ROW_CAP = 8

LAYOUT_LABELS = {
    "organic": "Organic",
    "hierarchy": "Hierarchy (by brokerage)",
    "circular": "Circular",
    "grid": "Grid",
    "radial": "Radial (around hub)",
}

LAYOUT_GLYPHS = {
    "organic": "layout_organic",
    "hierarchy": "layout_hierarchy",
    "circular": "layout_circle",
    "grid": "layout_grid",
    "radial": "layout_radial",
}

LAYOUT_TIPS = {
    "organic": "Force-directed. Clusters fall out naturally; best general view.",
    "hierarchy": ("Rows by classified role, brokers and gatekeepers on top.\n"
                  "Deliberately NOT ranked by number of links — a covert leader\n"
                  "suppresses their own degree, so degree understates them."),
    "circular": "Every entity on one ring. Makes the link pattern itself the subject.",
    "grid": "Fixed rows and columns. Useful for reading names, not structure.",
    "radial": "Rings around the most connected entity, by hop distance.",
}


def _normalise(positions):
    """Scale any coordinate set into the [-1, 1] box the canvas expects."""
    if not positions:
        return {}
    xs = [p[0] for p in positions.values()]
    ys = [p[1] for p in positions.values()]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = (max_x - min_x) or 1.0
    span_y = (max_y - min_y) or 1.0
    return {
        node: (2.0 * (x - min_x) / span_x - 1.0,
               2.0 * (y - min_y) / span_y - 1.0)
        for node, (x, y) in positions.items()
    }


def organic(graph, known=None):
    """Force-directed, seeded with any positions the analyst has dragged.

    Known positions are passed as `fixed=` so only genuinely new nodes move,
    which keeps a hand-arranged board in place across a rebuild.
    """
    if not HAS_NX or graph is None or graph.number_of_nodes() == 0:
        return {}
    density = _organic_density(graph.number_of_nodes())
    known = {n: p for n, p in (known or {}).items() if n in graph}
    if known and len(known) < graph.number_of_nodes():
        # Pinned positions are already in the spread space and are not scaled
        # again. The spring length is deliberately NOT scaled either: after
        # spring_layout's own rescaling, neighbour spacing in the spread space
        # is about the same at any size, so the original length already lays
        # new nodes out at the network's density. Measured at 25x, scaling it
        # by the density flung the new cards to 5x the network's extent.
        return nx.spring_layout(graph, seed=42, k=0.9, pos=known, fixed=list(known))
    if known and len(known) == graph.number_of_nodes():
        return dict(known)
    laid = nx.spring_layout(graph, seed=42, k=0.9)
    if density == 1.0:
        return laid
    return {node: (x * density, y * density) for node, (x, y) in laid.items()}


def _organic_density(count):
    """How far to spread a force-directed layout of `count` entities.

    spring_layout rescales its result into [-1, 1] whatever the size, so the
    distance between neighbours shrinks like 1/sqrt(n). Multiplying by
    sqrt(n / REFERENCE_ENTITIES) restores the spacing it was tuned at. Below
    the reference size the factor is exactly 1, leaving a small network
    untouched, including the single overlapping pair in the demo data, which
    the desktop leaves for the analyst to drag apart.
    """
    return max(1.0, math.sqrt(count / REFERENCE_ENTITIES))


def hierarchy(graph, network_analysis=None):
    """Rows by classified role, ordered by brokerage within each row.

    After the rows are assigned, a few barycentre sweeps slide each node
    towards the average horizontal position of its neighbours. That is the
    standard Sugiyama crossing-reduction heuristic, and without it the rows
    are correct but the edges between them are spaghetti.
    """
    if graph is None or graph.number_of_nodes() == 0:
        return {}
    analysis = network_analysis or {}

    def tier_of(node):
        role = (analysis.get(node) or {}).get("role", "")
        for index, roles in enumerate(HIERARCHY_TIERS):
            if role in roles:
                return index
        return len(HIERARCHY_TIERS)      # everything unclassified sits at the bottom

    rows = {}
    for node in graph.nodes():
        rows.setdefault(tier_of(node), []).append(node)

    # Within a row, the most covert first, so the leftmost column of the top
    # row holds the strongest low-visibility broker in the network.
    for nodes in rows.values():
        nodes.sort(key=lambda n: (-(analysis.get(n) or {}).get("covert_ratio", 0.0),
                                  -(analysis.get(n) or {}).get("betweenness", 0.0),
                                  str(n)))

    order = {node: index for nodes in rows.values() for index, node in enumerate(nodes)}

    for _ in range(4):
        for tier, nodes in rows.items():
            weights = {}
            for node in nodes:
                neighbours = [order[n] / max(len(rows[tier_of(n)]) - 1, 1)
                              for n in graph.neighbors(node) if tier_of(n) != tier]
                own = order[node] / max(len(nodes) - 1, 1)
                weights[node] = sum(neighbours) / len(neighbours) if neighbours else own
            nodes.sort(key=lambda n: (weights[n], str(n)))
            for index, node in enumerate(nodes):
                order[node] = index

    # A tier longer than the cap wraps onto further lines, in the order the
    # sweeps settled on, so the tier stays a band rather than becoming a strip
    # tens of thousands of units wide. The cap grows with the network and never
    # falls below MIN_ROW_CAP, so small networks keep one line per tier.
    cap = max(MIN_ROW_CAP, math.ceil(2 * math.sqrt(graph.number_of_nodes())))
    lines = []
    for tier in sorted(rows):
        nodes = rows[tier]
        for start in range(0, len(nodes), cap):
            lines.append(nodes[start:start + cap])

    depth = max(len(lines) - 1, 1)
    positions = {}
    for line_index, nodes in enumerate(lines):
        span = max(len(nodes) - 1, 1)
        for index, node in enumerate(nodes):
            # a single node in a row is centred rather than pinned left
            x = 0.0 if len(nodes) == 1 else 2.0 * index / span - 1.0
            # y counts DOWN from +1, because the canvas flips y when it maps
            # layout space to scene space (spring_layout uses the maths
            # convention, the scene uses the screen one). Emitting -1 for the
            # top tier once put the gatekeepers along the bottom edge, the
            # inversion this layout exists to correct.
            positions[node] = (x, 1.0 - 2.0 * line_index / depth)
    return positions


def circular(graph):
    """Every entity on one ring, ordered so neighbours end up adjacent."""
    if graph is None or graph.number_of_nodes() == 0:
        return {}
    # A plain alphabetical ring scatters connected pairs to opposite sides.
    # Breadth-first order keeps each cluster contiguous, without which a
    # circular layout is unreadable.
    if HAS_NX:
        ordered = []
        seen = set()
        for start in sorted(graph.nodes(), key=lambda n: -graph.degree(n)):
            if start in seen:
                continue
            for node in nx.bfs_tree(graph, start):
                if node not in seen:
                    seen.add(node)
                    ordered.append(node)
    else:
        ordered = list(graph.nodes())

    count = max(len(ordered), 1)
    return {
        node: (math.cos(2 * math.pi * index / count),
               math.sin(2 * math.pi * index / count))
        for index, node in enumerate(ordered)
    }


def grid(graph):
    """Fixed rows and columns, densest first."""
    if graph is None or graph.number_of_nodes() == 0:
        return {}
    ordered = sorted(graph.nodes(), key=lambda n: (-graph.degree(n), str(n)))
    columns = max(1, math.ceil(math.sqrt(len(ordered))))
    if len(ordered) == 1:
        return {ordered[0]: (0.0, 0.0)}
    # Negated row index for the same reason as `hierarchy`: the canvas flips
    # y, so counting rows upward here is what puts row 0 at the top.
    return _normalise({
        node: (index % columns, -(index // columns))
        for index, node in enumerate(ordered)
    })


def radial(graph, center=None):
    """Concentric rings by hop distance from the most connected entity."""
    if graph is None or graph.number_of_nodes() == 0:
        return {}
    nodes = list(graph.nodes())
    if center is None or center not in graph:
        center = max(nodes, key=lambda n: (graph.degree(n), str(n)))

    if HAS_NX:
        hops = nx.single_source_shortest_path_length(graph, center)
    else:
        hops = {center: 0}
    # anything unreachable sits on an outer ring of its own rather than
    # being dropped or piled on the centre
    unreachable = max(hops.values(), default=0) + 1
    rings = {}
    for node in nodes:
        rings.setdefault(hops.get(node, unreachable), []).append(node)

    depth = max(rings) or 1
    positions = {center: (0.0, 0.0)}
    for ring, members in rings.items():
        if ring == 0:
            continue
        members.sort(key=str)
        radius = ring / depth
        for index, node in enumerate(members):
            angle = 2 * math.pi * index / len(members)
            positions[node] = (radius * math.cos(angle), radius * math.sin(angle))
    return positions


def _spread(positions, per_axis=False):
    """Scale a regular layout up until no two cards overlap on the canvas.

    Two cards overlap when their centres are closer than a card's width *and*
    closer than its height. For every such pair the factor that separates
    them, with a gap, is found, and the layout is scaled by the largest. A
    layout with no overlapping pair gets exactly 1.0, so anything that already
    fits is returned unchanged.

    `per_axis` scales x and y independently, for layouts made of rows, where
    crowding along a row says nothing about the space between rows; each pair
    is pushed apart along the axis it is already separated on.

    Quadratic in the number of entities, acceptable at the sizes a canvas can
    usefully show: 209 entities is 22,000 pairs.
    """
    if len(positions) < 2:
        return positions
    width = CARD_W / SPREAD_X
    height = CARD_H / SPREAD_Y
    clear_x = (CARD_W + CARD_GAP) / SPREAD_X
    clear_y = (CARD_H + CARD_GAP) / SPREAD_Y
    points = list(positions.values())
    fx = fy = 1.0
    for i in range(len(points)):
        x1, y1 = points[i]
        for j in range(i + 1, len(points)):
            dx = abs(x1 - points[j][0])
            dy = abs(y1 - points[j][1])
            if dx >= width or dy >= height:
                continue
            need_x = clear_x / dx if dx > 1e-9 else math.inf
            need_y = clear_y / dy if dy > 1e-9 else math.inf
            if per_axis:
                if dx >= dy:
                    fx = max(fx, need_x)
                else:
                    fy = max(fy, need_y)
            else:
                cheaper = min(need_x, need_y)
                if cheaper != math.inf:
                    fx = fy = max(fx, cheaper)
    if fx == 1.0 and fy == 1.0:
        return positions
    return {node: (x * fx, y * fy) for node, (x, y) in positions.items()}


def compute(kind, graph, network_analysis=None, known=None, center=None):
    """Dispatch by layout name.

    Coordinates are normalised to [-1, 1] and spread further only when the
    cards would otherwise overlap; see the module docstring.
    """
    if kind == "hierarchy":
        return _spread(_normalise(hierarchy(graph, network_analysis)), per_axis=True)
    if kind == "circular":
        return _spread(circular(graph))
    if kind == "grid":
        return _spread(grid(graph), per_axis=True)
    if kind == "radial":
        return _spread(radial(graph, center))
    return organic(graph, known)
