"""The web canvas, driven in a real browser.

Phase 4's gate is "cards, LOD, focus+context, five layouts, path tracing". None
of those can be checked by reading code, and a screenshot only shows that
something drew. This starts the API and the Vite dev server on free ports, opens
the page in Chrome at the reference display's pixel ratio (1.5), and drives the
canvas through wheel, click, Ctrl-click, drag, right-click and double-click,
asserting on the engine's state and on sampled pixels. Expected figures come
from the API, never from constants in here, so the check follows the data rather
than freezing it.

It then serves 25x the demo data and times real redraws, since redraw timings on
ten cards say nothing about scale.

Needs `pip install playwright`, an installed Chrome or Edge, and
`npm install` in web/client. Missing any of them, it reports SKIPPED rather
than failing, so the desktop suites still run on a machine without Node.

Screenshots land in the suite output folder (see _bootstrap.OUT).
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

from _bootstrap import DEMO, OUT

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CLIENT = os.path.join(DEMO, "web", "client")
VITE = os.path.join(CLIENT, "node_modules", "vite", "bin", "vite.js")
failures = []
warnings = []


def check(label, condition, extra=""):
    print(("  ok   " if condition else "  FAIL ") + label + (f"  {extra}" if extra else ""))
    if not condition:
        failures.append(label)
    return condition


def skip(reason):
    print(f"  SKIPPED  {reason}")
    print("\nSKIPPED — not a failure; the desktop suites do not need a browser")
    sys.exit(0)


try:
    from playwright.sync_api import sync_playwright
except ImportError:
    skip("playwright is not installed (pip install playwright)")
if not os.path.exists(VITE):
    skip("web/client dependencies are missing (npm install in web/client)")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(url, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url, timeout=2)
            return True
        except Exception:
            time.sleep(0.25)
    return False


def api(port, path, **params):
    query = ("?" + urllib.parse.urlencode(params)) if params else ""
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}{query}") as r:
        return json.loads(r.read())


processes = []


def start(cmd, cwd, env=None):
    proc = subprocess.Popen(cmd, cwd=cwd, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    processes.append(proc)
    return proc


def stop_all():
    for proc in processes:
        if proc.poll() is None:
            proc.kill()
    for proc in processes:
        try:
            proc.wait(timeout=10)
        except Exception:
            pass


def serve_client(api_port):
    port = free_port()
    env = dict(os.environ, CNA_API=f"http://127.0.0.1:{api_port}")
    start(["node", VITE, "--port", str(port), "--strictPort", "--host", "127.0.0.1"],
          cwd=CLIENT, env=env)
    if not wait_for(f"http://127.0.0.1:{port}/", 60):
        raise RuntimeError("the Vite dev server did not start")
    return port


# ---------------------------------------------------------------------------
# page helpers

PROBE = "() => window.__canvas.probe()"


def probe(page):
    return page.evaluate(PROBE)


def settle(page):
    """Wait for any refetch to land and the engine to take it."""
    page.wait_for_function("() => !document.querySelector('.stage-busy')", timeout=30000)
    page.wait_for_timeout(250)


def canvas_box(page):
    return page.locator(".network-canvas").bounding_box()


def node_view(page, name):
    return page.evaluate("""(name) => {
      const e = window.__canvas;
      const n = e.probe().nodes.find(n => n.name === name);
      return n && { x: e.t.sx(n.x), y: e.t.sy(n.y), wx: n.x, wy: n.y, w: n.w,
                    scale: e.t.scale, lod: e.t.lod };
    }""", name)


def clickable_point(page, name):
    """A point on `name`'s card where it is the topmost card, in page coords."""
    return page.evaluate("""(name) => {
      const e = window.__canvas;
      const p = e.probe();
      const H = 202;
      const sel = new Set(p.selection);
      const order = [...p.nodes.filter(n => !sel.has(n.name)), ...p.nodes.filter(n => sel.has(n.name))];
      const card = p.nodes.find(n => n.name === name);
      const box = document.querySelector('.network-canvas').getBoundingClientRect();
      for (const fy of [0.35, 0.1, 0.45, -0.2, -0.4, 0.2]) {
        for (const fx of [0, -0.3, 0.3, -0.42, 0.42]) {
          const wx = card.x + fx * card.w, wy = card.y + fy * H;
          const top = [...order].reverse().find(n =>
            wx >= n.x - n.w / 2 && wx <= n.x + n.w / 2 && wy >= n.y - H / 2 && wy <= n.y + H / 2);
          const sx = e.t.sx(wx), sy = e.t.sy(wy);
          if (top && top.name === name && sx > 4 && sy > 4 && sx < box.width - 4 && sy < box.height - 4)
            return { x: box.left + sx, y: box.top + sy };
        }
      }
      return null;
    }""", name)


