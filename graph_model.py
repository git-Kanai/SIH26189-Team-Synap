"""
Sample data and graph construction. Pure data layer, no Qt.

build_graph_from_cases() derives the network graph FROM the case data,
instead of a hand-typed edge list, so a newly created case shows up
connected: every case's accused are wired to each other (co-accused) and
to that case's victims (accused-victim) automatically. Manually-added
standalone people become isolated nodes; manual Link Mode edges are
layered on top; ingested multi-source records (CDR/financial/
unstructured-text, see ingestion.py) are folded in last.

Every node carries a node_type attribute ("person" for everything from
cases; ingested records can also produce "phone"/"organization"/etc).
Every edge carries relation (the kind of connection) and source (which
FIR/file it came from, or "manual") as separate attributes, so
relationship-type/source queries don't need to parse a combined string.

Note: ingested_records can carry MANY events between the same pair (e.g.
repeated calls). A plain Graph collapses those into one edge for display
(event_count records how many); the full event list is preserved in
self.ingested_records itself for anomaly detection to use later, not
lost here.
"""

try:
    import networkx as nx
    HAS_GRAPH_LIBS = True
except ImportError:
    HAS_GRAPH_LIBS = False


def load_sample_cases():
    return [
        {
            "fir_number": "05/17",
            "district": "24 North Parganas",
            "police_station": "Airport PS",
            "year": "2017",
            "sections_of_law": ["323", "380", "506", "120B IPC"],
            "complainant": {"name": "Ramesh Kumar", "address": "Kalipark, Kolkata"},
            "accused": [
                {"name": "Anil Sharma", "relation": "Son of D. Sharma"},
                {"name": "Rakesh Adhikary", "relation": "Unknown"},
            ],
            "victims": [
                {"name": "Ramesh Kumar", "relation": "Complainant / Victim"},
            ],
        },
        {
            "fir_number": "12/18",
            "district": "24 North Parganas",
            "police_station": "Airport PS",
            "year": "2018",
            "sections_of_law": ["379", "411 IPC"],
            "complainant": {"name": "Sunita Devi", "address": "Baguiati, Kolkata"},
            "accused": [
                {"name": "Anil Sharma", "relation": "Same as above"},
                {"name": "Manoj Dutta", "relation": "Associate"},
            ],
            "victims": [
                {"name": "Sunita Devi", "relation": "Complainant / Victim"},
            ],
        },
        {
            "fir_number": "21/19",
            "district": "24 North Parganas",
            "police_station": "Baguiati PS",
            "year": "2019",
            "sections_of_law": ["392", "397 IPC"],
            "complainant": {"name": "Provash Halder", "address": "Baguiati, Kolkata"},
            "accused": [
                {"name": "Manoj Dutta", "relation": "Repeat offender"},
                {"name": "Suresh Yadav", "relation": "Associate of Dutta"},
            ],
            "victims": [
                {"name": "Provash Halder", "relation": "Complainant / Victim"},
            ],
        },
        {
            "fir_number": "08/20",
            "district": "24 North Parganas",
            "police_station": "Airport PS",
            "year": "2020",
            "sections_of_law": ["420", "467", "468 IPC"],
            "complainant": {"name": "Kavita Roy", "address": "Kalipark, Kolkata"},
            "accused": [
                {"name": "Rakesh Adhikary", "relation": "Same as FIR 05/17"},
                {"name": "Sarbani Das", "relation": "Financier / facilitator"},
            ],
            "victims": [
                {"name": "Kavita Roy", "relation": "Complainant / Victim"},
            ],
        },
    ]


def build_graph_from_cases(cases, unlinked_people=None, manual_links=None, ingested_records=None):
    """Derives the network graph FROM the case data, instead of the old
    hand-typed edge list, so a newly created case shows up connected:
    every case's accused are wired to each other (co-accused) and to that
    case's victims (accused-victim) automatically.
    Manually-added standalone people become isolated nodes; manual Link
    Mode edges are layered on top; ingested multi-source records
    (CDR/financial/unstructured-text, see ingestion.py) are folded in
    last.

    Every node carries a node_type attribute ("person" for everything
    from cases; ingested records can also produce "phone"/"organization"/
    etc). Every edge carries relation (the kind of connection) and source
    (which FIR/file it came from, or "manual") as separate attributes, so
    relationship-type/source queries don't need to parse a combined
    string.

    Note: ingested_records can carry MANY events between the same pair
    (e.g. repeated calls). A plain Graph collapses those into one edge
    for display (event_count records how many); the full event list is
    preserved in self.ingested_records itself for anomaly detection to
    use later, not lost here."""
    if not HAS_GRAPH_LIBS:
        return None
    g = nx.Graph()

    for case in cases:
        fir = case.get("fir_number", "?")
        accused_names = [a["name"] for a in case.get("accused", []) if a.get("name")]
        victim_names = [v["name"] for v in case.get("victims", []) if v.get("name")]

        for name in accused_names + victim_names:
            g.add_node(name, node_type="person")

        for i in range(len(accused_names)):
            for j in range(i + 1, len(accused_names)):
                g.add_edge(accused_names[i], accused_names[j], relation="co-accused", source=fir)

        for a in accused_names:
            for v in victim_names:
                g.add_edge(a, v, relation="accused-victim", source=fir)

    for name, _role in (unlinked_people or []):
        g.add_node(name, node_type="person")

    for u, v, relation in (manual_links or []):
        g.add_edge(u, v, relation=relation, source="manual")

    for record in (ingested_records or []):
        for entity in record.get("entities", []):
            g.add_node(entity["name"], node_type=entity.get("type", "person"))
        for event in record.get("events", []):
            u, v = event.get("from"), event.get("to")
            if not u or not v:
                continue
            if g.has_edge(u, v):
                g[u][v]["event_count"] = g[u][v].get("event_count", 1) + 1
            else:
                g.add_edge(
                    u, v,
                    relation=event.get("relation", "linked"),
                    source=f"{record['source_type']}:{record['source_file']}",
                    event_count=1,
                )

    return g
