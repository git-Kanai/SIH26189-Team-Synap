# Web port, plan of record

Status: **Phases 0, 0b, 1, 3 and 4 done (engine, extraction, API, shell, canvas).
Next: Phase 5, auth, deployment, the AI key story.** Phase 2 is optional for the
demo, see §6.
Written 2026-09-17.

This is the plan of record for the web port. It is kept current as decisions
are made, so the reasoning behind each phase stays with the project rather
than in someone's head.

---

## Phase 3, **DONE, landed 2026-09-18**

The whole shell in `web/client/src/`: brand bar with the lenses, collapsible
ribbon, command registry + palette + shortcuts, navigator, movable tabs,
inspector, bottom docks, status bar, every analysis tab, the dossier, every
dialog, print, URL routing, CSV drop, on 51 API routes, dressed as the mockup
(§3a, "Clarified"), with `tools/serve_sandbox.py` for safe browser work.

Gates, all green on 2026-09-18: `python tools/run_suites.py`: 19 suites, 727
checks, and `python web/conformance.py`: 67 checks. The browser suites are
`t_canvas` (62) and the new `t_web_shell` (63), which builds a real desktop
`MainWindow` in a child process and holds the ribbon, the menus, the palette,
its ranking and the shortcuts against it, then works the shell: folding ribbon,
panels, URL, theme, print, and every kind of mutation against the sandbox.
`data/cases.json` byte-identical after the whole run.

Fixed on `main` along the way: the inspector dock toggle / Reset panel layout
crash, and `casefile.tier_counts()` (commit `bd3f181`, **still to cherry-pick
to `main`**: the Overview tab and the web status bar now share it).

Open question: the web opens the canvas on the **Organic**
layout, as the desktop does. The mockup's graph is the **Radial** layout, which
at demo scale is the more legible first impression.

Left for Phase 5: auth, deployment, and the AI key story beyond session-only.

---

## 0. The finding that shaped everything, **DONE, landed 2026-09-17**

The engine was profiled at 25× the demo dataset (100 cases, 1,075 events,
209 entities, 4,713 links, 6,601 assertions). Two implementation bugs, not
scaling laws, dominated the cost, both sitting in the portable Python the web
version inherits unchanged. On the desktop, with one user and four cases,
neither was ever visible.

| Scale | Before | After |
|---|---|---|
| Demo (4 cases, 43 events) | 5.6 ms | **5.6 ms** (median of 25 runs) |
| 25× (100 cases, 1,075 events) | 7,578 ms | **2,113 ms, 3.6× faster** |

*(An earlier reading of ~26 s for the 25× rebuild was taken on a loaded
machine and overstated it. 7,578 ms is the clean baseline, measured with the
same script used for the "after" figure.)*

What remains at 25× is genuine work, not waste: betweenness centrality
(computed once per temporal slice), Fellegi–Sunter comparison, and succession
detection. There is no further cheap win here.

**Verified by snapshot, not by eye.** A canonical dump of every engine output,
key players in order with their fragmentation figures, all 2,575 merge
candidates with scores in bits, roles, covert ratios, leads, tiers,
co-locations, was captured before the change and compared after. All 30
checks identical at both scales, and all thirteen live test suites still pass.

### Bug 1, `key_players_negative` copied the whole graph 626 times

`analytics/disruption.py`. The greedy KPP-Neg loop evaluated every remaining
node at every step by doing `trial = residual.copy()` and removing one node,
k steps × n candidates, so 626 copies of a 200-node, 4,700-edge graph in a
single rebuild. It was the largest single cost in the engine.

**The obvious fix is wrong, and was tried.** Replacing the copy with
`nx.restricted_view(residual, [node], [])` removes the copying, but every
neighbour lookup then goes through a filter: one traversal became 6.2 million
slow `coreviews` accesses and the whole rebuild only improved from 7.6 s to
4.1 s. `subgraph()` has the same shape of problem. **Do not reintroduce
either.**

The traversal was never the problem, only the object it ran over. The shipped
fix, `_stats_without()`, walks `graph.adj` directly with the removed node held
in the seen set (a plain-dict depth-first sweep) and derives the counts
arithmetically, building no graph object at all.

One detail that must not be lost: the greedy search ranks candidates on the
**unrounded** fragmentation score, which is why `_stats_without()` returns the
exact float alongside the rounded stats dict. Ranking on the rounded figure
would let two candidates separated in the fifth decimal tie, and the tie would
then fall to iteration order.

### Bug 2, `indic_phonetic_key` was recomputed 174,849 times

`core/resolution.py`. `token_set_similarity()` called it three times per
candidate pair, twice for the same token in a single expression:

```python
if indic_phonetic_key(token) and indic_phonetic_key(token) == indic_phonetic_key(other):
```

…over a vocabulary of a few hundred distinct tokens. Fixed with
`@functools.lru_cache` on the pure `str -> str` function plus hoisting the keys
out of both loops. `propose_merges` went from 10.6 s to 2.0 s under the
profiler.

### How it was verified, reuse this for every later phase

