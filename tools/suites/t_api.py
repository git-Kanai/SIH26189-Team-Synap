"""The HTTP surface's own behaviour: mutations, the tri-state, and errors.

`web/conformance.py` checks that the API says what the desktop says. This
covers the questions conformance cannot, because they write: does a merge
decision persist as a *decision*, does a mutation bump the version that
invalidates cached projections, and does anything derived ever get written back
into the source data.

Every test here runs against an **in-memory copy** of the case file. Nothing
touches data/cases.json, which is the demo dataset and is not a fixture.
"""
import copy
import json
import os
import sys

from _bootstrap import DEMO, OUT  # noqa: F401

import persistence
from fastapi.testclient import TestClient
from web.api import main as api
from web.api.session import EngineSession

failures = []


def check(label, condition, extra=""):
    print(("  ok   " if condition else "  FAIL ") + label + (f"  {extra}" if extra else ""))
    if not condition:
        failures.append(label)


class Sandbox:
    """A session over an in-memory copy of the case file.

    `EngineSession` takes its load and save as arguments precisely so this is
    possible without a temp directory or a patched module path.
    """

    def __init__(self, mutate_data=None):
        self.data = copy.deepcopy(persistence.load_data())
        if mutate_data:
            mutate_data(self.data)
        self.saved = []

    def load(self):
        return self.data

    def save(self, data):
        # Record what would have hit disk, so the invariant can be asserted on
        # the exact bytes rather than on the live object.
        self.saved.append(copy.deepcopy(data))


def with_sandbox(sandbox):
    """Point the app at a sandbox. The module-level session models a
    one-process, one-case-file server (see web/api/session.py), so a test swaps
    it rather than the app growing an injection seam it has no other use
    for."""
    api.SESSION = EngineSession(load=sandbox.load, save=sandbox.save)
    return TestClient(api.app)


RAW_KEYS = {"cases", "unlinked_people", "person_details_extra", "manual_links",
            "ingested_records", "decisions"}


sys.path.insert(0, os.path.join(DEMO, "tools"))
# The one duplicate identity the review queue needs; shared with the browser
# suite and the sandbox server.
from fixtures import with_identity_variants  # noqa: E402

print("\n== the case filter tri-state over HTTP ==")
box = Sandbox()
client = with_sandbox(box)
firs = client.get("/api/overview").json()["firs"]

everything = client.get("/api/graph").json()
nothing = client.get("/api/graph?cases=").json()
just_one = client.get(f"/api/graph?cases={firs[0]}").json()

check("no ?cases shows every case", len(everything["nodes"]) > 0,
      f"{len(everything['nodes'])} nodes")
check("?cases= shows nothing at all", len(nothing["nodes"]) == 0,
      f"{len(nothing['nodes'])} nodes")
check("?cases=<fir> shows a subset",
      0 < len(just_one["nodes"]) < len(everything["nodes"]),
      f"{len(just_one['nodes'])} of {len(everything['nodes'])}")

print("\n== the confidence filter composes with it, not replaces it ==")
loose = client.get("/api/graph?min_confidence=0.0").json()
tight = client.get("/api/graph?min_confidence=0.96").json()
both = client.get(f"/api/graph?min_confidence=0.96&cases={firs[0]}").json()
check("a higher floor keeps fewer edges", len(tight["edges"]) < len(loose["edges"]),
      f"{len(tight['edges'])} vs {len(loose['edges'])}")
check("the two filters compose", len(both["nodes"]) <= len(tight["nodes"]),
      f"{len(both['nodes'])} <= {len(tight['nodes'])}")

print("\n== hypotheses are display-only ==")
plain = client.get("/api/graph").json()
overlaid = client.get("/api/graph?hypotheses=true").json()
predicted = [e for e in overlaid["edges"] if e.get("tier") == "hypothesis"]
check("overlay adds predicted edges", len(overlaid["edges"]) > len(plain["edges"]),
      f"+{len(overlaid['edges']) - len(plain['edges'])}")
