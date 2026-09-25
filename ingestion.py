"""
Multi-source data ingestion, Feature 1 (spec-aligned).

Adapter-based ingestion layer: each data source TYPE gets its own parser
that normalizes into ONE common schema:

    {
        "source_type": "cdr_csv" | "financial_csv" | "unstructured_text",
        "source_file": "<filename or short label>",
        "entities": [{"name": str, "type": str, "attributes": {...}}],
        "events":   [{"from": str, "to": str, "relation": str,
                       "timestamp": str | None, "attributes": {...}}],
    }

`events`, not a single static edge list, is the important choice here.
CDR/financial sources produce many interactions between the same two
people over time (calls, transactions), and the frequency-spike /
financial-outlier detection planned for Feature 5 needs that raw event
history, not one collapsed edge. The graph view collapses events per
pair for display; the full event list stays intact in the stored
records for analysis.

Demo covers 3 of the 7 spec-listed source types (structured: CDR CSVs,
financial transaction CSVs; unstructured: witness-statement-style free
text). Adding a new source later = writing one more normalize_*()
function that returns this same shape, with nothing else to change.

Entity types produced here: "person", "phone", "organization". Vehicle/
location follow the identical pattern once there is a live source for
them, and are not wired up in this pass. Note: the GUI's graph canvas
does not yet visually distinguish entity types (every block renders the
same regardless of node_type); that is a separate follow-up, not done here.
"""

import os
import csv
import json

# Only the free-text adapter uses a model, and it reaches it through
# ai_providers rather than a vendor SDK. This used to be an unconditional
# `from google import genai` at module scope, so CSV ingestion, which
# involves no AI whatsoever, could not be imported unless the Gemini package
# happened to be installed.
import ai_providers


# ---------------------------------------------------------------------------
# Adapter 1: CDR (Call Detail Record) CSV
# ---------------------------------------------------------------------------
#
# Expected columns (extra columns are ignored):
#   caller_name, caller_number, callee_name, callee_number, timestamp, duration_sec
#
# caller_name/callee_name may be blank (unknown caller); the phone
# number is used as the entity's name in that case, so every entity
# always has a usable display name.
#
# Optional: tower_id, tower_lat, tower_lon. A real CDR "tower dump" ties
# each call to the cell tower that handled it. When present, these feed
# analytics/geospatial.py's co-location detection (two phones at the same
# tower around the same time, whether or not they ever called each
# other). Absent entirely, everything behaves exactly as before.
#
# These columns describe the CALLER's serving cell only. The callee may be
# anywhere; nothing here locates them. See location_pings() in
# analytics/geospatial.py, which depends on that reading.

CDR_REQUIRED_COLUMNS = {"caller_number", "callee_number"}


def normalize_cdr_csv(path):
    filename = os.path.basename(path)
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError(f"{filename}: file appears to be empty.")
        missing = CDR_REQUIRED_COLUMNS - set(c.strip() for c in reader.fieldnames)
        if missing:
            raise ValueError(
                f"{filename}: missing required column(s): {', '.join(sorted(missing))}. "
                f"Expected at least: {', '.join(sorted(CDR_REQUIRED_COLUMNS))}."
            )

        entities = {}   # name -> entity dict, deduped
        events = []

        for row_num, row in enumerate(reader, start=2):
            caller_number = (row.get("caller_number") or "").strip()
            callee_number = (row.get("callee_number") or "").strip()
            if not caller_number or not callee_number:
                continue  # skip malformed row rather than fail the whole import

            caller_name = (row.get("caller_name") or "").strip() or caller_number
            callee_name = (row.get("callee_name") or "").strip() or callee_number

            for entity_name, number in ((caller_name, caller_number), (callee_name, callee_number)):
                if entity_name not in entities:
                    entities[entity_name] = {
                        "name": entity_name, "type": "phone",
                        "attributes": {"phone_number": number},
                    }

            attributes = {
                "duration_sec": (row.get("duration_sec") or "").strip() or None,
                "row": row_num,
            }
            tower_id = (row.get("tower_id") or "").strip()
            tower_lat = (row.get("tower_lat") or "").strip()
            tower_lon = (row.get("tower_lon") or "").strip()
            if tower_id:
                attributes["tower_id"] = tower_id
            if tower_lat and tower_lon:
                try:
                    attributes["tower_lat"] = float(tower_lat)
                    attributes["tower_lon"] = float(tower_lon)
                except ValueError:
                    pass  # malformed coordinates: keep the call, drop location

            events.append({
                "from": caller_name,
                "to": callee_name,
                "relation": "called",
                "timestamp": (row.get("timestamp") or "").strip() or None,
                "attributes": attributes,
            })

    return {
        "source_type": "cdr_csv",
        "source_file": filename,
        "entities": list(entities.values()),
        "events": events,
    }


# ---------------------------------------------------------------------------
# Adapter 2: Financial transaction CSV
# ---------------------------------------------------------------------------
#
# Expected columns (extra columns are ignored):
#   sender_name, sender_account, receiver_name, receiver_account,
#   amount, date, transaction_type
#
# Optional: sender_entity_type / receiver_entity_type columns
# ("person" or "organization"), defaulting to "person" if not given,
# since most financial CSVs do not tag this.

FIN_REQUIRED_COLUMNS = {"sender_account", "receiver_account", "amount"}