`tools/engine_snapshot.py` dumps a canonical record of every engine output:
key players in order with their fragmentation figures, all 2,575 merge
candidates with scores in bits, roles, covert ratios, leads, evidence tiers,
co-location counts, plus a direct probe of the phonetic pairs the Indic key
exists to collide. Captured before the change, compared after, at both 1× and
25× scale. **All 30 checks identical.**

```
python tools/engine_snapshot.py before    # then change the engine
python tools/engine_snapshot.py after
python tools/engine_snapshot.py compare   # asserts nothing moved
python tools/run_suites.py                # 13 suites, 408 checks, ~20s
```

This is the same shape as the conformance test Phase 1 needs, and it is the
only honest way to refactor a domain algorithm, "it still looks right" would
not have caught a changed tie-break.

**Both tools are now in the repo, and that was not cosmetic.** They were
written in a scratch directory under `%TEMP%`, each opening with an absolute
path to one machine's checkout, and had already been lost once. The gate for
every phase below is "the suites still pass"; a gate that only exists on one
machine, in a directory a cleanup can remove, is not a gate. Promoted in
`275e2c7`, along with a fix to `t_geo.py`, which asked for a `case_locations()`
deliberately deleted with the station gazetteer, the code was right and the
script was stale.

`run_suites.py` also adds the check no individual suite can make: that
`data/cases.json` is byte-identical after the whole run. Derived state never
goes back into the source file, and a suite that broke that rule would quietly
corrupt the demo data for every run after it.

---

## 1. What ports and what does not

Measured by whether a module imports PyQt5:

| | files | lines | share | before 0b |
|---|---|---|---|---|
| **Pure logic**: ports verbatim | 24 | 5,214 | **36%** | 32% |
| **Qt-bound**: needs a web equivalent | 10 | 9,191 | **64%** | 68% |

Phase 0b moved four points across that line, which is the only honest way to
read it: the logic was always pure, it was just filed under a widget.

The 36% is every algorithm and the entire competitive differentiator:
`core/` (entity, assertions, resolution, derive, engine, **subject,
navigation, caserefs**), all of `analytics/` (disruption, leads, roles,
linkage, temporal, geospatial), `ingestion.py`, `analysis.py`,
`ai_providers.py`, `ai_assistant.py`, `fir_extraction.py`, and, importantly,
**`graph_layouts.py`**, which is pure coordinate maths.

The 64% overstates the remaining work:

| Module | Lines | Fate on the web |
|---|---|---|
| `fir_network_gui_modern.py` | 2,286 | Splits: thin API routes + frontend app shell + state |
| `graph_view.py` | 1,647 | **The real work.** Canvas renderer + interaction |
| `intelligence_views.py` | 1,327 | Data-driven tables, *shorter* in React than in Qt |
| `style.py` | 1,072 | Becomes CSS custom properties; most of it evaporates |
| `chrome.py` | 704 | **Mostly deleted**: a browser has no window chrome to fake |
| `profile_view.py` | 703 | Becomes an HTML page + print stylesheet, *easier* on web |
| `dialogs.py` | 550 | Forms |
| `geospatial_view.py` | 334 | Tables + the encounter strip |
| `icons.py` | 305 | Mechanical, already inline SVG |
| `canvas_widgets.py` | 263 | Minimap / tool rail components |

Recompute rather than trusting these figures: `python tools/port_split.py`
asks each file whether it imports PyQt5 and prints the split.

---

## 2. Architecture

**One rule above all others: every algorithm stays in Python.** Including the
layouts. `graph_layouts.compute()` returns `{node: (x, y)}` in normalised
space, the server computes it and ships coordinates. This avoids
reimplementing Sugiyama barycentre crossing-reduction in JavaScript and, more
importantly, avoids two sources of truth for domain logic. The frontend is a
renderer and an interaction surface, nothing more.

```
Browser (React + Canvas2D)          FastAPI                 Postgres
  renderer, forms, print    <-->   IntelligenceEngine  <-->  raw sources (JSONB)
  ships interactions back           (unchanged)              decisions (rows)
```

### The stack, as a straight swap

| Desktop today | Web version |
|---|---|
| Python 3 | **Python 3**: unchanged, same engine |
| networkx | **networkx**: unchanged |
| PyQt5 widgets | **React** components |
| Qt stylesheet + `QPalette` | **plain CSS** with custom properties |
| `QGraphicsScene` / `QGraphicsView` | **Canvas2D** (hand-rolled renderer) |
| `QtSvg` icons | **inline SVG**: the same path data |
| `QPrinter` / `QPainter` | **`window.print()`** + a print stylesheet |
| `data/cases.json` | **Postgres** with JSONB (SQLite for local dev) |
| direct function calls | **FastAPI** over HTTP |
|, | **TanStack Query** for server state and cache invalidation |

What actually gets installed that does not exist today: `fastapi`, `uvicorn`,
`sqlalchemy`, `psycopg` on the Python side; Node.js and npm, then `vite`,
`react`, `typescript`, `@tanstack/react-query` on the front end. That is the
whole list.

