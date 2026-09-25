"""
Derivation: turns the raw stored sources into entities and assertions.

The raw layer (cases, ingested records, manual links) is the source of truth
on disk; entities and assertions are DERIVED from it on every load. Only the
analyst's decisions (accepted/rejected merges, link verifications) are
persisted on top.

The model is therefore lossless. An old cases.json loads with an empty
decision set and reproduces the same graph, and any merge is undone by
deleting a decision rather than by repairing records.
"""

from core.entity import EntityStore
from core.assertions import Assertion, AssertionLedger
from analytics.geospatial import colocation_assertions


class DerivedModel:
    def __init__(self, store, ledger, isolated_names, entity_types, case_index):
        self.store = store
        self.ledger = ledger
        self.isolated_names = isolated_names
        self.entity_types = entity_types
        self.case_index = case_index

    def canonical_name(self, name):
        return self.store.canonical_name_for(name)

    def canonical_entity_types(self):
        """Entity types keyed by canonical display name, for the graph."""
        out = {}
        for entity in self.store.canonical_entities():
            out[entity.canonical_name] = entity.entity_type
        return out

    def canonical_isolated(self):
        return sorted({self.canonical_name(n) for n in self.isolated_names})

    def canonical_case_index(self):
        """FIR membership keyed by canonical display name. When resolution
        merged two case-derived spellings into one identity, this is the
        union of both FIR lists, so filtering to a FIR still finds someone
        recorded under either spelling."""
        out = {}
        for name, firs in self.case_index.items():
            out.setdefault(self.canonical_name(name), set()).update(firs)
        return {name: sorted(firs) for name, firs in out.items()}


def _case_source_ref(case):
    return f"FIR {case.get('fir_number', '?')}"


def _case_method(case):
    """Cases extracted from a scanned document by the LLM get a lower
    confidence method than ones typed in from the file by an operator."""
    if case.get("extraction_method") == "ai":
        return "ai_extraction"
    return "structured_field"


