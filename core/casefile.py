"""
The case file as a whole: what every case-wide panel says, as data.

`core.subject` covers one person. This module covers the case file: the fields
and people of one case, every link with its sources, the identities that were
resolved, the overview's key figures, the disruption headline, the structural
bridges, and the printable case report.

The sentences live here as well as the numbers. Two front ends recomposing
"Removing X splits the network from 1 group into 3" out of the raw disruption
dict would word it differently; they only lay out what this module returns.

Nothing here derives anything new, and nothing imports PyQt5.
"""

from datetime import datetime

from analytics.leads import describe_lead
from analytics.roles import low_visibility_brokers

DASH = "—"

TIER_LABEL = {
    "corroborated": "Corroborated",
    "single_source": "Single source",
    "hypothesis": "Hypothesis",
}


def source_label(source_key):
    """Display form of a ledger source key.

    Keys are 'source_type:source_ref', such as 'cdr_csv:cdr_sample.csv'. The prefix
    is redundant once you can see the file name, and it doubled the width of
    the one column in the evidence table that has to wrap, pushing rows to
    four lines each. The full key stays available beside it.
    """
    return source_key.split(":", 1)[-1] if ":" in source_key else source_key


# ---------------------------------------------------------------------------
# One case
# ---------------------------------------------------------------------------

MONO_CASE_FIELDS = {"FIR Number", "Year", "Sections"}


def case_fields(case):
    """The Case Detail field table: (label, value, mono) rows."""
    fields = [
        ("FIR Number", case["fir_number"]),
        ("Police Station", case["police_station"]),
        ("District", case["district"]),
        ("Year", case["year"]),
        ("Sections", ", ".join(case["sections_of_law"])),
        ("Complainant", case["complainant"]["name"]),
        ("Complainant Address", case["complainant"]["address"]),
        ("Accused", ", ".join(a["name"] for a in case["accused"])),
        ("Victims", ", ".join(v["name"] for v in case.get("victims", []))),
    ]
    return [(label, value, label in MONO_CASE_FIELDS) for label, value in fields]


def case_people(case, *, engine, graph, network_analysis, entity_info):
    """The people named in one FIR, with what the network analysis says about
    each.

    Names are routed through `engine.canonical_name()` before the graph is
    asked about them: a merged identity is one node under its canonical
    spelling, and looking the case file's spelling up directly would report a
    resolved person as having no links at all.
    """
    if not case:
        return []
    rows = []
    for person in case.get("accused", []):
        rows.append((person.get("name", ""), "Accused"))
    for person in case.get("victims", []):
        rows.append((person.get("name", ""), person.get("relation") or "Victim"))
    complainant = (case.get("complainant") or {}).get("name")
    if complainant:
        rows.append((complainant, "Complainant"))

    seen, unique = set(), []
    for name, role in rows:
        if name and name not in seen:
            seen.add(name)
            unique.append((name, role))

    this_fir = case.get("fir_number")
    out = []
    for name, role in unique:
        canonical = engine.canonical_name(name)
        analysis = (network_analysis or {}).get(canonical, {})
        degree = graph.degree(canonical) if graph is not None and canonical in graph else 0
        # A source file name always carries an extension; an FIR number never
        # does. That is what keeps "cdr_sample.csv" out of this column.
        others = sorted({fir for _, fir in entity_info.get(name, [])
                         if fir and fir != this_fir and "." not in str(fir)})
        out.append({
            "name": name,
            "canonical_name": canonical,
            "role": role,
            "network_role": analysis.get("role") or DASH,
            "degree": degree,
            "other_firs": ", ".join(others) or DASH,
        })
    return out


# ---------------------------------------------------------------------------
# Links and identities
# ---------------------------------------------------------------------------