**No CSS framework.** Tailwind and the component libraries fight a project that
already has its own design system, tokens, a 4px grid, evidence-tier colour
semantics, specific densities. Plain CSS with custom properties is both simpler
and more faithful here. **The published UI mockup is already that stylesheet**;
it is a real asset, not a throwaway picture.

**TypeScript, not plain JavaScript**, for one reason: the canvas renderer is
~1,000 lines of geometry and interacting state (transforms, hit testing, drag,
selection, level of detail). Types catch the class of bug that is otherwise
found by dragging a card and watching it jump.

Svelte would be a defensible alternative to React, less ceremony, and a good
fit for this shape of app. React wins on the size of the ecosystem and how
easily a teammate can find an answer, which matters more on a deadline.

### Backend: FastAPI, **BUILT, 2026-09-17 (`7bfe55e`, branch `web`)**

`core/engine.IntelligenceEngine` is already the service boundary, it takes
raw dicts in and hands derived state out, with no Qt anywhere. Wrapped in
`web/api/`; see `web/README.md`. Conformance is green on 51 checks and
`t_api.py` adds 37 on the HTTP surface's own behaviour.

**Four things worth knowing before Phase 2 touches any of it:**

1. **The projection needed a lock, and the engine did not need changing.**
   `min_confidence`, `case_filter`, `show_hypotheses` and `key_player_count`
   are mutable attributes, right for one window driven by one person, wrong
   for HTTP, where two requests overwrite each other mid-rebuild. The fix is
   `web/api/session.py`: one lock, a **size-one** projection cache, and no
   engine reference escaping the lock. Size one because the front end fetches
   graph, roles, disruption and movement at the *same* settings in a burst,
   and that burst is the only repetition worth collapsing. Anything larger
   means keeping several derived states alive, a Phase 2 decision, once a
   measurement asks for it.

2. **Do not inline a per-slice graph.** `engine.timeline` carries a whole
   networkx `Graph` per year, and an encoder left alone renders it as `_adj`
   and `__networkx_cache__`. The desktop genuinely uses those graphs (the
   slider swaps the canvas to one), so the answer is a separate
   `/api/analytics/timeline/{year}`, not dropping the data. 943 bytes instead
   of the network four times over. **Check any other engine attribute that
   holds a graph before exposing it.**

3. **Conformance's normalisation is load-bearing.** Its first run showed five
   failures: three were the test comparing `str(datetime)` against ISO-8601,
   two were the timeline bug above. Both sides now encode through FastAPI's
   own `jsonable_encoder`. Widening the normalisation until everything passes
   would have hidden the real failures, resist that when Phase 2 makes it
   fail again.

4. **The sample data has no name variants**, so the resolution queue is empty
   on it and the merge endpoints have nothing to act on. `t_api.py` builds its
   own duplicate identity in memory. This is worth knowing for the demo too,
   see §5.5.

Why FastAPI over Flask/Django: Pydantic models mirror the normalised record
shapes `ingestion.py` already produces; auto-generated OpenAPI docs are a free
demo asset; async matters because the AI calls block for seconds.

Endpoint sketch, note that the projection settings are *already* parameters
on the engine, so they map to query strings directly:

```
POST   /api/cases                        add / edit a case
POST   /api/sources                      ingest CDR / financial / text
GET    /api/graph?min_confidence=&cases= projected graph + layout coords
GET    /api/analytics/disruption         KPP-Neg / KPP-Pos
GET    /api/analytics/roles              covert ratio, classifications
GET    /api/analytics/{leads|linkage|timeline|movement}
GET    /api/entities/{name}/dossier      everything profile_view gathers
POST   /api/decisions/merge              accept / reject a proposal
POST   /api/decisions/verify             confirm / reject a link
POST   /api/ai/{ask|brief|adjudicate|extract}
```

### Persistence: Postgres with JSONB, SQLite for local dev

The derivation invariant must survive the move: **only raw sources and
analyst decisions persist; everything else is re-derived.** Do not let a web
framework's ORM tempt anyone into storing the graph.

- Raw sources (`cases`, `ingested_records`) → JSONB columns. They are already
  free-form dicts; JSONB avoids schema churn every time an adapter changes.
- Users, cases, and **decisions** → real tables.

**Decisions as rows is an upgrade, not just a port.** Each decision gains an
`author` and a `timestamp`. That turns "every merge is reversible" into "every
merge is attributable to a named analyst at a known time", which is exactly
the chain-of-custody / BSA §63 item already on the roadmap. Worth a slide.

### Caching

At demo scale a rebuild is 24 ms and caching is pointless. After Phase 0,
measure again at 25× and cache only if needed, keyed on
`(case_set, decisions_version, min_confidence, case_filter)`: the same four
things that already determine a projection.

---

## 3. The canvas, recommendation: hand-rolled Canvas2D

This is the hard part and the one that decides whether the web version is as
good as the desktop one. The canvas is the product, and `NodeItem.paint()`
is the most carefully tuned code in the project.

**Recommended: Canvas2D, no library.**

- `paint()` is already an ordered sequence of imperative draw operations
  (shadow → gradient ground → photo → band → spine → border → top highlight →
  divider → type badge → band text → merge badge). It transliterates to
  `ctx` calls close to line for line.
