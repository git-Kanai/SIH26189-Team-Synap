"""
Geospatial correlation: tower-dump style physical co-location.

A real CDR "tower dump" ties every call to the cell tower that handled it. Two
phones connecting through the same or a nearby tower within a short window
places their owners in the same physical location at the same time, a standard
forensic technique for placing two people together even when they never call
each other or share any other recorded contact. The uncorroborated case is the
one this module reports: a pair with no call, no transaction and no case in
common, physically meeting anyway, evidences a relationship kept off the phone.

This reads the optional tower_id/tower_lat/tower_lon columns ingestion.py's CDR
adapter attaches to an event when a source provides them (information/
cdr_tower_sample.csv is a worked example). Distance is plain haversine rather
than a projection library: accurate enough at tower scale, and no mapping
dependency for a demo of this size.

There is deliberately no station gazetteer and no map projection here. An
earlier version carried approximate coordinates for named police stations so a
geographic scatter plot had something to draw; that plot was removed as
unreadable (see geospatial_view.py), and the hand-typed coordinates went with
it: they were presented as locations but carried no provenance.
"""

import math
from datetime import datetime

from core.assertions import Assertion

EARTH_RADIUS_KM = 6371.0
DEFAULT_MAX_DISTANCE_KM = 1.0
DEFAULT_MAX_MINUTES = 30
COLOCATION_METHOD = "tower_colocation"

TIMESTAMP_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d",
)

def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def _parse_timestamp(raw):
    if not raw:
        return None
    for fmt in TIMESTAMP_FORMATS:
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def location_pings(ingested_records):
    """Every (entity, time, lat, lon) ping recoverable from CDR events carrying
    tower coordinates.

    Only the CALLER is located, never the person called. A CDR's serving-cell
    field identifies the tower that handled the subscriber whose records were
    pulled; the other party to that call may be anywhere in the world. Placing
    the callee at the caller's tower manufactures meetings between people who
    were never in the same city, and the fabricated pings carry exactly the
    same real timestamps as the genuine ones.

    A real tower dump covering both parties arrives as two rows, one from each
    subscriber's records, and is handled correctly by that route.
    """
    pings = []
    for record in ingested_records or []:
        if record.get("source_type") != "cdr_csv":
            continue
        for event in record.get("events", []):
            attrs = event.get("attributes") or {}
            lat, lon = attrs.get("tower_lat"), attrs.get("tower_lon")
            if lat is None or lon is None:
                continue
            when = _parse_timestamp(event.get("timestamp"))
            if when is None:
                continue
            caller = event.get("from")
            if not caller:
                continue
            pings.append({
                "entity": caller, "time": when,
                "lat": float(lat), "lon": float(lon),
                "tower_id": attrs.get("tower_id"),
                "source_file": record["source_file"],
            })
    return pings


def find_colocations(ingested_records, max_distance_km=DEFAULT_MAX_DISTANCE_KM,
                     max_minutes=DEFAULT_MAX_MINUTES):
    """Pairs of DIFFERENT entities placed within max_distance_km of each other
    within max_minutes, from tower pings alone, regardless of whether the two
    ever called each other. That indifference to call history is deliberate."""
    pings = sorted(location_pings(ingested_records), key=lambda p: p["time"])

    results = []
    seen = set()
    for i in range(len(pings)):
        a = pings[i]
        for j in range(i + 1, len(pings)):
            b = pings[j]
            gap_minutes = (b["time"] - a["time"]).total_seconds() / 60.0
            if gap_minutes > max_minutes:
                break  # pings are time-sorted, so nothing later can qualify either
            if a["entity"] == b["entity"]:
                continue
            distance = haversine_km(a["lat"], a["lon"], b["lat"], b["lon"])
            if distance > max_distance_km:
                continue
            key = tuple(sorted((a["entity"], b["entity"]))) + (a["time"].isoformat(), b["time"].isoformat())
            if key in seen:
                continue
            seen.add(key)
            results.append({
                "a": a["entity"], "b": b["entity"],
                "distance_km": round(distance, 3),
                "gap_minutes": round(abs(gap_minutes), 1),
                "time_a": a["time"], "time_b": b["time"],
                "tower_id": a["tower_id"] or b["tower_id"],
                "source_file": a["source_file"],
            })
    results.sort(key=lambda r: (r["distance_km"], r["gap_minutes"]))
    return results


def colocation_assertions(ingested_records, max_distance_km=DEFAULT_MAX_DISTANCE_KM,
                          max_minutes=DEFAULT_MAX_MINUTES):
    """Co-location as evidence for the ledger. Confidence sits below a
    confirmed call (METHOD_CONFIDENCE["tower_colocation"]): a shared tower
    places two phones in the same area, not provably face to face."""
    assertions = []
    for event in find_colocations(ingested_records, max_distance_km, max_minutes):
        assertions.append(Assertion(
            subject=event["a"], predicate="co-located (tower)", object=event["b"],
            source_type="cdr_csv", source_ref=event["source_file"],
            method=COLOCATION_METHOD,
            timestamp=event["time_a"].strftime("%Y-%m-%d"),
            locator=f"tower {event['tower_id']}" if event["tower_id"] else "",
            attributes={"distance_km": event["distance_km"], "gap_minutes": event["gap_minutes"]},
        ))
    return assertions


def undocumented_colocations(colocation_events, ledger):
    """Filters raw colocation events down to the ones worth flagging:
    one entry per canonical pair (the closest/most significant instance), and
    only pairs with NO other kind of evidence connecting them.

    Without this, a pair who talk on the phone constantly and also happen to
    share a tower gets reported as an "undocumented meeting", which is false:
    their colocation is the phone call corroborating itself, not a separate,
    hidden contact. `ledger.for_pair` resolves through whatever identity merges
    are in effect, so this also correctly recognises two raw names that turned
    out to be the same resolved person."""
    best = {}
    for event in colocation_events:
        assertions = ledger.for_pair(event["a"], event["b"])
        if any(a.method != COLOCATION_METHOD for a in assertions):
            continue  # already linked some other way, so not a new finding

        a_name, b_name = ledger.resolve(event["a"]), ledger.resolve(event["b"])
        if not a_name or not b_name or a_name == b_name:
            continue
        key = tuple(sorted((a_name, b_name)))
        current = best.get(key)
        rank = (event["distance_km"], event["gap_minutes"])
        if current is None or rank < (current["distance_km"], current["gap_minutes"]):
            best[key] = event

    return sorted(best.values(), key=lambda e: (e["distance_km"], e["gap_minutes"]))


def to_recommendations(colocation_events, max_items=4):
    items = []
    for event in colocation_events[:max_items]:
        score = round(1.0 / (event["distance_km"] + 0.05), 2)
        items.append({
            "priority": "High" if event["distance_km"] < 0.3 else "Medium",
            "score": score,
            "entity": event["a"],
            "title": f"Undocumented physical meeting: {event['a']} — {event['b']}",
            "justification": (
                f"Phones for {event['a']} and {event['b']} were both recorded at "
                f"tower {event['tower_id'] or 'unknown'} within {event['gap_minutes']:.0f} "
                f"minute(s) of each other ({event['distance_km']:.2f} km apart) on "
                f"{event['time_a'].strftime('%Y-%m-%d')} — with no call or transaction "
                f"between them on record."
            ),
            "action": (
                f"Check for other undocumented contact between {event['a']} and "
                f"{event['b']}; a relationship kept off the phone is worth treating "
                f"as deliberate."
            ),
        })
    return items
