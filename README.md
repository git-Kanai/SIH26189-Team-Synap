# Criminal Network Analysis

**A forensic intelligence tool for police investigators.** It takes the records a
department already holds (First Information Reports, call detail records, bank
statements, tower dumps, witness statements, photographs, call recordings) and
reconstructs the criminal network spread across all of them.

Built for Smart India Hackathon 2026 (problem statement **SIH26189**, *AI-Powered
Criminal Network Analysis System*) by team **Synap**.

It exists as a **desktop application** (PyQt5) and a **browser client**
(React/TypeScript), both driven by one shared Python engine.

---

## Table of contents

- [The idea in two sentences](#the-idea-in-two-sentences)
- [Quick start](#quick-start)
- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [The methods in detail](#the-methods-in-detail)
- [Project layout](#project-layout)
- [Testing](#testing)
- [Figures from the demo case file](#figures-from-the-demo-case-file)
- [What it deliberately does not do](#what-it-deliberately-does-not-do)
- [Technology](#technology)
- [Team](#team)

---

## The idea in two sentences

Two properties separate this from a program that draws graphs.

1. **Identities are resolved.** The same man recorded four different ways across
   four districts, as *Rakesh Adhikary*, *Rakesh Adhikari*, *R. Adhikary*, and a
   bare phone number, becomes **one entity**.
2. **Every link is an assertion, not a fact.** Each connection carries the
   source it came from, the method that produced it, and a confidence score. A
   link stated by an officer and a link guessed by an algorithm are not the same
   object, and the tool never pretends otherwise.

Everything else (disruption analysis, lead generation, the AI query layer)
stands on those two ideas.

---

## Quick start

**Requirements:** Python 3.10 or newer. Node 18+ only if you want the browser
client.

```bash
pip install -r requirements.txt
python fir_network_gui_modern.py
```

The two lines `PyQt5` and `networkx` are all the desktop app strictly needs.
Every AI feature works without any vendor SDK, because the provider layer falls
back to plain `urllib`. The rest of `requirements.txt` unlocks face matching,
OSINT, and the web version; each group is commented in that file.

**The API key is entered inside the app**, under *Tools → AI Provider and Key*
or <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>K</kbd>, and is held in memory for the
session only. It is never written to disk. `GEMINI_API_KEY`, `OPENAI_API_KEY`
and `ANTHROPIC_API_KEY` are also honoured if you prefer environment variables.

**The browser client** (on the `web` branch):

```bash
python -m uvicorn web.api.main:app --port 8000 --reload   # then open /docs
cd web/client && npm install && npm run dev               # http://localhost:5173
```

**First run of face matching** downloads the ArcFace model (about 280 MB) and
spends roughly 40 seconds compiling its dependencies. Do that once from a
terminal rather than from inside the app, or the dialog will appear to freeze:

```bash
python -c "import insightface; a=insightface.app.FaceAnalysis(name='buffalo_l'); a.prepare(ctx_id=-1)"
```

---

## What it does

### Getting evidence in

| Source | How it is read |
|---|---|
| **FIR photographs and PDFs** | A multimodal vision model reads the document directly. **There is no OCR stage.** |
| **Call detail records (CSV)** | Parsed into per-call events with timestamps and serving-cell towers |
| **Financial records (CSV)** | Parsed into per-transaction events with amounts |
| **Tower dumps (CSV)** | Same adapter as CDR, used for co-location analysis |
| **Witness statements, free text** | A model extracts named people and the relationships claimed between them |
| **Photographs** | Stored per entity, and comparable by face embedding |
| **Fingerprints** | Captured and filed against a case number |
| **Call recordings** | Transcribed, translated and summarised |
| **Email addresses** | Checked against 116 online platforms |

Cases can also be typed in by hand. Adding a new source type means writing one
`normalize_*()` function in `ingestion.py` and registering it. Nothing else in
the system needs to know.

### Making sense of it

- **Identity resolution.** Probabilistic record linkage proposes which records
  describe the same person. Nothing merges automatically; an analyst approves
  each merge and every merge is reversible.
- **Evidence ledger.** Every claim that two people are connected is stored with
  its source, method and confidence, then combined across sources.
- **Network graph.** The resolved, confidence-filtered network, drawn as an
  interactive canvas with five layouts.

### Finding things

- **Call volume spikes**, measured against *each pair's own baseline* rather
  than a global average
- **Financial outliers**, by Tukey's IQR fence over pooled transaction amounts
- **Tower co-location**, two phones at one tower inside a short window
- **Behavioural crime linkage**, matching separate cases on offence sections,
  station and timing, and reporting **only** pairs with no accused in common
- **Temporal analysis**, cumulative year slices plus conservative succession
  detection
- **Structural bridges**, people whose removal disconnects the network

### Acting on it

- **Key Player disruption.** Which set of arrests actually fragments the network.
- **Covert role analysis.** Finding brokers who deliberately keep few contacts.
- **Link prediction.** Connections the data implies but nobody recorded.
- **Ranked recommendations.** Every finding turned into a stated next action.

### Biometrics, audio and open sources

- **Face matching** using ArcFace 512-dimension embeddings, with cosine
  similarity against a 0.36 threshold
- **Fingerprint capture**, filed against a case number and linked to the person
  it belongs to
- **Call transcription**, returning the transcript **in the language actually
  spoken and in its own script** (Hindi in Devanagari, not romanised), plus an
  English translation and a summary. **Speakers are numbered, never named.** The
  model hears voices and does not know whose they are, so naming them would be
  inventing evidence.
- **OSINT**, enumerating which of 116 platforms an email address is registered
  on, streamed into a terminal-style console

### Output

- **Subject dossier**, a printable page for one person carrying every call,
  transaction, co-location, assertion and anomaly finding, each citing its
  source file
- **Case report**, the printable case-wide summary
- **Entity inspector**, around 30 derived fields per person
- **Analysis log**, one line per analysis per rebuild, including *nil* results,
  so you can tell the difference between "nothing found" and "nobody looked"
- **AI case analyst**, which answers questions from the assembled evidence only,
  cites the FIR or file behind every claim, and **cannot write data or merge an
  identity**

---

## How it works

### The central rule: raw sources in, everything else derived

```
PERSISTED                          DERIVED ON EVERY LOAD
────────────────────────           ──────────────────────────────
raw sources                  ──►   entities + assertions
  cases                              └─► resolved identities
  ingested records                        └─► graph
  manual links                                  └─► all analytics
analyst decisions            ──►
  merges, verifications
```

**Only two things are stored:** the raw sources, and the analyst's decisions.
Entities, the assertion ledger, the resolved identity map, the graph and every
analysis are rebuilt from scratch on each load.

This is why **every merge is reversible**. Undoing one deletes a decision rather
than repairing mangled data. It is also why the model could be introduced
without a data migration: an old case file loads with an empty decision set and
reproduces a byte-identical graph.

Derived state is never written back into `cases.json`.

### Data flow

1. **Sources** produce normalized records, whether a case typed into a form, a
   case extracted from an FIR image, or an ingested CSV or text file.
2. **`core/derive.py`** turns those into an **entity store** (every mention of a
   person, with the identifiers seen alongside it) and an **assertion ledger**
   (every claim that two entities are linked, with source, method and
   confidence).
3. **`core/resolution.py`** proposes which entities are the same person.
   Accepted merges are recorded as decisions and applied as a union-find over
   the store, never by rewriting the underlying records.
4. **`core/assertions.project_to_graph()`** collapses the ledger into a
   `networkx.Graph`, applying the confidence floor and the case filter.
5. **`core/engine.IntelligenceEngine`** owns all of the above plus the analytics.

### Two structural rules worth knowing

**Graph nodes are keyed by canonical display name, not entity ID.** A merge makes
several names resolve to one canonical name, so two cards visibly become one and
nothing else in the system needs to know entity IDs exist. Route any name
entering the system through `engine.canonical_name()`.

**An entity's ID derives from its name alone, never its type.** The CDR adapter
tags entities as type `phone` even when they are named after a person, so folding
type into the ID would split one person in two.

---

## The methods in detail

### Identity resolution: Fellegi–Sunter record linkage

Each comparable field contributes a weight in **bits**:

```
agreement     →  log2( m / u )
disagreement  →  log2( (1-m) / (1-u) )
```

where `m` is the probability the field agrees *given the records are the same
person*, and `u` the probability it agrees *by coincidence between two different
people*. **A field missing on either side contributes nothing** rather than
counting against the match. That is the standard treatment for missing data, and
it matters here because most FIR records carry a name and little else.

| Field | Agreement | Disagreement |
|---|---|---|
| phone | **+13.21** | −4.32 |
| account | +12.58 | −3.64 |
| name (phonetic) | +7.23 | −3.31 |
| address | +6.13 | −1.72 |
| name (fuzzy) | +5.82 | −2.72 |
| initials | +5.49 | −0.85 |
| shared context | +3.32 | −1.23 |

Weights are summed against a **1:100 prior**, since case files are small and
duplicate-prone, unlike a population register. **6.0 bits** puts a pair in the
review queue at roughly 39% probability; **14.0 bits** flags it as strong at
99.4%.

**Name comparison is tuned for Indian names** rather than using stock Soundex,
which is built for English orthography. `indic_phonetic_key()` folds the
transliteration variants that actually occur in police records: aspirated
consonants, sh/s, v/w, z/j, and vowel-length spellings. Dutta and Dutt,
Adhikary and Adhikari, Sharma and Sarma, Mohammed and Muhammad all collide.
**Blocking** keeps matching from scaling quadratically.

> The weights are tuned for small, duplicate-prone case files rather than a
> population register. They live in a single table (`FIELD_PARAMS`), so a
> department can recalibrate them against its own labelled data without
> touching anything else in the system.

### Evidence ledger

Confidence is set by **how a claim was obtained**:

| Method | Confidence |
|---|---|
| Analyst asserted | 1.00 |
| Structured record (CSV row) | 0.95 |
| Case file field | 0.90 |
| AI extraction, document | 0.70 |
| AI extraction, free text | 0.60 |
| Tower co-location | 0.55 |
| Inference | 0.35 |

Combination is **max within a source, noisy-OR across sources**:

```
combined = 1 − ∏ (1 − c)
```

A thousand call rows in one CSV is **one source saying one thing a thousand
times**, not a thousand witnesses, so the maximum is taken within a source. But
two mediocre *independent* sources should beat one good one, which is what the
noisy-OR across sources gives. Two sources at 0.70 and 0.60 combine to 0.88,
because the chance both are wrong is 0.30 × 0.40 = 0.12.

**Tiers follow from source count:** `corroborated` (2 or more independent
sources), `single_source`, and `hypothesis` (inference only). The canvas draws
them as **solid**, **dashed** and **dotted** lines.

An analyst can override. Confirming a link forces it to 1.00, rejecting it to
0.00.

### Key Player disruption: Borgatti

**KPP-Neg** greedily selects the *k*-node removal set that maximises
fragmentation:

```
F = 1 − Σ sᵢ(sᵢ−1) / n(n−1)
```

**KPP-Pos** selects the *k* nodes whose combined contacts cover the most of the
network. Both problems are NP-hard, and both are solved greedily.

The point is that **the best set is not the top-k individuals.** The
second-most-central person usually sits on the same paths as the first, so
removing both achieves little more than removing one.

### Covert roles: Morselli

Per Morselli's efficiency and security trade-off, criminal leaders deliberately
suppress their own degree, because every contact is an arrest risk. Raw degree
centrality therefore **systematically understates leadership**.

`covert_ratio` is the betweenness percentile minus the degree percentile. A
person ranking in the 90th percentile for brokerage but the 30th for contacts is
a low-visibility broker, and counting connections would never find them.

- **Degree** is the number of direct contacts.
- **Betweenness** is the share of all shortest routes in the network that pass
  through that person, computed by Brandes' algorithm in `O(V·E)` rather than a
  brute-force all-pairs sweep.

### Link prediction: Adamic–Adar

For every pair **not** already connected that shares at least two associates:

```
score = Σ  1 / log(degree(w))     for each shared associate w
```

The weighting is the whole point. Two people both knowing the local fixer proves
nothing, since of course they do. Two people both connected to a man who knows
only two others has no innocent explanation. On the demo data, sharing a
degree-2 contact is worth **1.443** against **0.514** for a degree-7 hub, nearly
three times as much.

Output is explicitly hypotheses. It is capped at 0.45 confidence, **below every
evidenced tier**, drawn dotted, and **never fed back** into centrality or the
next round of prediction.

### Tower co-location

Three rules matter, and the first was a real bug caught after it produced
plausible-looking nonsense.

1. **Only the caller is located.** A CDR's serving-cell field identifies the
   tower that handled the subscriber whose records were pulled. The other party
   may be anywhere. Pinging both sides fabricates meetings between people who
   were never in the same city, and does it convincingly, because the fake pings
   carry real timestamps.
2. **Co-location alone is not the finding.** Any pair that already has a call, a
   transaction or a shared case is dropped. That is the phone corroborating
   itself, not hidden contact.
3. Findings enter the ledger as real assertions at 0.55, so they raise combined
   confidence and appear on the graph, but sit below every evidenced tier.

### The AI layer

Three uses, all grounded.

- **Document extraction.** A vision model reads FIR scans and PDFs into typed
  case records.
- **Query.** `build_context()` serialises the evidence base into the prompt and
  instructs the model to answer only from it, citing the FIR or file behind each
  claim, and to distinguish single-source from corroborated links.
- **Merge adjudication.** The one place the model is asked for judgement rather
  than retrieval. It returns a written justification alongside its verdict, and
  still only ever produces a proposal for the analyst.

**Nothing in the AI layer writes data.** Calls run on a worker thread so the
window stays responsive.

Providers are Gemini, OpenAI, Anthropic, or **any OpenAI-compatible endpoint**,
which means Ollama, LM Studio, Groq or OpenRouter is a new entry in one table
and no new code. Capability differences are **declared, not discovered at
runtime**: OpenAI cannot take a PDF and only Gemini takes audio, so the provider
layer refuses with an actionable message rather than sending something the
endpoint will reject.

---

## Project layout

```
fir_network_gui_modern.py   MainWindow: menus, ribbon, tabs, mutation flows
│
├── core/                   the engine. Imports no PyQt5 and no HTTP.
│   ├── engine.py             IntelligenceEngine, owns everything below
│   ├── derive.py             raw sources into entity store + assertion ledger
│   ├── entity.py             the entity store and its union-find merges
│   ├── resolution.py         Fellegi–Sunter linkage, Indic phonetic key
│   ├── assertions.py         the evidence ledger, confidence combination
│   ├── subject.py            everything known about one person; risk_level()
│   ├── casefile.py           everything a case-wide panel says
│   ├── navigation.py         ego networks, path tracing with weakest link
│   ├── caserefs.py           FIR number handling, the tri-state case filter
│   ├── roster.py             who is in the case file and how they got there
│   └── face_match.py         ArcFace embeddings, run as a subprocess
│
├── analytics/
│   ├── disruption.py         Borgatti Key Player Problem
│   ├── roles.py              Morselli covert-role ratio
│   ├── leads.py              Adamic–Adar and Jaccard link prediction
│   ├── linkage.py            behavioural crime linkage
│   ├── temporal.py           year slices, succession detection
│   └── geospatial.py         tower co-location
│
├── ingestion.py            CSV and text adapters into one common record shape
├── analysis.py             spike and outlier detectors, recommendations
├── ai_providers.py         the one place the app talks to a model
├── ai_assistant.py         grounded querying and merge adjudication
├── fir_extraction.py       FIR image or PDF into a typed case record
├── call_transcription.py   audio into transcript, translation, summary
├── osint.py                holehe, driven programmatically over trio
├── persistence.py          atomic load and save; photos, prints, recordings
│
├── graph_view.py           the QGraphicsScene canvas
├── graph_layouts.py        five layouts, pure Python with no Qt
├── style.py                the palette and theme system
├── chrome.py               frameless window, ribbon, command palette
├── icons.py                SVG glyphs rendered through QtSvg
├── profile_view.py         the printable subject dossier
├── intelligence_views.py   the analysis tabs
│
├── web/                    (branch `web`)
│   ├── api/                FastAPI, 51 routes over the same engine
│   └── client/src/         React and TypeScript
│       ├── canvas/           a Canvas2D transliteration of graph_view.py
│       ├── commands.ts       one registry the ribbon, menus and Ctrl+K share
│       └── generated/        written from style.py, never hand-edited
│
├── tools/                  suites, snapshots, scaled servers
├── information/            sample FIRs, CSVs, and a clean demo case file
└── data/                   cases.json, the single source of truth
```

**The `core/` modules import no PyQt5 and must not start.** The web API imports
them directly. Anything that *computes* belongs there, not in a view and not in
a route, or the desktop and the browser will disagree about the same case file
while both look correct.

---

## Testing

```bash
python tools/run_suites.py                # 19 suites, 727 checks, ~95s
python tools/run_suites.py t_ui t_theme   # just these
python tools/engine_snapshot.py compare   # asserts no engine output moved
python web/conformance.py                 # API output matches desktop output
python tools/serve_scaled.py 25           # the API over 25x the demo data
```

This is deliberately **not** pytest. The suites drive a real `QApplication`,
take real font metrics off the Windows platform plugin, and assert things like
*"is this row tall enough for the text in it"*, which is where most of this
project's defects have actually been. Half assert; half print a report a human
reads. The runner also verifies `data/cases.json` is byte-identical after the
whole run.

`t_canvas` and `t_web_shell` drive the browser client in a real Chrome via
Playwright, and report SKIPPED where it is unavailable. `t_web_shell` builds a
real desktop `MainWindow` in a child process and holds the browser's ribbon,
menus, palette and shortcuts against it, so anything that adds a command to one
front end and not the other fails there.

---

## Figures from the demo case file

Produced by running the engine, not illustrative.

**Network:** 10 entities, 18 evidenced links.
**Ledger tiers:** 4 corroborated, 14 single-source, 0 hypothesis.

**Key Player disruption:**

| Arrests | Network fragmented |
|---|---|
| 1 | 22.2% |
| 2 | 60.7% |
| 3 | **85.7%** |
| 4 | 86.7% |
| 5 | 90.0% |

Three arrests fragment 86%, and the fourth adds under 1%. That knee is the
argument for searching removal *sets* rather than ranking individuals.

**Degree against betweenness**, two men with identical contact counts and very
different control:

| | Degree | Betweenness |
|---|---|---|
| Manoj Dutta | 7 | **0.424** |
| Rakesh Adhikary | 7 | 0.282 |

**Link prediction:** 10 candidate connections between people with no recorded
contact.

**Scale**, measured with disjoint copies of the demo data. Each figure is a
*full re-derivation*, not a cache refresh:

| Scale | Entities | Links | Rebuild + all analytics |
|---|---|---|---|
| 1x | 10 | 18 | 0.03 s |
| 5x | 49 | 203 | 0.11 s |
| 10x | 89 | 768 | 0.44 s |
| **25x** | **209** | **4,713** | **3.97 s** |

---

## What it deliberately does not do

Being explicit about this is the point. The tool's credibility rests on it.

- **Nothing merges automatically.** Identity resolution produces a review queue,
  never a decision.
- **The AI cannot write.** It reads the evidence base and answers; every
  mutation goes through a person.
- **Predictions never become evidence.** Link prediction and co-location
  findings are overlaid *after* analytics run, and are never fed back into
  centrality or the next round of prediction.
- **No station gazetteer, no map projection.** Hand-typed approximate
  coordinates presented as locations were a poor fit for a tool whose whole
  argument is that every claim states its provenance.
- **Complainants are not put on the graph.** They are entities, but not parties
  to the offence, and drawing them changes what the graph claims.
- **The API key is never written to disk.** It cannot leak through a backup, a
  screenshot of `data/`, or the archive this project is submitted as.

---

## Technology

| Layer | Technology |
|---|---|
| **Languages** | Python (22,700 lines), TypeScript (10,300 lines) |
| Engine | Python 3, NetworkX |
| Desktop | PyQt5, with a QGraphicsScene canvas (about 2,265 lines) |
| Backend | FastAPI, Uvicorn, Pydantic, 51 REST routes |
| Web client | React, TypeScript, Vite, a Canvas2D renderer (about 2,800 lines) |
| Web state | TanStack Query; IBM Plex Sans and Mono bundled, not fetched |
| AI | Gemini, OpenAI, Anthropic, or any OpenAI-compatible endpoint |
| Biometrics | InsightFace (SCRFD and ArcFace), ONNX Runtime |
| OSINT | Holehe, HTTPX, Trio |
| Storage | JSON with atomic writes, no database |
| Testing | 19 suites, 727 checks; Playwright against real Chrome |

### Branches

| Branch | Contents |
|---|---|
| `main` | the desktop application |
| `web` | the desktop application plus the FastAPI backend and the browser client |

---

## Team

Built by **Team Synap** for Smart India Hackathon 2026 (**SIH26189**):

- Abhinav Raj
- Aastha Singh
- Roushan Sinha
- Anishk Senani
- Aman Chaudhary
- Kanai Lal Hansda

---

*Sample case data in `data/` and `information/` is fabricated for demonstration.
No real case file, personal data or police record is included in this
repository.*
