"""
Everything the system knows about one person, assembled without a UI.

These functions read the engine, the graph and the raw records and return
plain dicts and lists. None of them imports Qt, so the Qt profile dock, the
printable dossier and any other caller answer from the same code and cannot
disagree about someone's risk level. The risk rule itself is defined here,
not in a view.

Nothing here derives anything new: every figure is computed by `core.engine`.
"""

from core.caserefs import fir_sort_key, is_fir_number

DASH = "—"

# Enough of the ledger to be attributable, collapsed one row per source.
MAX_LOCATORS = 3


def seconds_or_none(value):
    """Call durations arrive as strings from CSV, numbers from JSON and empty
    cells from both. Anything uncoercible is missing, not zero: a call of
    unknown length must not be summed as a call of no length."""
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# The risk rule
# ---------------------------------------------------------------------------

def risk_level(degree, betweenness, is_bridge):
    """The subject's risk band. A hand-picked prior, not a trained classifier.

    Risk leads with degree, the number of people the subject is directly tied
    to. A structural bridge, someone whose removal would split the network
    into disconnected clusters, is High regardless of degree: raw centrality
    misses that signal, the same point `analytics.roles` makes about covert
    networks. High betweenness lifts a subject to Medium for the same reason.

    Thresholds are tuned for small case files. Calibration against labelled
    data would change this function and nothing else.
    """
    if degree >= 4 or is_bridge:
        return "High"
    if degree >= 2 or betweenness > 0.15:
        return "Medium"
    if degree >= 1:
        return "Low"
    return "Unclassified"


def person_details(name, *, entity_info, cases, person_details_extra,
                   graph=None, network_analysis=None):
    """The subject's case-file facts plus their position in the network.

    `entity_info` mixes two kinds of row: case membership, tagged with an FIR
    number, and ingested records, tagged with a source file name and an entity
    *type* in place of a role. The two are separated by `is_fir_number` rather
    than by position; listing them together put "financial_sample.csv" under
    FIRs and "Person / Phone" under Role in case.

    Fields with no data carry a stated placeholder ("Not on record") rather
    than an empty string: a blank field cannot be told apart from a field
    nobody filled in.
    """
    network_analysis = network_analysis or {}
    records = entity_info.get(name, [])

    firs = sorted({fir for _, fir in records if is_fir_number(fir)},
                  key=fir_sort_key)
    source_files = sorted({fir for _, fir in records
                           if not is_fir_number(fir) and fir != "Unlinked"})
    case_roles = sorted({role for role, fir in records if is_fir_number(fir)})
    roles = case_roles or sorted({role for role, _ in records}) or ["Unclassified"]

    sections, stations, districts, relation_notes = [], [], [], []
    address = None
    for case in cases:
        for acc in case["accused"]:
            if acc["name"] == name:
                sections += case["sections_of_law"]
                stations.append(case["police_station"])
                districts.append(case["district"])
                note = acc.get("relation")
                if note and note not in ("Unknown", "Same as above"):
                    relation_notes.append(note)
        for vic in case.get("victims", []):
            if vic["name"] == name:
                sections += case["sections_of_law"]
                stations.append(case["police_station"])
                districts.append(case["district"])
                if case["complainant"]["name"] == name:
                    address = case["complainant"]["address"]

    extra = person_details_extra.get(name, {})
    degree = graph.degree(name) if graph is not None and name in graph else 0
    analysis = network_analysis.get(name, {})
    betweenness = analysis.get("betweenness", 0.0)
    eigenvector = analysis.get("eigenvector", 0.0)
    community = analysis.get("community")
    is_bridge = analysis.get("is_bridge", False)

    return {
        "roles": roles,
        "firs": firs,
        "source_files": source_files,
        "sections": sorted(set(sections)) or ["None on record"],
        "stations": sorted(set(stations)) or ["Unknown"],
        "districts": sorted(set(districts)) or ["Unknown"],
        "relation_notes": relation_notes,
        "address": extra.get("address") or address or "Not on record",
        "phone": extra.get("phone") or "Not on record",
        "aliases": extra.get("aliases") or "None on record",
        "notes": extra.get("notes"),
        "degree": degree,
        "betweenness": betweenness,
        "eigenvector": eigenvector,
        "community": community,
        "is_bridge": is_bridge,
        "risk": risk_level(degree, betweenness, is_bridge),
    }


# ---------------------------------------------------------------------------
# The inspector's property grid
# ---------------------------------------------------------------------------