- The level-of-detail logic is already written against a scale factor.
- The painted shadow (four stacked translucent rounded rects) is the right
  technique in Canvas2D too, for the same reason it was in Qt: a real blur
  filter forces an offscreen pass and turns panning into a slideshow.
- Focus+context dimming is a global alpha pass, trivial.

Cost: hit-testing, dragging, panning and zooming must be written by hand
(~800–1,200 lines). Qt gave those away free; the browser does not.

**Alternatives considered and rejected:**

- **SVG + D3**: easiest hit-testing (real DOM events), but 100 cards ×
  (gradient + shadow + photo + three text runs) is a heavy DOM, and SVG
  filters for the shadow are the same performance trap as
  `QGraphicsDropShadowEffect` was.
- **Cytoscape.js**: purpose-built for networks, but custom node rendering
  means fighting it to reproduce the photo-block card, and we do not need its
  layouts because ours stay in Python.
- **PixiJS (WebGL)**: the right answer at 1,000+ nodes, overkill at 100, and
  it adds a dependency plus a learning curve. **Keep the renderer behind a
  small interface so this stays swappable later.**

---

### What building it found, **Phase 4 record, 2026-09-17**

Built as §3 recommends, with one change: **one canvas, not two.** The second
layer existed to avoid repainting every card on hover, but the desktop draws
nothing on hover, so there was nothing for it to hold. What made the canvas
fast instead was caching, found by measuring at 25× the demo data (209 cards,
4,713 links), where the first version ran at ~150 ms a frame:

| cause, measured | fix | result |
|---|---|---|
| edges were 116 of 123 ms; Skia tessellates lines wider than 1 device px | pens under 1.5 px stroked at exactly 1; edges cached as one layer that a pan shifts | pan 128 → ~10 ms |
| each card is ~15 canvas calls including text measurement | cards cached as bitmaps; text layout computed once; zoomed-out fit done arithmetically | cold rasterise 3 s → 54 ms |
| the worst zoom frame ran no JavaScript: 70 new GPU-backed OffscreenCanvases resolving | card surfaces CPU-backed | zoom stall 88–157 → 68–79 ms |
| a wheel notch invalidated every card and the whole layer | stretch both during the gesture, redraw once the wheel is still | gesture at 60 fps |
| `imageSmoothingQuality` left at `"high"` downscaled 8 MP per frame | `"low"` for transient blits | zoom-out 26 → 60 fps |

Final, on an integrated GPU at 25×: panning and wheel gestures both hold 60 fps
(worst frame 18.5 ms), with one 46–83 ms redraw after the wheel stops.

**It also found a layout problem both front ends shared**: every layout
normalised into the same box, so 209 cards piled into a disc. Fixed in
`graph_layouts` on `main`, with the demo's layouts unchanged
except radial, which was already overlapping.

**And three bugs a screenshot would never have shown:** wheel zoom was 1.13×
per notch at 150% scaling; tooltips never appeared for a pointer that kept
moving; the legend's glyph swatches overran their labels.

Two things to carry into Phase 3. The canvas host page (`App.tsx`) is the
desktop's graph tab plus a minimal inspector, the ribbon shell replaces it.
And **Link Mode** (click two cards to draw an analyst link) is not ported: it
is a mutation and needs a `POST /api/links` the API does not have yet.

---

## 3a. What the thing actually is, to use

> **Decided 2026-09-17: the shell stays faithful to the desktop.** Two
> candidates were mocked up and compared side by side with the canvas area
> measured live, a ribbon-and-docks port, and a stripped "rail and drawer"
> redesign that gave the canvas about 70% more area. The team chose the
> faithful port. The reasoning is not nostalgia: the ribbon states what kind
> of tool this is within a few seconds of a stranger looking at it, and for a
> judged demo that legibility outweighs canvas pixels. **Do not reopen this**
> without a reason beyond aesthetics.
>
> Two refinements were agreed as additive, neither of which costs the
> identity:
>
> 1. **The two global lenses move into the menu-bar row.** The case filter and
>    the confidence floor are lenses on *every* view, but on the desktop they
>    live on the Graph tab, so they vanish the moment you look at anything
>    else. The menu row has spare width on the right. Costs zero vertical
>    space and makes the app state legible from any screen.
> 2. **The ribbon body collapses** when the active tab is clicked, leaving the
>    tab row. This is standard ribbon behaviour in every application that has
>    one, so it makes the shell *more* authentic rather than less, and returns
>    ~70px to the canvas on demand.
>
> **Clarified 2026-09-17: "faithful" means the layout, not the rendering.**
> The chosen candidate was the mockup's "Faithful to desktop" variant, and its
> *look* is the target: IBM Plex Sans/Mono (bundled with the client), a
> near-black stage, small-capital labels, CASES / CONF lens chips and the
> command search in the menu row, and a status bar that counts links per
> evidence tier. The inspector sets its facts as label/value groups and lists
> associates strongest first, and canvas lines are coloured by tier. A first
> pass copied the Qt rendering pixel for pixel (desktop-measured sizes,
> Segoe UI, the desktop palette); that was a misreading and was replaced.
> The palette lives in `web/client/src/theme/palette.ts` and is the web's
> own; `generated/palette.*` is still exported from `style.py` but the client
> no longer reads it. Card *geometry* is still generated from
> `graph_view.py`, so the cards stay the same photo blocks, dressed
> differently. Do not write checks that pin web sizes to desktop pixels.