check("they are tiered as hypotheses", len(predicted) > 0, f"{len(predicted)} edges")
check("they do not change centrality",
      client.get("/api/analytics/roles").json() ==
      client.get("/api/analytics/roles?hypotheses=true").json())

print("\n== a merge decision is recorded as a decision ==")
box = Sandbox(with_identity_variants)
client = with_sandbox(box)
candidates = client.get("/api/resolution/candidates").json()
check("clearing decisions surfaces the review queue", len(candidates) > 0,
      f"{len(candidates)} candidates")

version_before = client.get("/api/health").json()["data_version"]
target = candidates[0]
response = client.post("/api/resolution/decide", json={
    "id_a": target["id_a"], "id_b": target["id_b"], "decision": "accepted"})
check("accepting returns ok", response.status_code == 200, str(response.status_code))
check("the version bumped, invalidating cached projections",
      client.get("/api/health").json()["data_version"] > version_before)

saved = box.saved[-1]
merges = saved["decisions"]["merges"]
check("the decision persisted", len(merges) == 1, json.dumps(merges[0])[:80] if merges else "")
check("  -> as accepted", merges and merges[0]["decision"] == "accepted")
check("  -> with the score that justified it", merges and "score" in merges[0],
      f"{merges[0].get('score'):.2f} bits" if merges else "")

check("the two names now resolve to one entity",
      len({e["canonical_name"] for e in client.get("/api/entities").json()
           if e["name"] in (target["name_a"], target["name_b"])}) == 1)

print("\n== derived state is never written back ==")
check("only raw sources and decisions were saved",
      set(saved.keys()) <= RAW_KEYS,
      ", ".join(sorted(set(saved.keys()) - RAW_KEYS)) or "clean")
serialised = json.dumps(saved)
for leaked in ("betweenness", "covert_ratio", "fragmentation", "tier",
               "eigenvector", "role"):
    check(f"  -> no {leaked!r} in the saved file", f'"{leaked}"' not in serialised)

print("\n== rejecting is equally reversible ==")
box = Sandbox(with_identity_variants)
client = with_sandbox(box)
candidates = client.get("/api/resolution/candidates").json()
before = len(candidates)
target = candidates[0]
client.post("/api/resolution/decide", json={
    "id_a": target["id_a"], "id_b": target["id_b"], "decision": "rejected"})
after = client.get("/api/resolution/candidates").json()
check("a rejected pair leaves the queue", len(after) == before - 1,
      f"{before} -> {len(after)}")
check("and is recorded, not forgotten",
      box.saved[-1]["decisions"]["merges"][0]["decision"] == "rejected")

print("\n== verifying a link ==")
box = Sandbox()
client = with_sandbox(box)
edges = client.get("/api/graph").json()["edges"]
edge = next(e for e in edges if e.get("tier") != "hypothesis")
response = client.post("/api/links/verify",
                       json={"u": edge["u"], "v": edge["v"], "state": "confirmed"})
check("verify returns ok", response.status_code == 200, str(response.status_code))
verified = client.get("/api/evidence", params={"u": edge["u"], "v": edge["v"]}).json()
check("analyst confirmation outranks every automated method",
      all(a["effective_confidence"] == 1.0 for a in verified["assertions"]
          if not a["is_hypothesis"]))
check("the verification persisted as a decision",
      len(box.saved[-1]["decisions"]["verifications"]) == 1)

print("\n== adding a case re-derives rather than patching ==")
box = Sandbox()
client = with_sandbox(box)
before_nodes = len(client.get("/api/graph").json()["nodes"])
new_case = {
    "fir_number": "99/26", "date": "2026-01-05", "police_station": "Test PS",
    "district": "Test", "sections_of_law": ["420 IPC"],
    "complainant": {"name": "Test Complainant", "address": "Nowhere"},
    "accused": [{"name": "Brand New Suspect", "relation": "Unknown"}],
    "victims": [], "summary": "synthetic row for the suite",
}
response = client.post("/api/cases", json={"case": new_case})
check("adding a case returns ok", response.status_code == 200, str(response.status_code))
after_nodes = len(client.get("/api/graph").json()["nodes"])
check("the new person appears in the graph", after_nodes == before_nodes + 1,
      f"{before_nodes} -> {after_nodes}")
