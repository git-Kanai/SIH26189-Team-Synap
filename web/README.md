# The web version

The browser front end and the HTTP API, added *alongside* the desktop app and
sharing one engine with it. Nothing here forks `core/` or `analytics/`: the
moment there are two copies of the algorithms, one of them is wrong.

## Running

```
pip install fastapi uvicorn
python -m uvicorn web.api.main:app --reload --port 8000
```

- `http://localhost:8000/docs`: interactive OpenAPI docs, generated from the
  route signatures and docstrings. Worth showing to a judge; it is a complete,
  self-describing account of what the system can be asked.
- `http://localhost:8000/api/graph`: the projected graph with layout
  coordinates.

The desktop app still runs unchanged: `python fir_network_gui_modern.py`.

The browser client:

```
cd web/client
npm install
npm run dev          # http://localhost:5173, proxying /api to 127.0.0.1:8000
npm run build        # type-check and bundle into dist/
```

Set `CNA_API` to point the dev server at another API, e.g. the 25× load server
from `python tools/serve_scaled.py 25 --port 8766`.

## Checking it

```
python web/conformance.py               # does the API say what the desktop says?
python tools/run_suites.py t_api        # does the HTTP surface behave?
python tools/run_suites.py t_canvas     # does the canvas behave, and hold 60 fps at 25x?
python tools/run_suites.py t_web_shell  # does the shell behave, and match the desktop's commands?
python tools/serve_sandbox.py --port 8767 --variants   # a disposable copy to click around in
```

`serve_sandbox.py` serves an in-memory copy of the case file with a scratch
folder for photos and imported sources, so browser work, by hand or by a
suite, can add cases, merge identities and upload photos without touching
`data/`. `--variants` adds the one duplicate identity the review queue needs,
which the shipped demo data deliberately does not contain.

`t_web_shell` drives the shell the way `t_canvas` drives the canvas. Its first
section is the one worth knowing: it builds a real desktop `MainWindow` in a
child process and compares the **ribbon, the menus and the command palette**
against it, every page, group, command, size and shortcut, then checks that
`fuzzyScore` agrees with `core.navigation.fuzzy_score` over a corpus of
query/label pairs and that the palette ranks results the way `CommandPalette`
does. The command registry exists so the two front ends cannot drift; this is
what holds it to that. The rest works the shell: shortcuts, the folding ribbon,
the panels, the URL, the theme, printing, and every kind of change to the case
file, each judged against what the API returns afterwards.

`t_canvas` starts its own API and Vite servers on free ports and drives Chrome
through Playwright at the reference display's pixel ratio: wheel, click,
Ctrl-click, drag, right-click, double-click, every layout, path tracing,
exploration and the filters, asserting on the engine's state and on sampled
pixels. Its expected figures come from the API, not from constants.

**`conformance.py` is the gate for this phase and every one after it.** It
builds an `IntelligenceEngine` directly, the way `MainWindow` does, asks the
same questions over HTTP, and fails if a single figure differs, the same key
players in the same order, the same merge scores in bits, the same confidences,
the same dossier figures. 67 checks. "The screenshot looks right" cannot catch
a changed tie-break; this can.

Its first run reported five failures. Three were the test's own normalisation
(a `datetime` stringifies differently from how FastAPI encodes it) and two were
real: the timeline was shipping an entire networkx graph per year slice,
rendered as `_adj` and `__networkx_cache__`. The lesson is in the module
docstring, widening the normalisation until everything passes would have
hidden the second kind.

## Shape

```
web/
  api/
    main.py        routes, parse, project, read, serialise. Nothing computes.
    session.py     one engine, many requests: the lock and the projection cache
    serialise.py   engine objects to JSON. No decisions made here either.
  conformance.py   the gate: API output == desktop output
  client/          the browser front end
    src/canvas/    the network canvas, read beside graph_view.py
    src/generated/ glyphs, card geometry, layout labels: generated, never edited
    src/theme/     the palette: one source for the CSS and the canvas
    src/shell/     brand bar, ribbon, navigator, tabs, docks, status bar
    src/views/     one file per tab; src/dialogs/ one file for every dialog
    src/state/     the store, the actions and the hash router
    src/styles/    the view, paper and dialog stylesheets (styles.css is the shell)
    src/commands.ts  one table the ribbon, menus, palette and keyboard share
```