A website, served over HTTP and opened in a browser at a URL, no install,
share the link. The browser tab *is* the window, which is the honest answer to
the desktop chrome we lose.

It is laid out the way Gmail, Google Maps or Figma are laid out, rather than
the way an article or a landing page is: the app fills the window and the
panels inside it scroll independently. That is a layout choice, not a
different technology. A tool with a graph canvas, a case tree, an inspector
and a log cannot be a document you scroll top to bottom, the canvas would
slide off the screen mid-drag.

```
┌──────────────────────────────────────────────────────────────┐
│ mark · menus · command search                    · status    │  brand bar
├──────────────────────────────────────────────────────────────┤
│ Home │ Analyse │ Forensics │ View                            │  ribbon
│  [large]  [small][small][small]   [large]  [small]...        │
├────────────┬────────────────────────────────┬────────────────┤
│ Cases      │ ┌ Case Detail │ Graph │ Manoj ┐│ Entity         │
│ Entities   │ │                              ││ Inspector      │
│            │ │        the active view       ││ (property      │
│ (tree)     │ │                              ││  grid)         │
│            │ └──────────────────────────────┘│                │
├────────────┴────────────────────────────────┴────────────────┤
│ Entities │ Analysis Log                                      │
├──────────────────────────────────────────────────────────────┤
│ 10 entities · 18 links · all cases · conf ≥ 0.55 · Gemini    │  status bar
└──────────────────────────────────────────────────────────────┘
```

CSS Grid, `100dvh`, **no document scroll**: panels scroll internally. That
single rule is most of what separates "application" from "web page".

### What the web gives us that the desktop cannot

1. **Every view is a URL.** `/graph?cases=12/18&conf=0.9`,
   `/entity/manoj-dutta`, `/analysis/disruption`. State is shareable and the
   back button works. An analyst can send a colleague *this exact view*. The
   desktop app has no answer to that at all.
2. **The dossier gets strictly better.** It is already paper-white and
   document-shaped; `window.print()` plus a print stylesheet replaces the
   entire `QPrinter` / `QPainter` viewport-scaling dance, and "Save as PDF" is
   built into every browser.
3. **No install.** Judges click a link. For a hackathon that is not a small
   thing.
4. **Drag a CSV onto the window** to ingest it. The browser's file APIs are
   pleasanter than `QFileDialog`.
5. **Attributable decisions** (§2), multi-analyst becomes possible at all.
6. **Readable on a tablet.** Not the canvas, but the dossier and the tables.

### The rule that decides whether it feels fast

Every analysis is now a network round trip instead of a function call. Left
alone, that makes the app feel worse than the desktop no matter how good the
backend is. So:

> **The client owns the view. The server owns the truth.**

Anything that changes only *what you are looking at* is instant and local, and
never touches the network: selection, focus+context dimming, zoom, pan, node
dragging, which tabs are open, layout choice (coordinates are already in
hand). Anything that changes *what is true* goes to the server: adding a case,
ingesting a source, accepting a merge, verifying a link, moving the confidence
floor.

Dragged node positions are the interesting case: instant locally, persisted
with a debounced background write. The card must never wait for a server.

---

## 3b. How the canvas port actually works

Concretely, because this is the piece that decides whether the web version is
as good as the desktop one.

- **The scene is data.** The server sends node records
  (`{name, x, y, type, photo, role, degree, merged_from}`) and edge records
  (`{u, v, tier, confidence, relation, verification}`). Layout coordinates
  come from `graph_layouts.compute()`: already normalised, already correct.
- **One transform object** `{scale, offsetX, offsetY}` replaces `QTransform`.
  World↔screen conversion is four lines each way, written once.
- **Two stacked canvases.** A static layer (cards and edges) and an
  interaction layer (selection ring, drag ghost, path highlight, marquee).
  Dragging repaints only the top layer, so a hundred-card network does not
  re-render on every mouse move.
- **Hit testing is easy here** because cards are axis-aligned rounded rects:
  point-in-rect in world space, iterated in reverse z-order. Edges reuse the
  fattened-stroke idea from `EdgeItem.shape()`: distance-from-segment under a
  threshold, because a hairline is unclickable with a mouse too.
- **`requestAnimationFrame` with a dirty flag.** Never repaint per mousemove
  unconditionally.
- **`devicePixelRatio` scaling** is the same lesson as the 144 DPI display,
  through a different API: back the canvas at `cssSize * dpr` and scale the
  context, or every card is soft.
- **Level of detail is unchanged logic**: it already keys off a scale factor,
  so `option.levelOfDetailFromTransform()` simply becomes `transform.scale`.
- **The minimap** is a second small canvas drawing the same rects at a fitted
  scale, about fifty lines.

Everything above is plumbing Qt gave away free and the browser does not. Budget
it honestly: roughly 1,000 lines before a single card looks right.

