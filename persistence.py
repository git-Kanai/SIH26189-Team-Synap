"""
Persistence. Everything the app can create or edit (cases, standalone
people, extra profile fields, manually-drawn links) lives in one JSON
file on disk, loaded at startup and rewritten after every change.
"""

import datetime
import os
import re
import json

from graph_model import load_sample_cases

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
DATA_FILE = os.path.join(DATA_DIR, "cases.json")

# Photos live in their own JSON index + folder, separate from cases.json,
# since they're keyed by person name rather than case and shouldn't bloat
# or risk corrupting the case data on every write.
PHOTOS_DIR = os.path.join(DATA_DIR, "photos")
PHOTOS_FILE = os.path.join(DATA_DIR, "photos.json")
SOURCES_DIR = os.path.join(DATA_DIR, "sources")

# Fingerprint captures follow the same shape as photos, with their own index
# and folder kept out of cases.json, but are keyed by case number rather than
# person name. This is demo-only storage: every print in it is a consenting
# team member's own capture, tagged to a fictional case number, never a
# real subject's biometric. Store-only for now; matching is a later feature.
FINGERPRINTS_DIR = os.path.join(DATA_DIR, "fingerprints")
FINGERPRINTS_FILE = os.path.join(DATA_DIR, "fingerprints.json")

# Call recordings and their transcripts. A transcript is a raw source, the
# record of what was said, rather than derived state, so it is persisted. It
# stays out of cases.json for the same reasons photos do: it is bulky, it is
# keyed independently, and it should not be rewritten on every case edit.
RECORDINGS_DIR = os.path.join(DATA_DIR, "recordings")
TRANSCRIPTS_FILE = os.path.join(DATA_DIR, "transcripts.json")


def _slugify(name):
    """Turns a person's name into a safe filename stem, e.g.
    'Anil Sharma' -> 'anil_sharma'."""
    slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return slug or "person"


def load_photos():
    """name -> relative path (under data/) of that person's stored photo."""
    if os.path.exists(PHOTOS_FILE):
        try:
            with open(PHOTOS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save_photos(photos):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp_path = PHOTOS_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(photos, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, PHOTOS_FILE)


def load_fingerprints():
    """case number -> relative path (under data/) of the fingerprint capture
    filed against that case."""
    if os.path.exists(FINGERPRINTS_FILE):
        try:
            with open(FINGERPRINTS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save_fingerprint(case_no, src_path):
    """Copies the capture at src_path into data/fingerprints/, named after
    the case number, and records it in the index. Returns the relative path
    that was stored. Overwrites any earlier capture filed under this case."""
    os.makedirs(FINGERPRINTS_DIR, exist_ok=True)
    ext = os.path.splitext(src_path)[1].lower() or ".png"
    slug = _slugify(case_no)
    dest_name = f"{slug}{ext}"
    dest_path = os.path.join(FINGERPRINTS_DIR, dest_name)
    with open(src_path, "rb") as fsrc, open(dest_path, "wb") as fdst:
        fdst.write(fsrc.read())

    fingerprints = load_fingerprints()
    rel_path = os.path.join("fingerprints", dest_name)
    fingerprints[case_no] = rel_path
    tmp_path = FINGERPRINTS_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(fingerprints, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, FINGERPRINTS_FILE)
    return rel_path


def load_transcripts():
    """The list of call transcripts on file, newest last.

    Each entry:
        {"id", "title", "audio", "case_no", "person",
         "language", "transcript", "translation", "summary", "created_at"}

    `case_no` and `person` are each optional and independent: a recording can
    be filed against a case, against a person, against both, or against
    neither while it is still being worked out.
    """
    if os.path.exists(TRANSCRIPTS_FILE):
        try:
            with open(TRANSCRIPTS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError):
            pass
    return []


def save_transcripts(transcripts):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp_path = TRANSCRIPTS_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(transcripts, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, TRANSCRIPTS_FILE)


def save_recording(src_path, title):
    """Copies a call recording into data/recordings/ and returns its relative
    path. The stored name carries a counter so two recordings with the same
    title do not overwrite each other."""
    os.makedirs(RECORDINGS_DIR, exist_ok=True)
    ext = os.path.splitext(src_path)[1].lower() or ".mp3"
    stem = _slugify(title) or "recording"
    name = f"{stem}{ext}"
    n = 2
    while os.path.exists(os.path.join(RECORDINGS_DIR, name)):
        name = f"{stem}_{n}{ext}"
        n += 1
    with open(src_path, "rb") as fsrc:
        with open(os.path.join(RECORDINGS_DIR, name), "wb") as fdst:
            fdst.write(fsrc.read())
    return os.path.join("recordings", name)


def add_transcript(record):
    """Appends one transcript record and returns it, with `id` and
    `created_at` filled in."""
    transcripts = load_transcripts()
    record = dict(record)
    record.setdefault("created_at", datetime.datetime.now().isoformat(timespec="seconds"))
    existing = {t.get("id") for t in transcripts}
    n = len(transcripts) + 1
    while f"t{n}" in existing:
        n += 1
    record["id"] = f"t{n}"
    transcripts.append(record)
    save_transcripts(transcripts)
    return record


if __name__ == "__main__":
    # Nothing in the UI hooks into this yet; it is the way to file a capture.
    # Usage: python persistence.py <case_no> <path_to_fingerprint_image>
    import sys

    if len(sys.argv) != 3:
        print("Usage: python persistence.py <case_no> <path_to_fingerprint_image>")
        raise SystemExit(1)

    case_no, src_path = sys.argv[1], sys.argv[2]
    if not os.path.exists(src_path):
        print(f"No such file: {src_path}")
        raise SystemExit(1)

    stored_at = save_fingerprint(case_no, src_path)
    print(f"Filed under case {case_no!r} -> data/{stored_at}")


def load_data():
    """Loads the persisted app state. On first run, with no data file on
    disk yet, it seeds from the built-in sample dataset and writes that
    out, so the file is the single source of truth from then on."""
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            data.setdefault("cases", [])
            data.setdefault("unlinked_people", [])
            data.setdefault("person_details_extra", {})
            data.setdefault("manual_links", [])
            data.setdefault("ingested_records", [])
            # Analyst decisions layered on top of the raw sources: accepted or
            # rejected identity merges, and confirmed/rejected links. A file
            # written before these existed simply loads with none, and rebuilds
            # to exactly the graph it always produced.
            decisions = data.setdefault("decisions", {})
            decisions.setdefault("merges", [])
            decisions.setdefault("verifications", [])
            return data
        except (json.JSONDecodeError, OSError):
            pass  # fall through and reseed rather than crash on a corrupt file

    data = {
        "cases": load_sample_cases(),
        "unlinked_people": [],
        "person_details_extra": {},
        "manual_links": [],
        "ingested_records": [],
        "decisions": {"merges": [], "verifications": []},
    }
    save_data(data)
    return data


def save_data(data):
    """Atomic write (write to a temp file, then replace) so a crash or
    power loss mid-write can't leave cases.json half-written/corrupt."""
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp_path = DATA_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, DATA_FILE)