def normalize_financial_csv(path):
    filename = os.path.basename(path)
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError(f"{filename}: file appears to be empty.")
        missing = FIN_REQUIRED_COLUMNS - set(c.strip() for c in reader.fieldnames)
        if missing:
            raise ValueError(
                f"{filename}: missing required column(s): {', '.join(sorted(missing))}. "
                f"Expected at least: {', '.join(sorted(FIN_REQUIRED_COLUMNS))}."
            )

        entities = {}
        events = []

        for row_num, row in enumerate(reader, start=2):
            sender_acct = (row.get("sender_account") or "").strip()
            receiver_acct = (row.get("receiver_account") or "").strip()
            amount_raw = (row.get("amount") or "").strip()
            if not sender_acct or not receiver_acct or not amount_raw:
                continue

            try:
                amount = float(amount_raw.replace(",", ""))
            except ValueError:
                continue  # unparsable amount: skip the row, not the import

            sender_name = (row.get("sender_name") or "").strip() or sender_acct
            receiver_name = (row.get("receiver_name") or "").strip() or receiver_acct
            sender_type = (row.get("sender_entity_type") or "person").strip().lower()
            receiver_type = (row.get("receiver_entity_type") or "person").strip().lower()

            for entity_name, acct, etype in (
                (sender_name, sender_acct, sender_type),
                (receiver_name, receiver_acct, receiver_type),
            ):
                if entity_name not in entities:
                    entities[entity_name] = {
                        "name": entity_name,
                        "type": etype if etype in ("person", "organization") else "person",
                        "attributes": {"account": acct},
                    }

            events.append({
                "from": sender_name,
                "to": receiver_name,
                "relation": "transacted",
                "timestamp": (row.get("date") or "").strip() or None,
                "attributes": {
                    "amount": amount,
                    "transaction_type": (row.get("transaction_type") or "").strip() or "Unknown",
                    "row": row_num,
                },
            })

    return {
        "source_type": "financial_csv",
        "source_file": filename,
        "entities": list(entities.values()),
        "events": events,
    }


# ---------------------------------------------------------------------------
# Adapter 3: Unstructured text (witness statements, free-text notes)
# ---------------------------------------------------------------------------
# Same model-based approach as fir_extraction.py, but a different
# schema: generic entities + relationships rather than the FIR case
# shape, since witness statements do not map onto "accused/victim/FIR
# number" the way an actual FIR does.

ENTITY_RELATIONSHIP_SCHEMA = {
    "type": "object",
    "properties": {
        "entities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "type": {
                        "type": "string",
                        "enum": ["person", "phone", "vehicle", "organization", "location"],
                    },
                    "description": {"type": "string"},
                },
                "required": ["name", "type"],
            },
        },
        "relationships": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "from": {"type": "string"},
                    "to": {"type": "string"},
                    "relation": {"type": "string"},
                    "context": {"type": "string"},
                },
                "required": ["from", "to", "relation"],
            },
        },
    },
    "required": ["entities", "relationships"],
}

TEXT_PROMPT = """You are reading an unstructured investigative document —
a witness statement, informal note, or similar free text (not a formal
FIR). Extract every named entity and the relationships between them.

Rules:
- Entity types: "person", "phone" (phone numbers), "vehicle" (plate
  numbers/descriptions), "organization", "location".
- Only extract what's actually stated. Never invent people, numbers, or
  relationships not present in the text.
- "relation" should be a short phrase describing the connection as
  stated (e.g. "witnessed", "owns", "seen with", "works at").
- Return ONLY the JSON object. No commentary, no markdown fences.

Text:
---
{text}
---
"""


def normalize_unstructured_text(text, source_label="Pasted text"):
    if not text or not text.strip():
        raise ValueError("No text provided.")
    ai_providers.require_ready()

    parsed = ai_providers.generate_json(
        TEXT_PROMPT.format(text=text.strip()),
        json_schema=ENTITY_RELATIONSHIP_SCHEMA,
    )

    entities = [
        {
            "name": e["name"],
            "type": e.get("type", "person"),
            "attributes": {"description": e.get("description")} if e.get("description") else {},
        }
        for e in parsed.get("entities", []) if e.get("name")
    ]
    events = [
        {
            "from": r["from"],
            "to": r["to"],
            "relation": r.get("relation", "associate"),
            "timestamp": None,
            "attributes": {"context": r.get("context")} if r.get("context") else {},
        }
        for r in parsed.get("relationships", []) if r.get("from") and r.get("to")
    ]

    return {
        "source_type": "unstructured_text",
        "source_file": source_label,
        "entities": entities,
        "events": events,
    }


# ---------------------------------------------------------------------------
# Dispatch table: the GUI picks a source_type from this and calls the
# matching adapter. Adding a new adapter later = one more entry here.
# ---------------------------------------------------------------------------

SOURCE_TYPES = {
    "cdr_csv": {
        "label": "Call Detail Records (CSV)",
        "kind": "file",
        "adapter": normalize_cdr_csv,
    },
    "financial_csv": {
        "label": "Financial Transactions (CSV)",
        "kind": "file",
        "adapter": normalize_financial_csv,
    },
    "unstructured_text": {
        "label": "Unstructured Text (witness statement, notes)",
        "kind": "text",
        "adapter": normalize_unstructured_text,
    },
}
