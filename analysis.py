"""
Suspicious pattern & anomaly detection, Feature 5 (spec-aligned).

Two detectors here; the third (structural bridge detection) already
exists in fir_network_gui_modern.py's _compute_network_analysis() via
nx.articulation_points() and is not duplicated. The GUI surfaces all
three together in one "Suspicious Patterns" tab.

Both detectors read directly from ingested_records (see ingestion.py),
not from the collapsed networkx graph: the graph keeps one edge per
pair with an event_count, which throws away the per-event
timestamps and amounts these detectors need.

Scope note: frequency-spike detection flags unusual call-volume days
for a pair relative to THEIR OWN baseline. It does not currently
correlate spikes to a specific case's incident date, because the case
schema only stores a year, not an exact date. Given an exact incident
date later, narrowing results to a window around it is a
straightforward filter on top of this.
"""

from datetime import datetime, timedelta
from collections import defaultdict

DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%m/%d/%Y")


def parse_date(raw):
    """Best-effort parse of whatever date string a CSV happened to use.
    Returns None (rather than raising) on anything unparseable, so
    callers skip events they cannot date instead of failing the whole
    detection pass over one bad row."""
    if not raw:
        return None
    raw = raw.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _pair_key(u, v):
    """Order-independent key: a call from A to B and one from B to A
    are the same relationship for spike-detection purposes."""
    return tuple(sorted((u, v)))


def detect_frequency_spikes(ingested_records, z_threshold=1.5, min_days=3):
    """For every communicating pair found in CDR-type events, buckets
    calls by day and flags any day whose count is z_threshold standard
    deviations above that PAIR's own mean daily count. A pair needs at
    least min_days distinct days of activity before it has any baseline
    to be unusual against; below that, the mean and the deviation are
    set by the same one or two days being tested.

    Returns a list of dicts, most significant (highest z-score) first:
        {"pair": (u, v), "date": date, "count": int,
         "baseline_mean": float, "z_score": float, "source_file": str}
    """
    # pair -> date -> count, and pair -> source_file (for display/citation)
    daily_counts = defaultdict(lambda: defaultdict(int))
    pair_source = {}

    for record in ingested_records:
        if record.get("source_type") != "cdr_csv":
            continue
        for event in record.get("events", []):
            d = parse_date(event.get("timestamp"))
            u, v = event.get("from"), event.get("to")
            if d is None or not u or not v:
                continue
            key = _pair_key(u, v)
            daily_counts[key][d] += 1
            pair_source[key] = record["source_file"]

    flags = []
    for pair, counts_by_date in daily_counts.items():
        if len(counts_by_date) < min_days:
            continue  # not enough distinct days to establish a baseline

        counts = list(counts_by_date.values())
        mean = sum(counts) / len(counts)
        variance = sum((c - mean) ** 2 for c in counts) / len(counts)
        std = variance ** 0.5
        if std == 0:
            continue  # perfectly steady, so no deviation to measure

        for d, count in counts_by_date.items():
            z = (count - mean) / std
            if z >= z_threshold:
                flags.append({
                    "pair": pair,
                    "date": d,
                    "count": count,
                    "baseline_mean": round(mean, 2),
                    "z_score": round(z, 2),
                    "source_file": pair_source[pair],
                })

    flags.sort(key=lambda f: f["z_score"], reverse=True)
    return flags


def detect_financial_outliers(ingested_records):
    """IQR-based outlier detection over every transaction amount found
    in financial_csv-type events, pooled across all imported financial
    sources. Flags amounts outside [Q1 - 1.5*IQR, Q3 + 1.5*IQR], the
    standard Tukey fence, robust to the data not being normally
    distributed (transaction amounts rarely are).

    Returns a list of dicts, largest deviation from the fence first:
        {"from": str, "to": str, "amount": float, "date": str|None,
         "reason": "above upper bound"|"below lower bound",
         "bound": float, "source_file": str}
    """
    events = []
    for record in ingested_records:
        if record.get("source_type") != "financial_csv":
            continue
        for event in record.get("events", []):
            amount = event.get("attributes", {}).get("amount")
            if amount is None:
                continue
            events.append((event, record["source_file"]))

    if len(events) < 4:
        return []  # not enough data for quartiles to mean anything

    amounts = sorted(e["attributes"]["amount"] for e, _src in events)
    q1 = _percentile(amounts, 25)
    q3 = _percentile(amounts, 75)
    iqr = q3 - q1
    lower = q1 - 1.5 * iqr
    upper = q3 + 1.5 * iqr

    flags = []
    for event, source_file in events:
        amount = event["attributes"]["amount"]
        if amount > upper:
            flags.append({
                "from": event.get("from"), "to": event.get("to"),
                "amount": amount, "date": event.get("timestamp"),
                "reason": "above upper bound", "bound": round(upper, 2),
                "source_file": source_file,
            })
        elif amount < lower:
            flags.append({
                "from": event.get("from"), "to": event.get("to"),
                "amount": amount, "date": event.get("timestamp"),
                "reason": "below lower bound", "bound": round(lower, 2),
                "source_file": source_file,
            })

    flags.sort(key=lambda f: abs(f["amount"] - f["bound"]), reverse=True)
    return flags