def link_rows(graph, ledger):
    """Every link in the projection, strongest first: the evidence table.

    The status folds the analyst's verdict into the tier ("Corroborated ·
    verified") because the two answer one question: how far can this link be
    relied on. A predicted link names no source, because it has none; saying
    so in the source column is what stops it reading as a finding.
    """
    rows = []
    if graph is None:
        return rows
    for u, v, data in graph.edges(data=True):
        tier = data.get("tier", "single_source")
        verification = data.get("verification", "unverified")
        status = TIER_LABEL.get(tier, tier)
        if verification == "confirmed":
            status += " · verified"
        elif verification == "rejected":
            status += " · disproved"
        if tier == "hypothesis":
            keys = []
            sources = "predicted from shared associates"
        else:
            keys = ledger.sources_for_pair(u, v) if ledger is not None else []
            sources = ", ".join(source_label(key) for key in keys)
        rows.append({
            "u": u,
            "v": v,
            "relation": str(data.get("relation", "")),
            "confidence": data.get("confidence", 0),
            "tier": tier,
            "verification": verification,
            "status": status,
            "sources": sources,
            "source_keys": keys,
            "common_neighbors": list(data.get("common_neighbors", [])),
        })
    # Stable, so equal confidences keep the graph's own edge order, which
    # is what the desktop table has always shown.
    rows.sort(key=lambda r: -r["confidence"])
    return rows


def resolved_identities(engine):
    """Identities the analyst has merged from several records.

    Only the hard identifiers are listed (phone, account, address) because
    those are what justify a merge to someone reviewing it later; an alias
    list alone says only that the names looked alike.
    """
    if engine is None or engine.model is None:
        return []
    merged = []
    for entity in engine.model.store.canonical_entities():
        group = engine.merged_names(entity.canonical_name)
        if len(group) <= 1:
            continue
        identifiers = []
        for kind in ("phone", "account", "address"):
            values = entity.identifier_values(kind)
            if values:
                identifiers.append(f"{kind}: {', '.join(sorted(values))}")
        merged.append({
            "name": entity.canonical_name,
            "merged_from": list(group),
            "identifiers": "; ".join(identifiers),
        })
    return merged


def resolved_count(engine):
    if engine is None or engine.model is None:
        return 0
    return sum(1 for e in engine.model.store.canonical_entities()
               if len(engine.merged_names(e.canonical_name)) > 1)


# ---------------------------------------------------------------------------
# Structure
# ---------------------------------------------------------------------------

def bridges(graph, network_analysis):
    """Structural bridges, strongest brokerage first."""
    ranked = sorted(
        [(n, d) for n, d in (network_analysis or {}).items() if d.get("is_bridge")],
        key=lambda item: item[1]["betweenness"], reverse=True,
    )
    return [{
        "name": name,
        "degree": graph.degree(name) if graph is not None and name in graph else 0,
        "betweenness": data["betweenness"],
    } for name, data in ranked]


def disruption_summary(disruption):
    """The Disruption tab's headline: what the whole removal set buys."""
    summary = disruption or {}
    steps = summary.get("steps", [])
    effect = summary.get("set_effect")
    baseline = summary.get("baseline", {})
    if not steps:
        return "Not enough network structure to compute a disruption set yet."
    names = ", ".join(step["node"] for step in steps)
    if effect:
        before, after = effect["before"], effect["after"]
        return (
            f"Removing {names} splits the network from {before['components']} group(s) "
            f"into {after['components']}, and the largest connected group drops from "
            f"{before['largest_component']} people to {after['largest_component']}. "
            f"Fragmentation rises from {before['fragmentation']:.2f} to "
            f"{after['fragmentation']:.2f} (0 = everyone reachable, 1 = fully isolated)."
        )
    return (f"Current network: {baseline.get('nodes', 0)} people in "
            f"{baseline.get('components', 0)} group(s).")


# ---------------------------------------------------------------------------
# The overview
# ---------------------------------------------------------------------------