def pixel(page, sx, sy):
    """RGB of the canvas at a point in CSS pixels relative to the canvas."""
    return page.evaluate("""([sx, sy]) => {
      const c = document.querySelector('.network-canvas');
      const d = window.devicePixelRatio || 1;
      return Array.from(c.getContext('2d').getImageData(Math.round(sx * d), Math.round(sy * d), 1, 1).data).slice(0, 3);
    }""", [sx, sy])


def set_view(page, lod, name):
    page.evaluate("""([lod, name]) => {
      const e = window.__canvas;
      const p = e.probe();
      const n = p.nodes.find(n => n.name === name);
      e.t.scale = lod / 1.5;
      e.t.centerOn(n.x, n.y, p.viewport.w, p.viewport.h);
      e.invalidate();
    }""", [lod, name])
    page.wait_for_timeout(150)


def context_menu(page, name, item):
    point = clickable_point(page, name)
    page.mouse.click(point["x"], point["y"], button="right")
    page.wait_for_selector(".context-menu")
    page.locator(".context-menu button", has_text=item).first.click()
    page.wait_for_timeout(100)


def status(page):
    return page.locator(".statusbar .message").inner_text()


def shot(page, name):
    page.screenshot(path=os.path.join(OUT, name))


# The canvas has furniture floating on it: the tool rail across the top left,
# the legend bottom left, the minimap bottom right. This is empty canvas.
EMPTY_Y = 200


