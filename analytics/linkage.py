"""
Crime linkage: connecting cases that share no people.

Standard graph analysis links cases through shared individuals. Serial
offending is often visible before any name repeats: the same combination of
offence sections, the same police station, a consistent interval. Behavioural
crime linkage is an established forensic practice built on that idea, that an
offender's method is itself an identifier.

The output is deliberately narrow: case pairs that are behaviourally similar
AND have no person in common. A pair that already shares an accused is linked
by evidence and needs no algorithm; a pair that matches on method alone is a
hypothesis worth investigator time.
"""

import re

SECTION_WEIGHT = 0.60
STATION_WEIGHT = 0.20
DISTRICT_WEIGHT = 0.10
RECENCY_WEIGHT = 0.10

REPORT_THRESHOLD = 0.40


def normalize_section(section):
    """'120B IPC' and ' 120b ' are the same section."""
    text = re.sub(r"\b(ipc|crpc|bns|bnss)\b", "", str(section).lower())
    return re.sub(r"[^a-z0-9]", "", text).upper()


def case_signature(case):
    sections = {normalize_section(s) for s in case.get("sections_of_law", [])}
    sections.discard("")
    year = str(case.get("year", "")).strip()
    return {
        "fir": case.get("fir_number", "?"),
        "sections": sections,
        "station": (case.get("police_station") or "").strip().lower(),
        "district": (case.get("district") or "").strip().lower(),
        "year": int(year) if year.isdigit() else None,
        "people": _people_in(case),
    }


def _people_in(case):
    names = set()
    for key in ("accused", "victims"):
        for person in case.get(key, []):
            if person.get("name"):
                names.add(person["name"].strip())
    complainant = (case.get("complainant") or {}).get("name", "").strip()
    if complainant:
        names.add(complainant)
    return names


def _jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def compare_cases(sig_a, sig_b):
    section_overlap = sig_a["sections"] & sig_b["sections"]
    score = SECTION_WEIGHT * _jaccard(sig_a["sections"], sig_b["sections"])

    same_station = sig_a["station"] and sig_a["station"] == sig_b["station"]
    same_district = sig_a["district"] and sig_a["district"] == sig_b["district"]
    if same_station:
        score += STATION_WEIGHT
    if same_district:
        score += DISTRICT_WEIGHT

    gap = None
    if sig_a["year"] and sig_b["year"]:
        gap = abs(sig_a["year"] - sig_b["year"])
        if gap <= 3:
            score += RECENCY_WEIGHT * (1 - gap / 3)

    reasons = []
    if section_overlap:
        reasons.append(f"Shared offence sections: {', '.join(sorted(section_overlap))}")
    if same_station:
        reasons.append("Same police station")
    elif same_district:
        reasons.append("Same district")
    if gap is not None and gap <= 3:
        reasons.append(f"{gap} year(s) apart")

    return round(score, 4), reasons, section_overlap


def link_cases(cases, threshold=REPORT_THRESHOLD, only_unlinked=True):
    """Ranked behaviourally-similar case pairs.

    With only_unlinked=True (the default) pairs sharing any person are dropped:
    those are already connected by evidence, so method similarity adds nothing
    to them.
    """
    signatures = [case_signature(c) for c in (cases or [])]
    results = []

    for i in range(len(signatures)):
        for j in range(i + 1, len(signatures)):
            sig_a, sig_b = signatures[i], signatures[j]
            shared_people = sig_a["people"] & sig_b["people"]
            if only_unlinked and shared_people:
                continue

            score, reasons, overlap = compare_cases(sig_a, sig_b)
            if score < threshold or not overlap:
                continue

            results.append({
                "fir_a": sig_a["fir"],
                "fir_b": sig_b["fir"],
                "score": score,
                "shared_sections": sorted(overlap),
                "shared_people": sorted(shared_people),
                "reasons": reasons,
            })

    results.sort(key=lambda r: -r["score"])
    return results


def to_recommendations(links, max_items=4):
    items = []
    for link in links[:max_items]:
        priority = "High" if link["score"] >= 0.7 else "Medium"
        items.append({
            "priority": priority,
            "score": link["score"],
            "entity": f"FIR {link['fir_a']}",
            "title": f"Possible linked series: FIR {link['fir_a']} ↔ FIR {link['fir_b']}",
            "justification": (
                f"No shared individuals, but method similarity {link['score']:.0%}: "
                + "; ".join(link["reasons"]) + "."
            ),
            "action": (
                f"Compare the case files for FIR {link['fir_a']} and FIR {link['fir_b']} "
                f"for a common offender or modus operandi; check whether either has "
                f"unidentified accused."
            ),
        })
    return items