def tier_counts(engine):
    """Evidenced links by tier. Predicted links are not evidence and are not
    counted, whether or not they are overlaid on the graph."""
    tiers = {"corroborated": 0, "single_source": 0}
    if engine.graph is not None:
        for _u, _v, data in engine.graph.edges(data=True):
            tier = data.get("tier")
            if tier in tiers:
                tiers[tier] += 1
    return tiers


def overview(engine):
    """The Overview tab: five key figures and four one-paragraph findings."""
    stats = engine.stats()
    tiers = tier_counts(engine)

    cards = [
        (stats.get("nodes", 0), "Entities in network"),
        (stats.get("edges", 0), "Evidenced links"),
        (tiers["corroborated"], "Corroborated by 2+ sources"),
        (tiers["single_source"], "Single-source (unverified)"),
        (stats.get("components", 0), "Connected groups"),
    ]

    n_proposals = len(engine.merge_candidates)
    n_merged = resolved_count(engine)
    if n_proposals == 0 and n_merged == 0:
        resolution = "No duplicate identities detected — every record looks distinct."
    else:
        resolution = (
            f"{n_merged} identit{'y has' if n_merged == 1 else 'ies have'} been resolved "
            f"from multiple records. {n_proposals} more proposal(s) await review."
        )

    steps = (engine.disruption or {}).get("steps", [])
    effect = (engine.disruption or {}).get("set_effect")
    if steps and effect:
        names = ", ".join(s["node"] for s in steps)
        disruption = (
            f"Removing {names} would split the network from "
            f"{effect['before']['components']} group(s) into {effect['after']['components']}, "
            f"cutting the largest group from {effect['before']['largest_component']} to "
            f"{effect['after']['largest_component']} people."
        )
    else:
        disruption = "Not enough structure yet to compute a disruption set."

    flagged = low_visibility_brokers(engine.role_map)
    if flagged:
        brokers = "Flagged: " + "; ".join(
            f"{name} (brokerage {data['betweenness_pct']:.0%} vs. visibility "
            f"{data['degree_pct']:.0%})" for name, data in flagged
        )
    else:
        brokers = "None flagged — no one shows the brokerage/visibility mismatch."

    found = engine.leads or []
    if found:
        top = found[0]
        leads = (
            f"{len(found)} possible unrecorded link(s). Strongest: {top['u']} — {top['v']} "
            f"(share {top['common_count']} associates, Adamic-Adar {top['adamic_adar']:.2f})."
        )
    else:
        leads = "No predicted links above the significance threshold."

    return {
        "cards": [{"value": value, "label": label} for value, label in cards],
        "resolution": resolution,
        "disruption": disruption,
        "brokers": brokers,
        "leads": leads,
    }


# ---------------------------------------------------------------------------
# The case report
# ---------------------------------------------------------------------------
#
# A report line is a list of runs, (text, bold). Neither front end is handed
# markup: names in these lines come from case files, CSVs and model output,
# and a line that arrived as HTML would render whatever markup such a name
# happened to contain. A newline inside a run is a line break.

REPORT_FOOTER = (
    "Generated by FIR Network Analysis System — synthetic/demo data only. "
    "Confidence scores are heuristic priors, not calibrated probabilities. "
    "Predicted leads and behavioural linkages are hypotheses for further "
    "investigation, not findings."
)


def _plain(text):
    return [(text, False)]