check("the FIR joins the case filter",
      "99/26" in client.get("/api/overview").json()["firs"])
check("a case without an FIR number is refused",
      client.post("/api/cases", json={"case": {"accused": []}}).status_code == 422)

print("\n== errors say what is actually wrong ==")
box = Sandbox()
client = with_sandbox(box)
missing = client.get("/api/entities/Nobody At All/dossier")
check("an unknown subject does not 500", missing.status_code in (200, 404),
      str(missing.status_code))
no_path = client.get("/api/path", params={"source": "Nobody", "target": "Nowhere"})
check("no path is a 404, not an empty 200", no_path.status_code == 404)
check("  -> and blames the filter, not the data",
      "confidence filter" in no_path.json()["detail"])
bad_layout = client.get("/api/graph?layout=nonsense")
check("an unknown layout is refused", bad_layout.status_code == 422,
      str(bad_layout.status_code))
no_evidence = client.get("/api/evidence", params={"u": "Nobody", "v": "Nowhere"})
check("a pair with no evidence is a 404", no_evidence.status_code == 404)

print("\n== what the canvas asks for ==")
box = Sandbox()
client = with_sandbox(box)
whole = client.get("/api/graph").json()
degree = {n["name"]: n["degree"] for n in whole["nodes"]}
with_photo = [n["name"] for n in whole["nodes"] if n["has_photo"]]
check("has_photo is set only where a photo will be served",
      all(client.get(f"/api/photos/{name}").status_code == 200 for name in with_photo),
      ", ".join(with_photo) or "none on file")
check("a name without a photo is a 404, not an empty image",
      client.get(f"/api/photos/{next(n for n in degree if n not in with_photo)}").status_code == 404)
check("a path that escapes the photos folder is refused",
      client.get("/api/photos/..%2F..%2Fcases.json").status_code == 404)

hub = max(degree, key=degree.get)
ego_view = client.get("/api/ego", params={"root": hub, "depth": 1}).json()
check("ego cards keep their whole-network degree",
      all(n["degree"] == degree[n["name"]] for n in ego_view["nodes"]),
      f"{hub}: {degree[hub]} links")
check("  -> and the banner figures add up",
      ego_view["ego"]["shown"] + ego_view["ego"]["hidden"] == ego_view["ego"]["total"])
check("an unknown layout on the ego route is refused",
      client.get("/api/ego", params={"root": hub, "layout": "nope"}).status_code == 422)

pinned_name = whole["nodes"][0]["name"]
pinned = client.post("/api/graph/view",
                     json={"layout": "organic", "known": {pinned_name: [0.123, -0.456]}}).json()
spot = next(n for n in pinned["nodes"] if n["name"] == pinned_name)
check("a dragged position survives a re-layout", (spot["x"], spot["y"]) == (0.123, -0.456),
      f"{pinned_name} at ({spot['x']}, {spot['y']})")
radial = client.post("/api/graph/view",
                     json={"layout": "radial", "root": hub, "depth": 2}).json()
centre = next(n for n in radial["nodes"] if n["name"] == hub)
check("radial centres on the explore root",
      abs(centre["x"]) < 1e-6 and abs(centre["y"]) < 1e-6,
      f"({centre['x']}, {centre['y']})")

print("\n== the shell's panels, as the desktop words them ==")
import shutil
import struct
import tempfile
import zlib

import ai_providers
from core import casefile

box = Sandbox()
client = with_sandbox(box)
view = client.get("/api/overview").json()
check("overview carries the Cases button's words",
      view["case_filter_label"] == "All Cases", view["case_filter_label"])
check("  -> and the status segment's",
      view["case_filter_status"] == f"all {len(view['firs'])} cases", view["case_filter_status"])
nothing = client.get("/api/overview?cases=").json()
check("an empty selection is worded as nothing, in both",
      (nothing["case_filter_label"], nothing["case_filter_status"])
      == ("No cases selected", "no cases selected"))
check("overview says which AI is behind the features", isinstance(view["ai_status"], str)
      and view["ai_status"] != "")