### Three rules

**No route computes anything.** A route parses its query string, opens a
projection, reads what the engine already derived, and serialises it. Any
threshold, ranking or band appearing in `web/` is a rule the desktop does not
have, and then the two front ends disagree about the same case file while both
looking correct.

Building this surface turned up **five such rules still living in widget
files**: the roster, the entity list, the Suspicious Patterns composition, the
engine's own duplicate FIR sort key, and the risk band. All five moved into
`core/` rather than being retyped here.

**Every algorithm stays in Python, including the layouts.** The server computes
`{node: (x, y)}` and ships coordinates. `hierarchy` in particular ranks rows by
brokerage rather than degree, that is `analytics/roles.py`'s covert-network
argument drawn, not a cosmetic choice, and reimplementing its barycentre sweeps
in TypeScript would put the argument in two places. Layout space is the
normalised ~[-1, 1] that `spring_layout` produces, **y pointing up**; the
renderer negates it.

**Mutations write raw sources and analyst decisions, never derived state.** The
derivation invariant is what makes an old `cases.json` load losslessly and every
merge reversible. `t_api.py` asserts it on the actual saved bytes.

### The projection is a query string

`min_confidence` and the case filter are settings on the engine, applied
together in `project_to_graph()`. They compose, they are not modes and not
alternatives, so they map onto the URL directly.

The case filter's tri-state is the part to be careful about:

| URL | means |
|---|---|
| (absent) | every case |
| `?cases=1/24,2/24` | those cases |
| `?cases=` | **nothing at all** |

An analyst who deselects every FIR must see an empty graph. Reading "no cases
named" as "no filter applied" fails in the direction that looks like the filter
is broken.

## How it looks

The web version keeps the desktop's **layout**: menu row, four-tab ribbon,
navigator, centre tabs, inspector, bottom docks, status bar, and has its own
**dress**, taken from the web-UI direction mockup (WEB_PORT_PLAN §3a). It is
not a pixel copy of the Qt rendering, and a first pass that tried to be one was
replaced.

- **The palette is `src/theme/palette.ts`**, and it is the only place a colour
  is chosen. `installTheme()` writes both palettes into CSS custom properties
  at start-up (`PANEL_BG` becomes `--panel-bg`), and the canvas painter takes
  the same object, so the stylesheet and the drawn cards cannot disagree.
  `generated/palette.*` still mirrors `style.py`, but the client does not read
  it: the desktop's values are the desktop's.
- **Near monochrome, on purpose.** The only saturated hues are the three
  evidence tiers and the entity-type spines. There is no brand accent,
  selection is brightness and a ring. Where the desktop spends its blue, the
  web spends a step of brightness.
- **IBM Plex Sans and Mono, bundled** (`@fontsource/*`), not fetched: a venue
  without internet draws the same shell. `main.tsx` waits for the face before
  the first render, because the canvas measures every card once and caches the
  bitmap.
- **The card geometry is still generated from `graph_view.py`.** The cards are
  the same photo blocks in the same proportions; what changed is their
  colours, their type and their badges.

## What Phase 1 does not do

- **No persistence layer.** It reads and writes `data/cases.json` through the
  same `persistence.py` the desktop uses. Postgres with JSONB is Phase 2, and
  the decisions-as-rows upgrade (an `author` and a `timestamp` per decision,
  turning "every merge is reversible" into "every merge is attributable") comes
  with it.
- **No auth, and one session for the whole process.** One process, one case
  file, one engine, exactly like the desktop app. Multi-tenancy is a Phase 2
  question and answering it now would mean designing against a schema that does
  not exist.
- **No AI key handling beyond what `ai_providers` already does.** The key stays
  session-only and in memory; `/api/ai/*` returns 503 with a masked message
  when none is configured, which is the same failure the desktop gives.