def luminance(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


# ---------------------------------------------------------------------------

def run_interaction(browser, api_port, client_port):
    page = browser.new_page(viewport={"width": 1500, "height": 860}, device_scale_factor=1.5)
    console = []
    page.on("console", lambda m: console.append(f"{m.type}: {m.text}")
            if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: console.append(f"pageerror: {e}"))
    page.goto(f"http://127.0.0.1:{client_port}/")
    page.wait_for_function("() => window.__canvas && window.__canvas.probe().nodes.length > 0",
                           timeout=30000)
    settle(page)

    truth = api(api_port, "/api/graph")
    names = {n["name"] for n in truth["nodes"]}
    roles = {n["name"]: n["role"] for n in truth["nodes"]}
    neighbours = {n: set() for n in names}
    for e in truth["edges"]:
        neighbours[e["u"]].add(e["v"])
        neighbours[e["v"]].add(e["u"])

    print("\n== cards ==")
    p = probe(page)
    check("every entity in the projection is a card",
          {n["name"] for n in p["nodes"]} == names, f"{len(p['nodes'])} cards")
    check("every link in the projection is an edge", len(p["edges"]) == len(truth["edges"]),
          f"{len(p['edges'])} edges")
    fitted = p["lod"]
    check("the network is fitted on load", 0.04 <= fitted <= 6.0, f"{fitted * 100:.0f}%")
    shot(page, "canvas_default.png")

    photographed = [n["name"] for n in truth["nodes"] if n["has_photo"]]
    if photographed:
        who = photographed[0]
        set_view(page, 1.0, who)
        v = node_view(page, who)
        colours = {tuple(pixel(page, v["x"] + dx * v["scale"], v["y"] - 60 * v["scale"] + dy * v["scale"]))
                   for dx in (-30, -10, 10, 30) for dy in (-20, 0, 20)}
        check("a stored photo is drawn on its card", len(colours) >= 6,
              f"{who}: {len(colours)} distinct colours in the photo area")

    print("\n== level of detail ==")
    subject = next(n for n in ("Manoj Dutta", *sorted(names)) if n in names)
    samples = {}
    for lod in (1.0, 0.4):
        set_view(page, lod, subject)
        v = node_view(page, subject)
        # A point in the lower photo area, left of centre: photo ground on the
        # detailed card, the name block's solid ground on the zoomed-out one.
        samples[lod] = pixel(page, v["x"] - 80 * v["scale"], v["y"] + 23 * v["scale"])
        shot(page, f"canvas_lod{int(lod * 100):03d}.png")
    # Judged against the engine's own palette, so a re-dress does not make
    # the check pass or fail by accident of which ground is brighter.
    inks = page.evaluate("""() => {
      const p = window.__canvas.palette;
      return { top: p.PHOTO_TOP, bottom: p.PHOTO_BOTTOM, label: p.CARD_BOTTOM };
    }""")
    rgb = {k: [int(h[i:i + 2], 16) for i in (1, 3, 5)] for k, h in inks.items()}
    in_photo = all(min(a, b) - 4 <= c <= max(a, b) + 4
                   for a, b, c in zip(rgb["top"], rgb["bottom"], samples[1.0]))
    on_label = all(abs(a - c) <= 4 for a, c in zip(rgb["label"], samples[0.4]))
    check("at 100% the card shows its photo block", in_photo, f"rgb{tuple(samples[1.0])}")
    check("at 40% the card switches to the zoomed-out name block", on_label,
          f"rgb{tuple(samples[0.4])}")

    print("\n== wheel zoom ==")
    page.locator(".rail-button[title^='Fit the whole network']").click()
    page.wait_for_timeout(150)
    anchor = clickable_point(page, subject)
    before = node_view(page, subject)
    page.mouse.move(anchor["x"], anchor["y"])
    page.mouse.wheel(0, -100)
    page.wait_for_timeout(200)
    after = node_view(page, subject)
    check("one wheel notch zooms 1.2x", abs(after["lod"] / before["lod"] - 1.2) < 1e-3,
          f"{before['lod'] * 100:.0f}% -> {after['lod'] * 100:.0f}%")
    box = canvas_box(page)
    world_under = page.evaluate("([x, y]) => window.__canvas.t.toWorld(x, y)",
                                [anchor["x"] - box["x"], anchor["y"] - box["y"]])
    check("the point under the cursor stays put",
          abs(world_under[0] - (before["wx"] + (anchor["x"] - box["x"] - before["x"]) / before["scale"])) < 1.5)
    badge = page.locator(".zoom-badge").inner_text()
    check("the zoom badge follows", badge == f"{round(after['lod'] * 100)}%", badge)

    print("\n== selection and focus+context ==")
    page.dblclick(".network-canvas", position={"x": 12, "y": 200})
    page.wait_for_timeout(150)
    check("double-click refits", abs(probe(page)["lod"] - fitted) < 1e-6)
    # The busiest card that is not buried under another one.
    first = next(n for n in sorted(names, key=lambda n: -len(neighbours[n]))
                 if clickable_point(page, n))
    pt = clickable_point(page, first)
    page.mouse.click(pt["x"], pt["y"])
    page.wait_for_timeout(150)
    p = probe(page)
    check("a click selects the card", p["selection"] == [first], first)
    focus = {first} | neighbours[first]
    emphasis = {n["name"]: n["emphasis"] for n in p["nodes"]}
    check("it and its direct contacts are lifted",
          all(emphasis[n] == "focus" for n in focus), f"{len(focus)} in focus")
    check("everything else fades", all(emphasis[n] == "dim" for n in names - focus),
          f"{len(names - focus)} dimmed")
    edge_emph = {(e["u"], e["v"]): e["emphasis"] for e in p["edges"]}
    check("links touching the selection are accented",
          all(v == "focus" for (u, w), v in edge_emph.items() if first in (u, w)))
    page.wait_for_selector(".inspector-body .kv")
    check("the inspector shows the clicked entity",
          page.locator(".inspector-body .subject-name").inner_text() == first
          and first in page.locator(".inspector-body .kv").first.inner_text())

    second = next(n for n in sorted(names) if n not in focus) if names - focus else None
    if second:
        pt = clickable_point(page, second)
        page.keyboard.down("Control")
        page.mouse.click(pt["x"], pt["y"])
        page.keyboard.up("Control")
        page.wait_for_timeout(100)
        check("Ctrl-click adds to the selection",
              set(probe(page)["selection"]) == {first, second})

    page.mouse.click(box["x"] + 12, box["y"] + EMPTY_Y)
    page.wait_for_timeout(100)
    p = probe(page)
    check("a click on empty canvas clears it", p["selection"] == [])
    check("  -> and every card returns to normal",
          all(n["emphasis"] == "normal" for n in p["nodes"]))

    print("\n== dragging ==")
    mover = next(n for n in sorted(names, key=lambda n: len(neighbours[n]))
                 if clickable_point(page, n))
    start_view = node_view(page, mover)
    pt = clickable_point(page, mover)
    page.mouse.move(pt["x"], pt["y"])
    page.mouse.down()
    page.mouse.move(pt["x"] + 30, pt["y"] + 20, steps=4)
    page.mouse.move(pt["x"] + 60, pt["y"] + 40, steps=4)
    page.mouse.up()
    page.wait_for_timeout(100)
    moved = node_view(page, mover)
    check("dragging a card moves it", abs(moved["wx"] - start_view["wx"] - 60 / start_view["scale"]) < 1.5
          and abs(moved["wy"] - start_view["wy"] - 40 / start_view["scale"]) < 1.5,
          f"{mover} by ({moved['wx'] - start_view['wx']:.0f}, {moved['wy'] - start_view['wy']:.0f}) scene units")
    check("  -> and a drag is not a click", probe(page)["selection"] == [mover])
    arrangement = {n["name"]: (n["x"], n["y"]) for n in probe(page)["nodes"]}

    page.locator("#predicted").check()
    settle(page)
    p = probe(page)
    kept = {n["name"]: (n["x"], n["y"]) for n in p["nodes"]}
    check("a dragged arrangement survives a projection change",
          all(abs(kept[n][0] - xy[0]) < 1 and abs(kept[n][1] - xy[1]) < 1
              for n, xy in arrangement.items() if n in kept),
          "predicted links toggled on")
    hyp = api(api_port, "/api/graph", hypotheses="true")
    check("predicted links appear as edges", len(p["edges"]) == len(hyp["edges"]),
          f"{len(truth['edges'])} -> {len(p['edges'])}")
    shot(page, "canvas_predicted.png")
    page.locator("#predicted").uncheck()
    settle(page)

    print("\n== panning ==")
    pt = clickable_point(page, first)
    page.mouse.click(pt["x"], pt["y"])
    ox0 = page.evaluate("() => window.__canvas.t.ox")
    page.mouse.move(box["x"] + 12, box["y"] + EMPTY_Y)
    page.mouse.down()
    page.mouse.move(box["x"] + 112, box["y"] + EMPTY_Y + 50, steps=5)
    page.mouse.up()
    page.wait_for_timeout(100)
    ox1 = page.evaluate("() => window.__canvas.t.ox")
    check("dragging empty canvas pans", abs((ox1 - ox0) - 100) < 1, f"{ox1 - ox0:+.0f}px")
    check("  -> without dropping the selection", probe(page)["selection"] == [first])

    print("\n== tooltips and evidence ==")
    page.dblclick(".network-canvas", position={"x": 12, "y": 200})
    pt = clickable_point(page, first)
    page.mouse.move(pt["x"], pt["y"])
    page.mouse.move(pt["x"] + 2, pt["y"] + 1)
    page.wait_for_selector(".canvas-tooltip", timeout=3000)
    check("hovering a card shows its tooltip", first in page.locator(".canvas-tooltip").inner_text())

    target_edge = page.evaluate("""() => {
      const e = window.__canvas, p = e.probe(), H = 202;
      const box = document.querySelector('.network-canvas').getBoundingClientRect();
      const byName = Object.fromEntries(p.nodes.map(n => [n.name, n]));
      for (const edge of p.edges) {
        const a = byName[edge.u], b = byName[edge.v];
        for (const f of [0.5, 0.4, 0.6, 0.3, 0.7]) {
          const wx = a.x + (b.x - a.x) * f, wy = a.y + (b.y - a.y) * f;
          const covered = p.nodes.some(n => Math.abs(wx - n.x) <= n.w / 2 + 12 && Math.abs(wy - n.y) <= H / 2 + 12);
          if (!covered) return { u: edge.u, v: edge.v, x: box.left + e.t.sx(wx), y: box.top + e.t.sy(wy) };
        }
      }
      return null;
    }""")
    if check("an edge is clickable somewhere clear of the cards", target_edge is not None):
        page.mouse.click(target_edge["x"], target_edge["y"])
        # As on the desktop, a line opens the Evidence tab at that link.
        detail = page.locator(".tab-pane.active .evidence-detail")
        detail.wait_for(timeout=5000)
        # The tab opens before its rows have arrived, and shows its empty line
        # until they do.
        page.wait_for_function(
            "() => { const el = document.querySelector('.tab-pane.active .evidence-detail');"
            " return el && !/Loading|Select a link above/.test(el.textContent || ''); }",
            timeout=10000)
        head = detail.inner_text().splitlines()[0]
        check("clicking a link opens its evidence",
              target_edge["u"] in head and target_edge["v"] in head, head)
        page.locator(".center-tab[data-tab='graph']").click()
        settle(page)

    print("\n== five layouts ==")
    seen = {}
    for label in ("Organic", "Hierarchy", "Circular", "Grid", "Radial"):
        button = page.locator(f".rail-button[title^='{label}']")
        button.click()
        settle(page)
        p = probe(page)
        seen[label] = tuple(sorted((n["name"], round(n["x"]), round(n["y"])) for n in p["nodes"]))
        check(f"{label} lays out every card", len(p["nodes"]) == len(names))
        check(f"  -> and its rail button is the pressed one",
              button.get_attribute("aria-pressed") == "true")
        if label == "Hierarchy":
            shot(page, "canvas_hierarchy.png")
            ys = {n["name"]: n["y"] for n in p["nodes"]}
            gatekeepers = [n for n in names if roles.get(n) in ("Gatekeeper", "Broker")]
            hubs = [n for n in names if roles.get(n) == "Hub"]
            if gatekeepers and hubs:
                check("hierarchy puts brokers above hubs, not the most-connected on top",
                      max(ys[g] for g in gatekeepers) < min(ys[h] for h in hubs),
                      f"{', '.join(gatekeepers)} over {', '.join(hubs)}")
    check("the five layouts are five different arrangements", len(set(seen.values())) == 5)
    page.locator(".rail-button[title^='Organic']").click()
    settle(page)

    print("\n== path tracing ==")
    ends = [n for n in sorted(names, key=lambda n: len(neighbours[n])) if clickable_point(page, n)]
    source, target = ends[0], ends[1]
    truth_path = None
    for candidate in ends[1:]:
        try:
            trial = api(api_port, "/api/path", source=source, target=candidate)
        except Exception:
            continue
        if len(trial["hops"]) >= 2:
            truth_path, target = trial, candidate
            break
    if check("a multi-hop path exists to trace", truth_path is not None, f"{source} -> {target}"):
        context_menu(page, source, "Set as path source")
        check("the source is announced", f"Path source set to {source}" in status(page))
        context_menu(page, target, f"Trace path from {source}")
        page.wait_for_function("() => window.__canvas.probe().mode === 'path'", timeout=5000)
        p = probe(page)
        check("the traced route is the API's route", p["path"] == truth_path["path"],
              " -> ".join(p["path"]))
        on_path = set(p["path"])
        emphasis = {n["name"]: n["emphasis"] for n in p["nodes"]}
        check("cards on the path are lifted, the rest fade",
              all(emphasis[n] == ("focus" if n in on_path else "dim") for n in names))
        hops = {frozenset(h) for h in truth_path["hops"]}
        check("only the path's own links are accented",
              all((e["emphasis"] == "focus") == (frozenset((e["u"], e["v"])) in hops) for e in p["edges"]))
        message = status(page)
        check("the weakest link is reported, not just the route", "weakest link" in message, message)
        shot(page, "canvas_path.png")
        context_menu(page, target, "Clear traced path")
        p = probe(page)
        check("clearing the path forgets it", p["path"] == [] and p["mode"] == "focus")

    print("\n== exploring ==")
    hub = next(n for n in sorted(names, key=lambda n: -len(neighbours[n]))
               if clickable_point(page, n))
    context_menu(page, hub, "Explore from here")
    settle(page)
    ego = api(api_port, "/api/ego", root=hub, depth=1)
    bar = page.locator(".explore-bar")
    check("the explore banner states what is hidden",
          bar.is_visible() and f"showing {ego['ego']['shown']} of {ego['ego']['total']}" in bar.inner_text(),
          bar.inner_text() if bar.count() else "no banner")
    check("only the ego network is drawn", len(probe(page)["nodes"]) == ego["ego"]["shown"])
    shot(page, "canvas_explore.png")
    bar.locator("button", has_text="+ hop").click()
    settle(page)
    ego2 = api(api_port, "/api/ego", root=hub, depth=2)
    check("+ hop reaches one step further", len(probe(page)["nodes"]) == ego2["ego"]["shown"],
          f"{ego['ego']['shown']} -> {ego2['ego']['shown']}")
    bar.locator("button", has_text="Show whole network").click()
    settle(page)
    check("showing the whole network again drops the banner",
          len(probe(page)["nodes"]) == len(names) and page.locator(".explore-bar").count() == 0)

    print("\n== projection filters ==")
    slider = page.locator("#confidence")
    slider.focus()
    page.keyboard.press("End")
    for _ in range(3):
        page.keyboard.press("ArrowLeft")
    settle(page)
    floor = api(api_port, "/api/graph", min_confidence="0.96")
    p = probe(page)
    check("the confidence floor hides weak links",
          len(p["edges"]) == len(floor["edges"]) and len(p["nodes"]) == len(floor["nodes"]),
          f"≥ 0.96: {len(p['nodes'])} cards, {len(p['edges'])} links")
    page.keyboard.press("Home")
    settle(page)

    page.locator("#cases").click()
    page.locator("#cases-all").uncheck()
    settle(page)
    check("deselecting every case shows nothing, not everything",
          len(probe(page)["nodes"]) == 0 and page.locator(".stage-empty").is_visible(),
          page.locator(".stage-empty").inner_text() if page.locator(".stage-empty").count() else "")
    firs = api(api_port, "/api/overview")["firs"]
    page.locator(f"[id='case-{firs[0]}']").check()
    settle(page)
    one = api(api_port, "/api/graph", cases=firs[0])
    check("one case shows that case's people",
          {n["name"] for n in probe(page)["nodes"]} == {n["name"] for n in one["nodes"]},
          f"FIR {firs[0]}: {len(one['nodes'])} cards")
    page.locator("#cases-all").check()
    settle(page)
    page.keyboard.press("Escape")
    check("  -> and Escape closes the Cases popup", page.locator("#cases[aria-expanded='false']").count() == 1)
    check("all cases again", len(probe(page)["nodes"]) == len(names))

    print("\n== minimap ==")
    set_view(page, 2.0, hub)
    mm = page.locator(".minimap").bounding_box()
    page.mouse.click(mm["x"] + mm["width"] / 2, mm["y"] + mm["height"] / 2)
    page.wait_for_timeout(150)
    centre = page.evaluate("""() => {
      const e = window.__canvas, p = e.probe();
      return e.t.toWorld(p.viewport.w / 2, p.viewport.h / 2);
    }""")
    bounds = page.evaluate("""() => {
      const p = window.__canvas.probe(), H = 202;
      const xs = p.nodes.flatMap(n => [n.x - n.w / 2, n.x + n.w / 2]);
      const ys = p.nodes.flatMap(n => [n.y - H / 2, n.y + H / 2]);
      return [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
    }""")
    check("clicking the minimap moves the view there",
          abs(centre[0] - bounds[0]) < 40 and abs(centre[1] - bounds[1]) < 40,
          f"centre ({centre[0]:.0f}, {centre[1]:.0f}) vs network ({bounds[0]:.0f}, {bounds[1]:.0f})")

    print("\n== console ==")
    errors = [c for c in console if c.startswith(("error", "pageerror"))]
    check("no errors in the browser console", not errors, "; ".join(errors[:3]))
    warnings.extend(c for c in console if c.startswith("warning"))
    page.close()


def run_scale(browser, factor=25):
    api_port = free_port()
    start([sys.executable, os.path.join(DEMO, "tools", "serve_scaled.py"), str(factor),
           "--port", str(api_port)], cwd=DEMO)
    if not wait_for(f"http://127.0.0.1:{api_port}/api/health", 120):
        check(f"the {factor}x API started", False)
        return
    client_port = serve_client(api_port)
    page = browser.new_page(viewport={"width": 1500, "height": 860}, device_scale_factor=1.5)
    page.goto(f"http://127.0.0.1:{client_port}/")
    page.wait_for_function("() => window.__canvas && window.__canvas.probe().nodes.length > 0",
                           timeout=120000)
    settle(page)
    truth = api(api_port, "/api/graph")
    p = probe(page)
    print(f"\n== {factor}x the demo data ==")
    check("every card is on the canvas", len(p["nodes"]) == len(truth["nodes"]),
          f"{len(p['nodes'])} cards, {len(p['edges'])} links")
    shot(page, f"canvas_scale{factor}.png")

    fitted = page.evaluate("() => window.__canvas.benchmark(60)")
    name = p["nodes"][len(p["nodes"]) // 2]["name"]
    set_view(page, 1.0, name)
    reading = page.evaluate("() => window.__canvas.benchmark(60)")
    for label, b in (("fitted", fitted), ("at 100%", reading)):
        print(f"       {label:8}: pan {b['panMs']:.2f} ms/frame (worst {b['worstPanMs']:.1f}), "
              f"cold rasterise {b['rasterMs']:.0f} ms + first upload {b['firstBlitMs']:.0f} ms, "
              f"{b['cardsDrawn']} cards")
    # What a user feels is the frame interval, not a synchronous timing: a
    # timed draw followed by a forced readback stalls the GPU pipeline and
    # reports several times the real cost. So panning is judged on
    # requestAnimationFrame intervals during a sustained pan.
    PAN = """async () => {
      const e = window.__canvas;
      const gaps = [];
      let last = performance.now();
      for (let i = 0; i < 120; i++) {
        e.t.ox += (i % 60 < 30) ? 2 : -2;
        e.invalidate();
        await new Promise(r => requestAnimationFrame(r));
        const now = performance.now(); gaps.push(now - last); last = now;
      }
      gaps.shift();
      gaps.sort((a, b) => a - b);
      return { median: gaps[Math.floor(gaps.length / 2)], p90: gaps[Math.floor(gaps.length * 0.9)],
               worst: gaps[gaps.length - 1] };
    }"""
    for label, prep in (("the whole network", lambda: page.dblclick(".network-canvas", position={"x": 12, "y": 200})),
                        ("while reading cards", lambda: set_view(page, 1.0, name))):
        prep()
        page.wait_for_timeout(1500)  # let any re-rasterising finish first
        pan = page.evaluate(PAN)
        check(f"panning {label} holds 60 fps",
              pan["median"] < 18 and pan["p90"] < 34,
              f"median {pan['median']:.1f} ms, p90 {pan['p90']:.1f}, worst {pan['worst']:.1f}")

    # A wheel gesture invalidates every card and the whole edge layer. While
    # the wheel is moving, both are shown scaled from what was already drawn;
    # once it is still, they are redrawn crisp. So the gesture itself must stay
    # interactive, and the settle must finish.
    before = probe(page)
    zoom = page.evaluate("""async () => {
      const e = window.__canvas;
      const canvas = document.querySelector('.network-canvas');
      const box = canvas.getBoundingClientRect();
      const wheel = (dy) => canvas.dispatchEvent(new WheelEvent('wheel', {
        deltaY: dy, deltaMode: 0, clientX: box.left + box.width / 2,
        clientY: box.top + box.height / 2, bubbles: true, cancelable: true }));
      const frame = () => new Promise(r => requestAnimationFrame(r));
      const gesture = [];
      let last = performance.now();
      // six notches out, one every three frames: a flick of the wheel
      for (let i = 0; i < 18; i++) {
        if (i % 3 === 0) wheel(100);
        await frame();
        const now = performance.now(); gesture.push(now - last); last = now;
      }
      const settle = [];
      for (let i = 0; i < 60; i++) {
        await frame();
        const now = performance.now(); settle.push(now - last); last = now;
      }
      gesture.shift();
      return { lod: e.t.lod, gestureWorst: Math.max(...gesture), settleWorst: Math.max(...settle) };
    }""")
    after = probe(page)
    print(f"       wheel gesture: 6 notches to {zoom['lod'] * 100:.0f}%, "
          f"{after['rasters'] - before['rasters']} cards and "
          f"{after['edgeRenders'] - before['edgeRenders']} edge layers redrawn")
    check("a wheel gesture stays interactive while it lasts", zoom["gestureWorst"] < 34,
          f"worst frame {zoom['gestureWorst']:.0f} ms")
    check("  -> and settles to crisp once the wheel is still",
          after["edgeRenders"] > before["edgeRenders"] and zoom["settleWorst"] < 120,
          f"settle frame {zoom['settleWorst']:.0f} ms, while nothing is moving")
    page.close()


def main():
    api_port = free_port()
    start([sys.executable, "-m", "uvicorn", "web.api.main:app", "--port", str(api_port),
           "--log-level", "warning"], cwd=DEMO)
    try:
        if not wait_for(f"http://127.0.0.1:{api_port}/api/health", 60):
            check("the API started", False)
            return
        client_port = serve_client(api_port)
        with sync_playwright() as pw:
            browser = None
            for channel in ("chrome", "msedge"):
                try:
                    browser = pw.chromium.launch(channel=channel, headless=True)
                    break
                except Exception:
                    continue
            if browser is None:
                skip("no installed Chrome or Edge for Playwright to drive")
            try:
                run_interaction(browser, api_port, client_port)
                run_scale(browser)
            finally:
                browser.close()
    finally:
        stop_all()


main()
print(f"\n  screenshots in {OUT}")
for w in warnings[:5]:
    print(f"  note: {w}")
print()
if failures:
    print(f"{len(failures)} FAILED: " + "; ".join(failures))
    sys.exit(1)
print("ALL CHECKS PASSED")