fir = view["firs"][0]
detail = client.get("/api/cases/detail", params={"fir": fir}).json()
case = next(c for c in box.data["cases"] if c["fir_number"] == fir)
check("case detail fields are core.casefile's",
      [[f["label"], f["value"], f["mono"]] for f in detail["fields"]]
      == [list(f) for f in casefile.case_fields(case)])
check("  -> and it lists the people the case names",
      {p["name"] for p in detail["people"]}
      >= {a["name"] for a in case["accused"]}, str([p["name"] for p in detail["people"]]))
check("  -> with no scanned document on file", detail["has_source"] is False)
check("an unknown FIR is a 404",
      client.get("/api/cases/detail", params={"fir": "0/00"}).status_code == 404)
check("asking for a missing document explains why",
      "created manually" in client.get("/api/cases/source", params={"fir": fir}).json()["detail"])

nodes = client.get("/api/nodes").json()
graph_now = client.get("/api/graph").json()
check("/api/nodes lists the projection without a layout",
      [n["name"] for n in nodes] == sorted(n["name"] for n in graph_now["nodes"]))

links = client.get("/api/evidence/links").json()
check("the evidence table has a row per link", len(links) == len(graph_now["edges"]),
      f"{len(links)} rows")
check("  -> strongest first",
      [row["confidence"] for row in links] == sorted((r["confidence"] for r in links), reverse=True))
check("  -> each with a status and its sources",
      all(row["status"] and (row["sources"] or row["tier"] == "hypothesis") for row in links))

facts = client.get("/api/analytics/overview").json()
check("overview: five key figures", len(facts["cards"]) == 5)
check("overview: four findings, worded",
      all(isinstance(facts[k], str) and facts[k] for k in ("resolution", "disruption", "brokers", "leads")))
headline = client.get("/api/analytics/disruption/summary").json()["text"]
check("the disruption headline is a sentence", headline.startswith(("Removing", "Not enough", "Current")),
      headline[:60])
ranked = client.get("/api/analytics/bridges").json()
check("bridges come strongest first",
      [b["betweenness"] for b in ranked] == sorted((b["betweenness"] for b in ranked), reverse=True),
      ", ".join(b["name"] for b in ranked))

printed = client.get("/api/report").json()
check("the report has every section",
      [s["title"] for s in printed["sections"]][0] == "Cases on File"
      and len(printed["sections"]) == 7)
check("  -> its lines are text runs, not markup",
      all(isinstance(run, list) and len(run) == 2 and isinstance(run[1], bool)
          for s in printed["sections"] for line in s["lines"] for run in line))

years = [s["year"] for s in client.get("/api/analytics/timeline").json()["slices"]]
early = client.post("/api/graph/view", json={"layout": "organic", "year": years[0]}).json()
check("the canvas can show one year's network",
      early["year"] == years[0]
      and len(early["nodes"]) == len(client.get(f"/api/analytics/timeline/{years[0]}").json()["nodes"]),
      f"{years[0]}: {len(early['nodes'])} entities")
check("  -> an unknown year is a 404",
      client.post("/api/graph/view", json={"year": 1900}).status_code == 404)
absent = next((n["name"] for n in graph_now["nodes"]
               if n["name"] not in {m["name"] for m in early["nodes"]}), None)
if absent:
    check("  -> exploring from someone that year never knew is a 404",
          client.post("/api/graph/view", json={"year": years[0], "root": absent}).status_code == 404)

print("\n== cases: create, edit, rename ==")
box = Sandbox()
client = with_sandbox(box)
firs = [c["fir_number"] for c in box.data["cases"]]
template = copy.deepcopy(box.data["cases"][1])
check("creating a number already on file is refused",
      client.post("/api/cases", json={"case": template, "create": True}).status_code == 409)
renamed = dict(template, fir_number="55/55")
response = client.post("/api/cases", json={"case": renamed, "original_fir": firs[1]})
check("an edit may correct the FIR number", response.status_code == 200, response.text[:80])
saved = [c["fir_number"] for c in box.saved[-1]["cases"]]
check("  -> in place, not moved to the end", saved[1] == "55/55" and firs[1] not in saved,
      str(saved))