---

## 3c. The one pattern that ports perfectly

`MainWindow._sync_after_mutation()` is already the single place everything
rebuilds after a data change. On the web that becomes one line:

```js
queryClient.invalidateQueries(['graph', 'analytics', 'entities'])
```

Server state (graph, analytics, dossiers) is cached by query key, and the key
is `(case_filter, min_confidence)`: the same two projection settings the
engine already takes. A mutation invalidates; the views refetch. The
discipline that already exists in the desktop app is what makes this a
one-liner instead of a bug farm.

The **command registry** ports the same way: one table of
`{id, label, icon, shortcut, group, handler}` that the ribbon, the menus, the
canvas rail and Ctrl+K all read from, exactly what `_act()` does today, and
for exactly the same reason.

---

## 4. What the web takes away

Worth naming, because it was real work answering real criticism:
`chrome.py`'s frameless window, the native `WM_NCLBUTTONDOWN` drag, the DWM
caption colouring. None of it means anything in a browser. The "this is a
product, not an app running in a window" argument has to be re-won a
different way, full-bleed app shell, no browser-chrome-looking widgets, a
real favicon and title. **The ribbon should survive as a component**; it is
distinctive and it is the thing that makes the app look like a workbench.

The dossier, conversely, gets *easier*: it is already paper-white and
document-shaped, and `window.print()` replaces the whole `QPrinter` /
`QPainter` viewport dance.

---

## 5. Open decisions

The defaults below are the recommended positions. Changing any of them
changes the plan accordingly.

### 5.1 The AI key, the one with a prior commitment

The desktop invariant was: held in memory for the session, **never written to
disk**, never leaves the machine. On the web the third clause cannot hold as
written. Three options:

| Option | Trade |
|---|---|
| **A. Server holds it per session, in memory** *(recommended)* | Same words as today, but the machine is now the server's. Closest to the existing promise. |
| B. Client holds it, sends per request | Key crosses the wire on every call; more exposure, not less. |
| C. Operator supplies one key from env | Simplest; no user key at all; users share quota. Fine for a judged demo. |

Recommendation: **A for the product, C for the SIH demo instance**: they are
not mutually exclusive, C is just A with the key pre-filled from env.

### 5.2 Auth and multi-user, default: accounts, minimal

A single open demo instance is simpler, but "decisions have an author" (§2) is
worth more than the simplicity, and it feeds the chain-of-custody story.
Default: minimal accounts (email + password, no roles yet), one shared case
database.

### 5.3 Real-time, default: defer

Does analyst B see analyst A's accepted merge without refreshing? WebSockets
are a day of work and a demo risk. Default: **no live sync in v1**; re-fetch
on navigation. Revisit only if the demo script actually shows two analysts.

### 5.4 Deployment and the demo, three layers, in this order

**No, this does not need a strong server.** There is no traffic: one analyst,
ten entities, a few megabytes. After Phase 0 the engine rebuilds 25× the demo
dataset in under two seconds, and the AI calls are outbound HTTPS where the
server does nothing but wait. This runs on the smallest instance anyone sells, 512 MB to 1 GB of RAM, shared CPU. **That claim was conditional on Phase 0**,
which has since landed: unfixed, the same rebuild took 7,578 ms and pinned a
core, and no amount of hosting money fixes an algorithmic bug. (An earlier
draft said 26 seconds here. That reading came off a loaded machine; 7,578 ms is
the clean baseline, measured with the same script as the after figure. §0 has
the full numbers.)

Build the demo in layers, strongest first, exactly like the backups:

1. **Localhost on the presenting laptop.** `uvicorn` plus the built front end,
   everything on `127.0.0.1`. Zero network dependency, immune to venue wifi and
   captive portals. **This is the primary demo path.** It cannot fail for a
   reason outside the room.
2. **The laptop as a server on the local network.** Bind `0.0.0.0` and the
   panel opens `http://<laptop-ip>:8000` on their own phones. Judges
   *operating* the tool beats judges watching a screen, and it still needs no
   internet, a phone hotspot is enough.
3. **A public URL**, for the QR code on the last slide and for anyone who wants
   to look afterwards. Nice to have, never the thing the presentation depends
   on.

**For layer 3, the cheapest reliable option is a tunnel, not a host.**
Cloudflare Tunnel (or ngrok) publishes an HTTPS URL that points at the laptop
already running layer 1. Nothing to deploy, nothing to keep in sync, and the
machine serving it is the one you know works. If a permanently-live instance is
wanted, a $5–7 always-on tier (Render, Railway, Fly) or any small VM with the
Docker Compose file is ample.

**Avoid a sleeping free tier for the demo.** Render's free plan idles after
~15 minutes and takes the better part of a minute to wake, which it will do
for the first time when a judge clicks the link. Either pay for one month of
always-on, or use the tunnel.

### 5.5 Three demo hazards that are easy to miss

