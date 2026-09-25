"""
The roster: who is in the case file at all, and how each of them got there.

Both functions answer the same question from different angles: one keyed by
name for looking a person up, one as a flat list for filling a table, and both
have to agree, which is why they live side by side rather than next to whichever
view needed one first.

The distinction they encode is easy to lose: a person can enter the system from
a **case**, where they have a role (Accused, Victim) and an FIR number, or from
an **ingested record**, where they have an entity type (Person, Phone, Company)
and a source file name. These are not the same kind of fact, and
`core.caserefs.is_fir_number` is what tells the two apart downstream. Flattening
them into one "source" column is what once put "financial_sample.csv" under a
person's list of FIRs.
"""


def entity_info(cases, ingested_records):
    """name -> [(role, fir_number_or_source_file), ...].

    Used to fill a subject's identity panel no matter where the click came
    from: a table row, a graph card, a search result. Ingested entities are
    included rather than being graph-only, tagged with their entity type and
    source file in place of a role and an FIR, so a phone number that appears
    in a CDR and nowhere else is still a thing the tool can talk about.
    """
    info = {}
    for case in cases or []:
        for accused in case["accused"]:
            info.setdefault(accused["name"], []).append(("Accused", case["fir_number"]))
        for victim in case.get("victims", []):
            info.setdefault(victim["name"], []).append(("Victim", case["fir_number"]))
    for record in ingested_records or []:
        for entity in record.get("entities", []):
            info.setdefault(entity["name"], []).append(
                (entity.get("type", "person").capitalize(), record["source_file"])
            )
    return info


def entity_rows(cases, unlinked_people=(), ingested_records=()):
    """One row per distinct entity: (name, role, fir_or_source).

    The shared row source for every entity list in the app, so two tables of
    the same people cannot drift apart. An entity already named in a case or
    among the unlinked people is **not** listed again for each file it appears
    in: the row says how this person first entered the case file, and a name
    repeated once per CSV would make the list longer without making it say
    more.
    """
    rows = []
    for case in cases or []:
        for accused in case["accused"]:
            rows.append((accused["name"], "Accused", case["fir_number"]))
        for victim in case.get("victims", []):
            rows.append((victim["name"], "Victim", case["fir_number"]))
    for name, role in unlinked_people or []:
        rows.append((name, role, "Unlinked"))

    seen = {row[0] for row in rows}
    for record in ingested_records or []:
        for entity in record.get("entities", []):
            if entity["name"] in seen:
                continue
            rows.append((entity["name"],
                         entity.get("type", "person").capitalize(),
                         record["source_file"]))
            seen.add(entity["name"])
    return rows


def name_taken(name, *, entity_info, graph=None):
    """Whether a hand-added person would collide with someone already on file.

    An entity's ID is derived from its name alone, so adding a second "Anil
    Sharma" does not create a second person. It silently folds the new
    details into the existing one. Refusing the name is the only honest
    answer.
    """
    return name in entity_info or (graph is not None and name in graph)


def add_person(raw, person):
    """Record a hand-added person in the raw sources.

    `raw` holds the case file's own lists (`cases`, `unlinked_people`,
    `person_details_extra`) and is changed in place, so the caller persists
    exactly what it holds. A person linked to an FIR is written into that
    case, as the accused or a victim; anyone else joins the unlinked people,
    which is what hides them whenever a case filter is active.

    Returns False when `person["fir"]` names no case on file, having changed
    nothing.
    """
    name, role, fir = person["name"], person["role"], person.get("fir")
    if fir:
        case = next((c for c in raw["cases"] if c["fir_number"] == fir), None)
        if case is None:
            return False
        entry = {"name": name, "relation": person.get("notes") or "Added manually"}
        case.setdefault("accused" if role == "Accused" else "victims", []).append(entry)
    else:
        raw["unlinked_people"].append((name, role))

    raw["person_details_extra"][name] = {
        "address": person.get("address") or None,
        "phone": person.get("phone") or None,
        "aliases": person.get("aliases") or None,
        "notes": person.get("notes") or None,
    }
    return True


def link_exists(manual_links, u, v):
    """Whether the analyst has already asserted a link between u and v."""
    return any({a, b} == {u, v} for a, b, *_ in manual_links or [])