check("renaming onto another case is refused",
      client.post("/api/cases", json={"case": dict(template, fir_number=firs[0]),
                                      "original_fir": "55/55"}).status_code == 409)
check("editing a case that is not on file is a 404",
      client.post("/api/cases", json={"case": template, "original_fir": "0/00"}).status_code == 404)
sparse = client.post("/api/cases", json={"case": {"fir_number": " 61/26 "}})
stored = next(c for c in box.saved[-1]["cases"] if c["fir_number"] == "61/26")
check("a sparse case is completed, not stored half-formed",
      sparse.status_code == 200 and stored["accused"] == [] and stored["complainant"]["name"] == "",
      str(stored)[:90])
expired = client.post("/api/cases", json={"case": {"fir_number": "62/26"}, "source_token": "gone"})
check("an expired document token saves the case and says so",
      expired.status_code == 200 and "expired" in (expired.json()["warning"] or ""))

print("\n== people and links: raw sources only ==")
box = Sandbox()
client = with_sandbox(box)
fir = box.data["cases"][0]["fir_number"]
added = client.post("/api/people", json={"name": "  Web Person ", "role": "Victim", "fir": fir,
                                         "phone": "98300"})
check("a person can be added into a case", added.status_code == 200, added.text[:80])
victims = next(c for c in box.saved[-1]["cases"] if c["fir_number"] == fir)["victims"]
check("  -> as a victim of that FIR, name trimmed",
      victims[-1] == {"name": "Web Person", "relation": "Added manually"})
check("  -> and their details, blanks as null",
      box.saved[-1]["person_details_extra"]["Web Person"]
      == {"address": None, "phone": "98300", "aliases": None, "notes": None})
check("  -> and they are on the graph",
      "Web Person" in {n["name"] for n in client.get("/api/graph").json()["nodes"]})
count = len(box.saved)
check("the same name again is refused",
      client.post("/api/people", json={"name": "Web Person"}).status_code == 409)
check("so is an FIR that is not on file",
      client.post("/api/people", json={"name": "Nobody New", "fir": "0/00"}).status_code == 404)
check("  -> and neither refusal wrote anything", len(box.saved) == count)
check("a blank name is refused", client.post("/api/people", json={"name": "  "}).status_code == 422)
client.post("/api/people", json={"name": "Loose Person", "role": "Accused"})
check("a person with no case joins the unlinked people",
      list(box.saved[-1]["unlinked_people"][-1]) == ["Loose Person", "Accused"])

names = sorted(n["name"] for n in client.get("/api/graph").json()["nodes"])
a, b = "Loose Person", "Web Person"
check("a link to someone not on file is refused",
      client.post("/api/links", json={"u": a, "v": "Nobody At All"}).status_code == 404)
check("a link from someone to themselves is refused",
      client.post("/api/links", json={"u": a, "v": a}).status_code == 422)
drawn = client.post("/api/links", json={"u": a, "v": b, "relation": " "})
check("Link Mode writes a manual link", drawn.status_code == 200
      and box.saved[-1]["manual_links"][-1] == [a, b, "associate"])
edge = next((e for e in client.get("/api/graph").json()["edges"] if {e["u"], e["v"]} == {a, b}), None)
check("  -> which the ledger reads as the analyst's own assertion",
      edge is not None and edge["confidence"] == 1.0, str(edge)[:80])
check("a confirmed lead refuses a link already drawn",
      client.post("/api/links", json={"u": b, "v": a, "unique": True}).status_code == 409)
check("Link Mode does not", client.post("/api/links", json={"u": b, "v": a}).status_code == 200)
check("nothing derived reached the file", set(box.saved[-1]) <= RAW_KEYS,
      str(sorted(set(box.saved[-1]) - RAW_KEYS)))

print("\n== undoing a merge ==")
box = Sandbox(with_identity_variants)
client = with_sandbox(box)
proposal = client.get("/api/resolution/candidates").json()[0]
client.post("/api/resolution/decide",
            json={"id_a": proposal["id_a"], "id_b": proposal["id_b"], "decision": "accepted"})