def report_sections(engine, cases):
    """The printable Case Intelligence Report, section by section.

    An empty section is kept, with no lines: the page prints "Nothing to
    report." under it, for the same reason the dossier prints its empty
    sections: a missing heading cannot be told apart from a check nobody ran.
    """
    sections = []

    lines = []
    for case in cases or []:
        accused = ", ".join(a.get("name", "") for a in case.get("accused", []))
        victims = ", ".join(v.get("name", "") for v in case.get("victims", []))
        lines.append([
            (f"FIR {case.get('fir_number')}", True),
            (f" ({case.get('year')}) — {case.get('police_station')}, {case.get('district')} · "
             f"Sections: {', '.join(case.get('sections_of_law', [])) or 'none recorded'}\n"
             f"Accused: {accused or 'none'}  |  Victims: {victims or 'none'}", False),
        ])
    sections.append(("Cases on File", lines))

    lines = []
    if engine.model is not None:
        for entity in sorted(engine.model.store.canonical_entities(),
                             key=lambda e: e.canonical_name):
            other = sorted(entity.aliases - {entity.canonical_name})
            line = [(entity.canonical_name, True), (f" ({entity.entity_type})", False)]
            if other:
                line.append((f" — also recorded as: {', '.join(other)}", False))
            for kind in ("phone", "account"):
                values = entity.identifier_values(kind)
                if values:
                    line.append((f" — {kind}: {', '.join(sorted(values))}", False))
            lines.append(line)
    sections.append(("Resolved Identities", lines))

    lines = []
    if engine.graph is not None and engine.model is not None:
        edges = sorted(engine.graph.edges(data=True), key=lambda e: -e[2].get("confidence", 0))
        for u, v, data in edges:
            if data.get("tier") == "hypothesis":
                continue
            sources = ", ".join(engine.model.ledger.sources_for_pair(u, v))
            lines.append([
                (f"{u} — {v}", True),
                (f": {data.get('relation', 'linked')} · "
                 f"confidence {data.get('confidence', 0):.2f} "
                 f"({TIER_LABEL.get(data.get('tier'), data.get('tier'))}) · sources: {sources}",
                 False),
            ])
    sections.append(("Evidenced Links", lines))

    lines = []
    steps = (engine.disruption or {}).get("steps", [])
    effect = (engine.disruption or {}).get("set_effect")
    for step in steps:
        lines.append([
            ("Remove ", False), (step["node"], True),
            (f": network splits into {step['components_after']} group(s), largest group "
             f"{step['largest_component_after']} people (fragmentation +{step['gain']:.3f}).",
             False),
        ])
    if effect:
        lines.append(_plain(
            f"Combined effect of removing all {len(steps)}: "
            f"{effect['before']['components']} group(s) → {effect['after']['components']}; "
            f"largest group {effect['before']['largest_component']} → "
            f"{effect['after']['largest_component']}."
        ))
    sections.append(("Network Disruption Analysis", lines))

    lines = [[
        (name, True),
        (f": brokerage percentile {data['betweenness_pct']:.0%} vs. "
         f"visibility (direct-contact) percentile {data['degree_pct']:.0%} — "
         f"{data['degree']} direct link(s).", False),
    ] for name, data in low_visibility_brokers(engine.role_map)]
    sections.append(("Low-Visibility Brokers", lines))

    lines = [_plain(describe_lead(lead)) for lead in (engine.leads or [])[:8]]
    sections.append(("Investigative Leads (unconfirmed)", lines))

    lines = [
        _plain(f"FIR {link['fir_a']} ↔ FIR {link['fir_b']} (similarity {link['score']:.0%}): "
               + "; ".join(link["reasons"]))
        for link in (engine.case_links or [])
    ]
    sections.append(("Possible Linked Case Series", lines))

    return [{"title": title, "lines": [[list(run) for run in line] for line in body]}
            for title, body in sections]


def report(engine, cases, now=None):
    """The whole report: title, when it was generated, sections, footer."""
    now = now or datetime.now()
    return {
        "title": "Case Intelligence Report",
        "generated": f"Generated {now.strftime('%d %b %Y, %H:%M')}",
        "sections": report_sections(engine, cases),
        "footer": REPORT_FOOTER,
    }


def runs_to_html(line):
    """A report line as Qt rich text, escaped."""
    out = []
    for text, bold in line:
        body = (str(text).replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace("\n", "<br>").replace(" ", "&nbsp;"))
        out.append(f"<b>{body}</b>" if bold else body)
    return "".join(out)