def derive(cases=None, unlinked_people=None, manual_links=None,
           ingested_records=None, person_details_extra=None):
    store = EntityStore()
    ledger = AssertionLedger()
    isolated_names = set()
    case_index = {}
    # Everyone a case names as a party to the offence. Kept so that a person
    # who ends up with no link at all can still be put on the graph; see the
    # sweep at the end of this function.
    case_people = set()

    cases = cases or []
    ingested_records = ingested_records or []

    # -- cases ---------------------------------------------------------------
    for case in cases:
        source_ref = _case_source_ref(case)
        method = _case_method(case)
        year = str(case.get("year", "")).strip()

        accused = [a["name"].strip() for a in case.get("accused", []) if a.get("name")]
        victims = [v["name"].strip() for v in case.get("victims", []) if v.get("name")]
        complainant = (case.get("complainant") or {}).get("name", "").strip()
        complainant_address = (case.get("complainant") or {}).get("address", "").strip()

        for name in accused + victims:
            identifiers = {}
            if name == complainant and complainant_address:
                identifiers["address"] = complainant_address
            store.upsert(name, "person", identifiers=identifiers, source_ref=source_ref)
            case_index.setdefault(name, set()).add(case.get("fir_number", "?"))
            case_people.add(name)

        if complainant and complainant not in victims:
            store.upsert(complainant, "person",
                         identifiers={"address": complainant_address} if complainant_address else {},
                         source_ref=source_ref)
            case_index.setdefault(complainant, set()).add(case.get("fir_number", "?"))

        for i in range(len(accused)):
            for j in range(i + 1, len(accused)):
                ledger.add(Assertion(
                    subject=accused[i], predicate="co-accused", object=accused[j],
                    source_type="fir", source_ref=source_ref, method=method,
                    timestamp=year or None,
                    locator="Accused list",
                    attributes={"sections": case.get("sections_of_law", [])},
                ))

        for a in accused:
            for v in victims:
                ledger.add(Assertion(
                    subject=a, predicate="accused-victim", object=v,
                    source_type="fir", source_ref=source_ref, method=method,
                    timestamp=year or None,
                    locator="Accused/victim lists",
                    attributes={"sections": case.get("sections_of_law", [])},
                ))

    # -- manually added standalone people ------------------------------------
    for entry in (unlinked_people or []):
        name = entry[0] if isinstance(entry, (list, tuple)) else entry
        if not name:
            continue
        store.upsert(name, "person", source_ref="manual")
        isolated_names.add(name)

    # -- analyst-drawn links --------------------------------------------------
    for link in (manual_links or []):
        if len(link) < 2:
            continue
        u, v = link[0], link[1]
        relation = link[2] if len(link) > 2 else "associate"
        store.upsert(u, "person", source_ref="manual")
        store.upsert(v, "person", source_ref="manual")
        ledger.add(Assertion(
            subject=u, predicate=relation, object=v,
            source_type="manual", source_ref="Link Mode",
            method="analyst", locator="Drawn by analyst",
        ))

    # -- profile fields the analyst filled in --------------------------------
    for name, extra in (person_details_extra or {}).items():
        identifiers = {}
        if extra.get("phone"):
            identifiers["phone"] = _clean_phone(extra["phone"])
        if extra.get("address"):
            identifiers["address"] = extra["address"].strip()
        aliases = extra.get("aliases") or ""
        entity = store.upsert(name, "person", identifiers=identifiers, source_ref="profile")
        if entity is not None and aliases:
            for alias in str(aliases).replace(";", ",").split(","):
                alias = alias.strip()
                if alias:
                    entity.aliases.add(alias)

    # -- ingested records ----------------------------------------------------
    for record in ingested_records:
        source_type = record.get("source_type", "unknown")
        source_ref = record.get("source_file", "unknown")
        method = "ai_text_extraction" if source_type == "unstructured_text" else "csv_row"

        for entity_spec in record.get("entities", []):
            name = (entity_spec.get("name") or "").strip()
            if not name:
                continue
            attributes = entity_spec.get("attributes") or {}
            identifiers = {}
            if attributes.get("phone_number"):
                identifiers["phone"] = _clean_phone(attributes["phone_number"])
            if attributes.get("account"):
                identifiers["account"] = str(attributes["account"]).strip()
            store.upsert(
                name, entity_spec.get("type", "person"),
                identifiers=identifiers, source_ref=source_ref,
                attributes={k: v for k, v in attributes.items()
                            if k not in ("phone_number", "account")},
            )

        for event in record.get("events", []):
            u, v = event.get("from"), event.get("to")
            if not u or not v:
                continue
            attributes = event.get("attributes") or {}
            row = attributes.get("row")
            ledger.add(Assertion(
                subject=u, predicate=event.get("relation", "linked"), object=v,
                source_type=source_type, source_ref=source_ref, method=method,
                timestamp=event.get("timestamp"),
                locator=f"row {row}" if row else "",
                attributes=attributes,
            ))

    # Tower co-location is a cross-record correlation (which pairs of pings
    # land near each other in space and time), so it runs as a pass over
    # everything ingested rather than inline in the per-record loop above.
    for assertion in colocation_assertions(ingested_records):
        ledger.add(assertion)

    # -- people a case names but nothing links -------------------------------
    #
    # A case with a single accused and no victims produces no assertion at all:
    # every case-derived claim is *between* two people (co-accused,
    # accused-victim), so one person alone generates none. Without this sweep
    # that person was created in the entity store and indexed against their
    # FIR, then absent from the graph and from every analysis built on it. The
    # sample data hides it, because every case there names two or more accused.
    #
    # The sweep runs last, after every source: a lone accused may still be
    # linked by a CDR or a transaction, and anyone linked by any source is not
    # isolated. Complainants are excluded. They are recorded as entities but
    # are not parties to the offence, and putting every complainant on the
    # canvas changes what the graph claims.
    linked = set()
    for assertion in ledger.all():
        linked.add(assertion.subject)
        linked.add(assertion.object)
    for name in case_people:
        if name not in linked:
            isolated_names.add(name)

    ledger.set_resolver(store.canonical_name_for)
    entity_types = {e.canonical_name: e.entity_type for e in store.canonical_entities()}
    case_index = {name: sorted(firs) for name, firs in case_index.items()}

    return DerivedModel(store, ledger, isolated_names, entity_types, case_index)


def _clean_phone(value):
    digits = "".join(ch for ch in str(value) if ch.isdigit())
    # Indian numbers are commonly written with a 91/0 prefix; normalise to the
    # bare 10-digit subscriber number so the same handset matches across sources.
    if len(digits) > 10:
        digits = digits[-10:]
    return digits or str(value).strip()