merged = client.get("/api/resolution/resolved").json()
check("an accepted merge is listed as resolved",
      [m["name"] for m in merged] == ["Anil Sharma"] and "phone: 9876500001" in merged[0]["identifiers"],
      str(merged))
undone = client.post("/api/resolution/undo", json={"name": "Anil Sharma"})
check("it can be undone", undone.status_code == 200)
check("  -> by deleting the decision",
      not any(d["decision"] == "accepted" for d in box.saved[-1]["decisions"]["merges"]))
check("  -> leaving two identities again", client.get("/api/resolution/resolved").json() == []
      and len(client.get("/api/resolution/candidates").json()) == 1)
check("undoing what is not merged is a 404",
      client.post("/api/resolution/undo", json={"name": "Anil Sharma"}).status_code == 404)
check("a second opinion on a pair not in the queue is a 404",
      client.post("/api/ai/adjudicate", json={"id_a": "e_x", "id_b": "e_y"}).status_code == 404)

print("\n== uploads land in the data folder, never elsewhere ==")
scratch = tempfile.mkdtemp(prefix="cna-api-")
saved_paths = (persistence.DATA_DIR, persistence.PHOTOS_DIR, persistence.PHOTOS_FILE,
               persistence.SOURCES_DIR, ai_providers.SETTINGS_FILE)