def profile_rows(name, *, engine, graph=None, network_analysis=None, details=None):
    """Rows for the entity inspector: ("section", title) or
    ("row", label, value, mono).

    Returned as data rather than as widgets, so the same rows render into a Qt
    table, an HTML definition list or a JSON response without any of them
    re-deriving what a row means.
    """
    network_analysis = network_analysis or {}
    entity = engine.entity_for(name)
    analysis = network_analysis.get(name, {})
    merged = engine.merged_names(name) or [name]
    node_type = "person"
    if graph is not None and name in graph.nodes:
        node_type = graph.nodes[name].get("node_type", "person")

    tiers = {"corroborated": 0, "single_source": 0, "hypothesis": 0}
    neighbours = []
    if graph is not None and name in graph:
        for other in graph.neighbors(name):
            neighbours.append(other)
            tier = graph.edges[name, other].get("tier", "single_source")
            tiers[tier] = tiers.get(tier, 0) + 1

    def identifiers(kind):
        if entity is None:
            return ""
        return ", ".join(sorted(entity.identifier_values(kind)))

    covert = analysis.get("covert_ratio")
    sources = sorted(entity.source_refs) if entity is not None and entity.source_refs else []

    return [
        ("section", "Identity"),
        ("row", "Name", name, False),
        ("row", "Entity type", node_type.capitalize(), False),
        ("row", "Also recorded as", ", ".join(n for n in merged if n != name) or DASH, False),
        ("row", "Records merged", str(len(merged)), True),

        ("section", "Case file"),
        ("row", "FIRs", ", ".join(details["firs"]) or DASH, True),
        ("row", "Role in case", " / ".join(details["roles"]), False),
        ("row", "Sections invoked", ", ".join(details["sections"]), True),
        ("row", "Police station", ", ".join(details["stations"]), False),
        ("row", "District", ", ".join(details["districts"]), False),

        ("section", "Identifiers"),
        ("row", "Phone", identifiers("phone") or details["phone"], True),
        ("row", "Account", identifiers("account") or DASH, True),
        ("row", "Address", details["address"], False),
        ("row", "Aliases", details["aliases"], False),

        ("section", "Network position"),
        ("row", "Direct links", str(details["degree"]), True),
        ("row", "Classified role", analysis.get("role") or DASH, False),
        ("row", "Betweenness", f"{details['betweenness']:.3f}", True),
        ("row", "Eigenvector", f"{details['eigenvector']:.3f}", True),
        ("row", "Covert ratio", f"{covert:+.2f}" if covert is not None else DASH, True),
        ("row", "Community", str(details["community"]), True),
        ("row", "Gatekeeper", "Yes" if details["is_bridge"] else "No", False),
        ("row", "Risk", details["risk"], False),

        ("section", "Evidence"),
        ("row", "Corroborated links", str(tiers.get("corroborated", 0)), True),
        ("row", "Single-source links", str(tiers.get("single_source", 0)), True),
        ("row", "Predicted links", str(tiers.get("hypothesis", 0)), True),
        ("row", "Seen in sources", ", ".join(sources) or DASH, True),
        ("row", "Linked to", ", ".join(sorted(neighbours)) or DASH, False),
    ]


# ---------------------------------------------------------------------------
# The dossier's evidence base
# ---------------------------------------------------------------------------

