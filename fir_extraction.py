"""
FIR image/PDF -> language model -> structured case dict.

Importable form of test_extraction.py, for the GUI's "Open FIR" flow: same
schema, same prompt and same defensive JSON parsing, wrapped as a function
with no CLI or __main__, so MainWindow can call extract_case_from_image()
directly.

The provider, the model and the key come from `ai_providers` and are set from
inside the app (Tools -> AI Provider and Key). Nothing here imports a vendor
SDK, so this module loads whether or not one is installed.
"""

import os

import ai_providers

# ---------------------------------------------------------------------------
# Schema mirrors the case dict shape CaseDialog.get_data() produces, so the
# result can be passed straight into CaseDialog(case=...) with no reshaping.
#
# It is a plain JSON-Schema dict rather than a vendor schema object: Gemini can
# enforce it directly, and the other providers get it as a prompt-level
# contract. See ai_providers.generate_json().
# ---------------------------------------------------------------------------

_PERSON = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "relation": {"type": "string"},
    },
    "required": ["name", "relation"],
}

CASE_SCHEMA = {
    "type": "object",
    "properties": {
        "fir_number": {"type": "string"},
        "district": {"type": "string"},
        "police_station": {"type": "string"},
        "year": {"type": "string"},
        "sections_of_law": {"type": "array", "items": {"type": "string"}},
        "complainant": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "address": {"type": "string"},
            },
            "required": ["name", "address"],
        },
        "accused": {"type": "array", "items": _PERSON},
        "victims": {"type": "array", "items": _PERSON},
    },
    "required": [
        "fir_number", "district", "police_station", "year",
        "sections_of_law", "complainant", "accused", "victims",
    ],
}

PROMPT = """You are reading a First Information Report (FIR) — an Indian
police complaint document, possibly handwritten, and possibly spanning
multiple pages if given as a PDF. Extract the structured fields into
JSON matching the given schema exactly, combining information from all
pages into a single case record.

Rules:
- If a field is illegible or not present on the document, use "Unknown"
  for strings, or an empty list for arrays. Never invent information.
- "relation" for each accused/victim is a short note on their role or
  connection to the case (e.g. "Son of complainant", "Unknown accused",
  "Complainant / Victim") — read this from context, don't guess wildly.
- sections_of_law should list each penal code section mentioned
  (e.g. "420 IPC", "506 IPC").
- Return ONLY the JSON object. No commentary, no markdown fences.
"""

_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}


def extract_case_from_image(file_path: str) -> dict:
    """Sends a FIR file (image OR PDF) to the configured model and returns a
    case dict shaped exactly like CaseDialog expects. PDFs are sent as-is:
    Gemini and Claude read them with native vision, no rasterization needed.

    Raises RuntimeError if no provider/key is configured or the call fails,
    ValueError for an unsupported extension, and json.JSONDecodeError if the
    model's response cannot be parsed as JSON. The GUI catches these and
    offers a retry or manual entry instead of crashing.
    """
    ai_providers.require_ready()

    ext = os.path.splitext(file_path)[1].lower()
    mime_type = _MIME_TYPES.get(ext)
    if mime_type is None:
        raise ValueError(f"Unsupported file type: {ext} (expected .png/.jpg/.jpeg/.webp/.pdf)")

    with open(file_path, "rb") as f:
        file_bytes = f.read()

    return ai_providers.generate_json(
        PROMPT,
        json_schema=CASE_SCHEMA,
        temperature=0.1,
        attachment=(file_bytes, mime_type),
    )
