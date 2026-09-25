"""Test data that the shipped case file deliberately does not contain.

Shared by the API suite, the browser suite and the sandbox server, so the one
duplicate identity every resolution check needs is defined once.
"""


def with_identity_variants(data):
    """Give a copy of the case file a duplicate identity to resolve.

    The shipped `data/cases.json` contains no name variants at all, so its
    review queue is empty and the resolution endpoints have nothing to act on.
    That is a property of the demo dataset, not of the resolver, so the fixture
    adds the one thing the queue needs rather than editing the demo data: a
    second spelling of a person already on file, sharing their phone number.

    "A. Sharma" against "Anil Sharma" is the canonical case the resolver was
    built for: an initialised forename plus a shared identifier, which
    Fellegi-Sunter scores well past the strong threshold.
    """
    data["decisions"] = {"merges": [], "verifications": []}
    data["cases"].append({
        "fir_number": "77/26",
        "date": "2026-02-11",
        "year": "2026",
        "police_station": "Bidhannagar",
        "district": "North 24 Parganas",
        "sections_of_law": ["420 IPC"],
        "complainant": {"name": "Suite Fixture", "address": "Not a real address"},
        "accused": [{"name": "A. Sharma", "relation": "Unknown"}],
        "victims": [],
        "summary": "Synthetic case, added in memory so the review queue is non-empty.",
    })
    extra = data.setdefault("person_details_extra", {})
    extra["Anil Sharma"] = dict(extra.get("Anil Sharma", {}), phone="9876500001")
    extra["A. Sharma"] = dict(extra.get("A. Sharma", {}), phone="9876500001")