- **The sample data does not exercise identity resolution at all.** Found in
  Phase 1: `data/cases.json` contains no name variants, so `propose_merges()`
  returns **zero candidates** and the review queue is empty. Identity
  resolution is one of the two ideas everything else in this project stands
  on, and on the shipped dataset there is nothing to show. Adding two or three
  variants of people already in the file, "A. Sharma" for Anil Sharma sharing
  his phone, "Manoj Dutt", "Rakesh Adhikari", would make the differentiator
  demonstrable. **This is a product decision, not a fix to apply quietly**:
  the sample data is deliberate and has to keep working. `tools/suites/t_api.py::with_identity_variants` shows exactly
  what such a record looks like and scores 23.04 bits.
- **A judge can change your demo data.** If the panel is clicking around and
  someone accepts a merge or verifies a link, the state you are presenting
  shifts underneath you. Ship a `reset demo data` action and a seed-on-boot, or
  run the public instance read-only.
- **A login screen is friction in a five-minute slot.** The demo instance
  should open straight into the case file. Accounts are for the product story
  (§2's authored decisions), not for the judging table.

---

## 6. Phasing

| Phase | Work | Gate |
|---|---|---|
| ~~**0**~~ | ~~Fix the two engine bugs; re-profile~~ **DONE**: 3.6× at scale, output identical | ✅ |
| ~~**0b**~~ | ~~Extract the domain logic trapped in the Qt files~~ **DONE**: 409 lines out of the widgets into `core/`, 13 suites green | ✅ |
| ~~**1**~~ | ~~FastAPI wrapper around the unchanged engine; OpenAPI docs~~ **DONE**: 31 routes, conformance green on 51 checks | ✅ |
| **2** | Postgres + JSONB; decisions as authored rows | Existing `cases.json` imports losslessly and reproduces the same graph |
| **3** | React shell, ribbon, tables, dossier + print | Every desktop panel has a web equivalent |
| ~~**4**~~ | ~~Canvas renderer, layouts from the server, interaction~~ **DONE**: `t_canvas`, 61 checks in real Chrome; 60 fps at 25× | ✅ |
| **5** | Auth, AI key handling, deployment | Demo-able from a URL |

**Build order is §6a's, not the table's.** The canvas (4) was built before the
persistence layer (2) and the shell (3), because it was the riskiest piece and
finding that out late is the failure §6a exists to prevent. The numbers are
kept so references elsewhere stay valid.

**Phase 2 is not needed for the demo.** The API reads and writes `cases.json`
through the same `persistence.py` the desktop uses, and the plan's default
deployment (§5.4) runs on it. What Phase 2 was really buying, "every merge is
attributable to a named analyst at a known time", needs two fields on a
decision record (`author`, `timestamp`), not a database. Do that when auth
exists (Phase 5); move to Postgres only if a multi-user deployment asks for it.

**Phase 2's gate is the important one.** The existing `data/cases.json` must
import and reproduce a byte-identical graph, the same losslessness property
that made the derivation model adoptable in the first place. That sample data
is what the demo depends on and it must keep working.

---

## 5a. Where the code lives, decided

**Nothing is deleted and nothing is moved.** The web version is added
*alongside* the desktop one, in the same repository, importing the same engine.

```
demo/                          ← the existing repo, unchanged
  core/  analytics/            ← the engine. ONE copy, shared by both.
  ingestion.py  analysis.py
  ai_providers.py  ai_assistant.py  fir_extraction.py
  graph_layouts.py

  fir_network_gui_modern.py    ← the desktop app, untouched and still runnable
  graph_view.py  chrome.py  style.py  ...

  web/                         ← everything new goes here
    api/                       ← FastAPI; imports `from core.engine import ...`
    client/                    ← the browser front end
```

### Why not a separate folder or a separate repository

Because either one **forks the engine**. The web API needs `core/`,
`analytics/`, `ingestion.py`, `analysis.py` and `ai_providers.py`: the 4,578
lines that hold every algorithm. Put the web version somewhere else and those
files are either copied (two divergent copies, and the Phase 0 performance fix
has to be done twice) or reached across a folder boundary (fragile). This is
the same failure as §7's "logic drifting into JavaScript", just in Python.

Adding `web/` inside the existing repo costs nothing: no import breaks, no file
moves, the desktop app runs exactly as it does today, and the Phase 0 fix
improves both front ends the moment it lands.

**Why not restructure into `engine/` + `desktop/` + `web/`?** It is tidier, but
moving those files rewrites every import across 31 modules for zero functional
gain, and it puts a risky refactor in front of the actual work. Not worth it
now; trivially doable later if the tree ever gets confusing.

### Branching

- **`main`** stays the known-good desktop build at all times.
- **Phase 0 lands on `main`**: it is an engine fix and both front ends want it.
- **Web work happens on a `web` branch**, merged once the web version boots
  against real data.
- The `desktop-v1` tag preserves today's state permanently regardless.

### The copy at `Videos\Prototypee\backup most established build\application`

That is a frozen archive. Never work in it, never run git in it. The live work
stays in the original folder, which is also where the project memory is keyed.

---

## 6a. How the work actually proceeds

**The desktop app keeps working the entire time.** Nothing is deleted, the
engine stays shared between both front ends, and at every point in the
schedule there is a working submission. If the web port stalls at 60%, the
hackathon entry is still the desktop app. Burning the boats on a project with
a deadline is the one unforced error available here.

**Correctness is proved by conformance, not by eyeballing.** Before any UI
exists, the API is checked against the desktop's own output: the same
`cases.json` in, the same graph, the same roles, the same key players, the
same dossier figures out. If the port silently changes a confidence value or
drops an assertion, that test catches it, no amount of "the screenshot looks
right" would.

**Order of build, riskiest-first once unblocked:**

1. Phase 0, engine fix, verifiable immediately, no web code, valuable anyway.
2. API + conformance test, proves the engine survived the move.
3. **Canvas**: the longest and riskiest piece, started as early as the API
   allows, because discovering it is harder than expected in week three is
   survivable and discovering it in the last week is not.
4. Tables and dossier, the bulk of the screens, but low risk; they are
   data-driven and shorter than their Qt equivalents.
5. Auth, key handling, deployment, last, because none of it affects whether
   the thing works.

---

## 7a. The Qt code is not uniformly dead, do not just delete it

The instinct that "the PyQt layer is all dead code once we go web" is about 85%
right, and the other 15% will cost real money if it is missed. Three categories.

### 1. Domain logic trapped inside UI files, **EXTRACTED, 2026-09-17**

A scan for methods in the Qt-bound files whose bodies touch no Qt at all found
roughly **1,400 lines** of candidates. The heuristic overcounted, but the large
ones were unambiguous domain logic that happened to live in a widget class.
All seven are now out, in commit `4cfd36b`:

| Was | Now lives in |
|---|---|
| `profile_view._person_dossier()` | `core.subject.person_dossier()` |
| `profile_view._associate_rows()` / `_dossier_evidence_rows()` | `core.subject.associate_rows()` / `evidence_rows()` |
| `fir_network_gui_modern._get_person_details()` | `core.subject.person_details()`: **and the risk rule as `core.subject.risk_level()`** |
| `fir_network_gui_modern._profile_rows()` | `core.subject.profile_rows()` |
| `graph_view.trace_path_to()` | `core.navigation.trace_path()` |
| `graph_view._visible_subgraph()` | `core.navigation.ego_subgraph()` |
| `graph_view._apply_case_filter()` | `core.caserefs.describe_case_filter()` |
| `chrome.fuzzy_score()` | `core.navigation.fuzzy_score()` |
| `_is_fir_number` / `_fir_sort_key` (defined twice) | `core.caserefs` |

**Three lessons from doing it**, all of which apply again in Phase 1:

1. **The Qt methods kept their names and became one-line delegations.** That is
   what makes the extraction provably faithful rather than merely plausible:
   every call site and every suite is untouched, so a green run means the new
   code produces what the old code did. Do not "tidy up" call sites in the same
   commit as a move.
2. **The risk rule was the prize.** `degree >= 4 or is_bridge -> High` is the
   label an investigator reads first and it was sitting in a file about
   painting a property grid. It now has a name, a docstring explaining the
   Morselli argument behind it, and one place to change. Look for more of these
   before deleting anything.
3. **Two rules were defined twice already** (`_fir_sort_key` in `graph_view`
   and inline in `_get_person_details`). A helper reachable only by importing a
   window is not shared, so it gets retyped. That is precisely how the web
   front end would end up with its own copy.

The endpoints these feed are named in §1. `core/subject.py`,
`core/navigation.py` and `core/caserefs.py` import nothing from PyQt5 and can
be imported by a FastAPI process as they stand.

### 2. Specifications wearing the costume of code

These do not port, but they are the blueprint for what replaces them:

- **`graph_view.NodeItem.paint()`** is the specification for the Canvas2D
  renderer, an ordered list of draw operations, already tuned. Write the web
  renderer with this file open beside it.
- **`profile_view.py`** defines what a dossier contains, in what order, and
  what it says when a section is empty.
- **`intelligence_views.py`** defines what every table shows and how it is
  sorted.
- **`style.py`** holds the palette values, the density decisions and the
  column weights, the numbers survive even though the stylesheet does not.

### 3. An asset that ports directly

**`icons.py` is ~70 glyphs of hand-authored SVG** on a 20×20 grid at stroke
1.5. The Qt rendering wrapper dies; the path data is an asset and moves to the
web front end unchanged. Do not redraw these.

### When to delete

**At the end, in one commit, after the web version demonstrably works**: not
during. While the port is in progress the Qt code is simultaneously the
reference implementation and the fallback demo, and dead Python files cost
nothing at runtime. `desktop-v1` means nothing is ever truly lost either way.

---

## 7. Risks

1. **Under-budgeting the canvas.** It is 1,680 lines of the most tuned code in
   the project and its quality *is* the demo. Everything else is tables.
2. **Skipping Phase 0.** Without it the web version looks broken under any
   realistic load, and the cause will look like "the web port is slow" rather
   than "these two functions always were".
3. **Logic drifting into JavaScript.** Every algorithm stays in Python. The
   moment a centrality calculation or a confidence rule appears in the
   frontend, there are two implementations and one of them is wrong.
4. **Losing the demo dataset.** See Phase 2's gate.