saved_ai = dict(ai_providers._state)
saved_env_key = ai_providers.env_key_for
try:
    shutil.copytree(persistence.PHOTOS_DIR, os.path.join(scratch, "photos"))
    shutil.copy2(persistence.PHOTOS_FILE, os.path.join(scratch, "photos.json"))
    persistence.DATA_DIR = scratch
    persistence.PHOTOS_DIR = os.path.join(scratch, "photos")
    persistence.PHOTOS_FILE = os.path.join(scratch, "photos.json")
    persistence.SOURCES_DIR = os.path.join(scratch, "sources")
    ai_providers.SETTINGS_FILE = os.path.join(scratch, "ai_settings.json")

    box = Sandbox()
    client = with_sandbox(box)
    types = client.get("/api/sources/types").json()
    check("the import dialog's source types come from ingestion",
          [t["key"] for t in types] == ["cdr_csv", "financial_csv", "unstructured_text"])
    with open(os.path.join(DEMO, "information", "cdr_tower_sample.csv"), "rb") as f:
        csv_bytes = f.read()
    preview = client.post("/api/sources/preview/file",
                          params={"source_type": "cdr_csv", "filename": r"C:\fake\dir\towers.csv"},
                          content=csv_bytes, headers={"Content-Type": "text/csv"})
    record = preview.json()
    check("a CSV upload is previewed by its adapter",
          preview.status_code == 200 and record["source_type"] == "cdr_csv"
          and len(record["events"]) > 0, preview.text[:80])
    check("  -> under its own file name, path stripped", record.get("source_file") == "towers.csv",
          record.get("source_file"))
    check("  -> and nothing was added yet", len(box.saved) == 0)
    check("a financial CSV through the CDR adapter says what is missing",
          "missing required column" in client.post(
              "/api/sources/preview/file",
              params={"source_type": "cdr_csv", "filename": "fin.csv"},
              content=b"sender_account,receiver_account,amount\n1,2,3\n").json()["detail"])
    check("a file that is not a CSV is refused",
          client.post("/api/sources/preview/file",
                      params={"source_type": "cdr_csv", "filename": "x.exe"},
                      content=b"MZ").status_code == 422)
    committed = client.post("/api/sources", json={"record": record})
    check("confirming adds the record", committed.status_code == 200
          and box.saved[-1]["ingested_records"][-1]["source_file"] == "towers.csv")
    check("a record without lists is refused",
          client.post("/api/sources", json={"record": {"source_file": "x", "source_type": "cdr_csv",
                                                       "events": "nope"}}).status_code == 422)

    ai_providers.env_key_for = lambda _provider: (None, None)
    ai_providers._state.update(provider="gemini", key=None, key_source=None)
    check("free text needs a model, and says so",
          client.post("/api/sources/preview/text", json={"text": "A met B."}).status_code == 503)
    check("extraction needs a model, and says so",
          client.post("/api/ai/extract", params={"filename": "fir.pdf"},
                      content=b"%PDF-1.4").status_code == 503)
    check("extraction refuses a file it cannot read",
          client.post("/api/ai/extract", params={"filename": "fir.docx"},
                      content=b"PK").status_code == 422)
    providers = client.get("/api/ai/providers").json()
    check("the settings form lists every provider",
          [p["key"] for p in providers] == list(ai_providers.PROVIDER_ORDER))
    secret = "sk-suite-" + "x" * 24
    applied = client.post("/api/ai/settings",
                          json={"provider": "openai", "model": "gpt-4o", "api_key": secret})
    check("a key can be set for the session",
          applied.status_code == 200 and applied.json()["configured"]
          and applied.json()["key_source"] == "session")
    bodies = [applied.text, client.get("/api/ai/status").text, client.get("/api/overview").text,
              client.get("/api/ai/providers").text]
    check("  -> and no response ever carries it", all(secret not in body for body in bodies))
    with open(ai_providers.SETTINGS_FILE, encoding="utf-8") as f:
        remembered = f.read()
    check("  -> the provider is remembered, the key is not",
          '"openai"' in remembered and secret not in remembered)
    check("an unknown provider is refused",
          client.post("/api/ai/settings", json={"provider": "skynet"}).status_code == 422)
    forgot = client.post("/api/ai/forget").json()
    check("forgetting drops the key", forgot["configured"] is False and forgot["key_source"] is None)

    def png(w=2, h=2):
        raw = b"".join(b"\x00" + b"\x80\x40\x20" * w for _ in range(h))
        chunk = lambda kind, body: (struct.pack(">I", len(body)) + kind + body
                                    + struct.pack(">I", zlib.crc32(kind + body)))
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

    who = sorted(n["name"] for n in client.get("/api/graph").json()["nodes"]
                 if not n["has_photo"])[0]
    check("a photo that is not an image is refused",
          client.post(f"/api/photos/{who}", params={"filename": "x.png"},
                      content=b"<html>").status_code == 422)
    check("a photo for someone not on file is refused",
          client.post("/api/photos/Nobody At All", params={"filename": "x.png"},
                      content=png()).status_code == 404)
    saves = len(box.saved)
    stored_photo = client.post(f"/api/photos/{who}", params={"filename": "face.png"}, content=png())
    check("a photo can be attached", stored_photo.status_code == 200, stored_photo.text[:80])
    node = next(n for n in client.get("/api/graph").json()["nodes"] if n["name"] == who)
    check("  -> the card now has it, with a version",
          node["has_photo"] and node["photo_version"] == stored_photo.json()["photo_version"])
    served = client.get(f"/api/photos/{who}")
    check("  -> and serves it, unsniffed", served.status_code == 200 and served.content == png()
          and served.headers.get("x-content-type-options") == "nosniff")
    with open(persistence.PHOTOS_FILE, encoding="utf-8") as f:
        index = json.load(f)
    check("  -> indexed with a forward slash", index[who] == f"photos/{persistence._slugify(who)}.png",
          index[who])
    check("  -> and only in the photo index: the case file was not rewritten",
          len(box.saved) == saves)
finally:
    (persistence.DATA_DIR, persistence.PHOTOS_DIR, persistence.PHOTOS_FILE,
     persistence.SOURCES_DIR, ai_providers.SETTINGS_FILE) = saved_paths
    ai_providers._state.clear()
    ai_providers._state.update(saved_ai)
    ai_providers.env_key_for = saved_env_key
    shutil.rmtree(scratch, ignore_errors=True)

print("\n== the real case file was never opened for writing ==")
check("no save reached persistence.save_data",
      not os.path.exists(persistence.DATA_FILE + ".tmp"))

print()
if failures:
    print(f"{len(failures)} FAILED: " + "; ".join(failures))
    sys.exit(1)
print("ALL CHECKS PASSED")