def _percentile(sorted_values, pct):
    """Linear-interpolation percentile (the same method numpy's default
    uses) over an already-sorted list. Kept dependency-free rather than
    requiring numpy just for quartiles."""
    if not sorted_values:
        return 0.0
    k = (len(sorted_values) - 1) * (pct / 100)
    f, c = int(k), min(int(k) + 1, len(sorted_values) - 1)
    if f == c:
        return sorted_values[f]
    return sorted_values[f] + (sorted_values[c] - sorted_values[f]) * (k - f)


# ---------------------------------------------------------------------------
# Recommended action generator: the actionable-output layer. Turns the
# raw signals above (plus structural bridges, computed separately in the
# GUI's network analysis) into a short, prioritized list of concrete next
# steps. Each item states which metric it rests on rather than labelling
# something "suspicious", so a flag can be checked against the figure
# behind it instead of a highlighted row in a table.
#
# These thresholds are hand-picked heuristics tuned for small/demo-scale
# data, not a trained or calibrated model.
# ---------------------------------------------------------------------------

PRIORITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}


def generate_recommendations(frequency_spikes, financial_outliers, network_analysis, graph, max_items=10):
    """Combines all three Feature-5 signals into one prioritized action
    list. `network_analysis` is the dict already computed in the GUI
    (name -> {betweenness, eigenvector, community, is_bridge}); `graph`
    is the current networkx Graph, used just to report each bridge's
    degree. Returns at most max_items, highest priority (then highest
    underlying score) first."""
    items = []

    for spike in frequency_spikes:
        priority = "High" if spike["z_score"] >= 2.5 else "Medium"
        u, v = spike["pair"]
        items.append({
            "priority": priority,
            "score": spike["z_score"],
            "entity": u,
            "title": f"Unusual contact spike: {u} \u2194 {v}",
            "justification": (
                f"{spike['count']} calls on {spike['date']} vs. this pair's own "
                f"baseline of {spike['baseline_mean']}/day (z-score {spike['z_score']})."
            ),
            "action": (
                f"Pull full call detail records for {u} and {v} covering "
                f"{spike['date']} \u00b1 7 days and check against known case timelines."
            ),
        })

    for outlier in financial_outliers:
        ratio = (outlier["amount"] / outlier["bound"]) if outlier["bound"] else 0
        priority = "High" if ratio >= 5 else "Medium"
        items.append({
            "priority": priority,
            "score": ratio,
            "entity": outlier["from"],
            "title": f"Anomalous transaction: {outlier['from']} \u2192 {outlier['to']}",
            "justification": (
                f"\u20b9{outlier['amount']:,.2f} on {outlier['date'] or 'an unknown date'} is "
                f"{outlier['reason']} (normal-range bound: \u20b9{outlier['bound']:,.2f})."
            ),
            "action": (
                f"Request source-of-funds documentation for this transaction and check "
                f"{outlier['from']} and {outlier['to']} for undisclosed accounts."
            ),
        })

    bridges = [(n, d) for n, d in (network_analysis or {}).items() if d.get("is_bridge")]
    bridges.sort(key=lambda item: item[1]["betweenness"], reverse=True)
    for rank, (name, d) in enumerate(bridges):
        degree = graph.degree(name) if graph is not None and name in graph else 0
        priority = "High" if rank < 3 else "Medium"
        items.append({
            "priority": priority,
            "score": d["betweenness"],
            "entity": name,
            "title": f"Structural bridge: {name}",
            "justification": (
                f"{name} connects {degree} other entities and sits on the only path "
                f"between otherwise-separate clusters (betweenness {d['betweenness']:.3f})."
            ),
            "action": (
                f"Prioritize {name} for closer review \u2014 removing or isolating this "
                f"individual would fragment the network into disconnected groups."
            ),
        })

    items.sort(key=lambda i: (PRIORITY_ORDER[i["priority"]], -i["score"]))
    return items[:max_items]


def compute_anomalies(ingested_records, network_analysis, graph,
                      extra_recommendations=()):
    """The whole Suspicious Patterns panel in one call.

    Both detectors plus the ranked action list, including the engine's own
    structural findings, which join the same prioritised list rather than
    living in a separate panel.

    Structural bridge detection is deliberately absent here: it is already part
    of the network analysis this function is handed, and computing it twice
    would be two places for one threshold to live.

    Note the ordering: `generate_recommendations` ranks and caps its own output
    first, and the engine's findings are appended and the whole list re-ranked
    after. The cap therefore applies to the data-driven detectors, which can
    produce dozens of rows on a large import, and not to the structural
    findings, which are few and each one worth showing.
    """
    spikes = detect_frequency_spikes(ingested_records)
    outliers = detect_financial_outliers(ingested_records)
    recommendations = generate_recommendations(spikes, outliers, network_analysis, graph)
    recommendations.extend(extra_recommendations or ())
    recommendations.sort(key=lambda i: (PRIORITY_ORDER.get(i["priority"], 3), -i["score"]))
    return {
        "frequency_spikes": spikes,
        "financial_outliers": outliers,
        "recommendations": recommendations,
    }