def person_dossier(name, *, engine=None, ingested_records=(), anomalies=None):
    """Every record that mentions this subject, in one pass.

    Raw event names go through `engine.canonical_name()`: a merged identity has
    several source spellings, and matching on the display name alone drops the
    call records filed under the subject's other spelling.
    """
    canon = engine.canonical_name if engine is not None else (lambda n: n)
    subject = canon(name)

    calls, transactions, contacts, counterparties = [], [], {}, {}
    for record in ingested_records or []:
        source_file = record.get("source_file", "unknown")
        source_type = record.get("source_type", "")
        for event in record.get("events", []):
            sender, receiver = canon(event.get("from")), canon(event.get("to"))
            if subject not in (sender, receiver):
                continue
            other = receiver if sender == subject else sender
            attributes = event.get("attributes") or {}
            row = {
                "other": other,
                "outgoing": sender == subject,
                "timestamp": event.get("timestamp") or "",
                "relation": event.get("relation", "linked"),
                "source_file": source_file,
                "attributes": attributes,
            }
            if source_type == "cdr_csv":
                row["duration_sec"] = attributes.get("duration_sec")
                row["tower_id"] = attributes.get("tower_id")
                calls.append(row)
                summary = contacts.setdefault(
                    other, {"calls": 0, "seconds": 0, "first": None, "last": None})
                summary["calls"] += 1
                seconds = seconds_or_none(attributes.get("duration_sec"))
                if seconds:
                    summary["seconds"] += seconds
                stamp = row["timestamp"]
                if stamp:
                    summary["first"] = min(summary["first"] or stamp, stamp)
                    summary["last"] = max(summary["last"] or stamp, stamp)
            elif source_type == "financial_csv":
                row["amount"] = attributes.get("amount")
                row["transaction_type"] = attributes.get("transaction_type")
                transactions.append(row)
                summary = counterparties.setdefault(
                    other, {"count": 0, "total": 0.0, "sent": 0.0, "received": 0.0})
                summary["count"] += 1
                try:
                    amount = float(attributes.get("amount") or 0)
                except (TypeError, ValueError):
                    amount = 0.0
                summary["total"] += amount
                if row["outgoing"]:
                    summary["sent"] += amount
                else:
                    summary["received"] += amount

    calls.sort(key=lambda r: r["timestamp"], reverse=True)
    transactions.sort(key=lambda r: r["timestamp"], reverse=True)

    colocations = []
    for meeting in (getattr(engine, "colocations", None) or []):
        a, b = canon(meeting.get("a")), canon(meeting.get("b"))
        if subject not in (a, b):
            continue
        entry = dict(meeting)
        entry["other"] = b if a == subject else a
        colocations.append(entry)
    colocations.sort(key=lambda m: m.get("time_a") or "", reverse=True)

    # Which of those meetings the geospatial module considers reportable. A
    # co-location between two people who already call each other is the phone
    # corroborating itself, not a hidden contact.
    notable_pairs = {
        tuple(sorted((canon(m.get("a")), canon(m.get("b")))))
        for m in (getattr(engine, "notable_colocations", None) or [])
    }

    assertions = []
    model = getattr(engine, "model", None)
    if model is not None and getattr(model, "ledger", None) is not None:
        assertions = model.ledger.for_entity(subject)

    anomalies = anomalies or {}
    spikes = [s for s in anomalies.get("frequency_spikes", [])
              if subject in {canon(p) for p in s.get("pair", ())}]
    outliers = [o for o in anomalies.get("financial_outliers", [])
                if subject in (canon(o.get("from")), canon(o.get("to")))]

    entity = engine.entity_for(subject) if engine is not None else None

    return {
        "subject": subject,
        "entity": entity,
        "calls": calls,
        "contacts": contacts,
        "transactions": transactions,
        "counterparties": counterparties,
        "colocations": colocations,
        "notable_pairs": notable_pairs,
        "assertions": assertions,
        "spikes": spikes,
        "outliers": outliers,
        "role": (getattr(engine, "role_map", None) or {}).get(subject, {}),
    }


def associate_rows(graph, name):
    """One row per direct link, carrying that edge's own evidence summary."""
    if graph is None or name not in graph:
        return []
    rows = []
    for neighbour in graph.neighbors(name):
        data = graph[name][neighbour]
        rows.append({
            "name": neighbour,
            "relation": data.get("relation", "linked"),
            "confidence": data.get("confidence", 0.0),
            "tier": data.get("tier", "single_source"),
            "sources": data.get("source_count", 1),
            "events": data.get("event_count", 1),
            "source": data.get("source", ""),
            "verification": data.get("verification", "unverified"),
        })
    rows.sort(key=lambda r: (-r["confidence"], r["name"]))
    return rows


def evidence_rows(dossier, *, engine=None):
    """Assertions collapsed to one row per (counterparty, source, method).

    Listing the raw assertions would restate the call log and the transaction
    list further down the page. The collapsed form carries the provenance
    summary instead: which independent source said what about this subject, by
    what method, and how many times.
    """
    canon = engine.canonical_name if engine is not None else (lambda n: n)
    subject = dossier["subject"]
    grouped = {}
    for assertion in dossier["assertions"]:
        other = canon(assertion.object)
        if other == subject:
            other = canon(assertion.subject)
        key = (other, assertion.predicate, assertion.source_ref, assertion.method)
        entry = grouped.setdefault(key, {
            "other": other,
            "predicate": assertion.predicate,
            "source_ref": assertion.source_ref,
            "source_type": assertion.source_type,
            "method": assertion.method,
            "method_label": assertion.method_label,
            "confidence": assertion.confidence,
            "count": 0,
            "first": None,
            "last": None,
            "locators": [],
            "verification": assertion.verification,
        })
        entry["count"] += 1
        stamp = assertion.timestamp or ""
        if stamp:
            entry["first"] = min(entry["first"] or stamp, stamp)
            entry["last"] = max(entry["last"] or stamp, stamp)
        if assertion.locator and len(entry["locators"]) < MAX_LOCATORS:
            entry["locators"].append(assertion.locator)

    rows = list(grouped.values())
    rows.sort(key=lambda r: (-r["confidence"], -r["count"], r["other"]))
    return rows
