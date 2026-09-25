"""The web shell, driven in a real browser.

t_canvas covers the canvas; this covers everything around it. The command
surface (ribbon, menus, palette and its ranking) is compared against a live
desktop MainWindow rather than against constants, so the two front ends cannot
drift. The shell is then driven through shortcuts, the folding ribbon, the
panels, the URL, the theme, printing, and every kind of change to the case file.

Changes run against tools/serve_sandbox.py, which holds an in-memory copy of
the case file and a scratch folder for photos and sources, so nothing here can
touch data/. What the page shows is judged against what the API then returns.

Needs what t_canvas needs (Playwright, an installed Chrome or Edge, and
`npm install` in web/client) and reports SKIPPED without them.
"""
import json
import os
import socket
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zlib

from _bootstrap import DEMO, OUT

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ---------------------------------------------------------------------------
# the desktop's command surface, read in a child process so Qt and the
# browser never share one


def desktop_commands():
    os.environ.pop("QT_QPA_PLATFORM", None)
    sys.path.insert(0, DEMO)
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QFont
    from PyQt5.QtWidgets import QApplication, QLabel, QToolButton

    import fir_network_gui_modern as m

    app = QApplication([])
    app.setFont(QFont("Segoe UI", 9))
    w = m.MainWindow()
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.show()
    app.processEvents()

    ribbon = []
    for i in range(w.ribbon.tab_bar.count()):
        page = w.ribbon.pages.widget(i)
        groups = []
        for g in page.findChildren(m.QFrame):
            if g.objectName() != "RibbonGroup":
                continue
            items = []
            for k in range(g._grid.count()):
                button = g._grid.itemAt(k).widget()
                if isinstance(button, QToolButton) and button.defaultAction():
                    row, col, _, _ = g._grid.getItemPosition(k)
                    size = "large" if button.toolButtonStyle() == Qt.ToolButtonTextUnderIcon else "small"
                    items.append((col, row, button.defaultAction().text(), size))
            items.sort()
            groups.append({"caption": g.findChild(QLabel, "RibbonCaption").text(),
                           "items": [[text, size] for _, _, text, size in items]})
        ribbon.append({"name": w.ribbon.tab_bar.tabText(i), "groups": groups})

    menus = []
    for action in w._menu_bar.actions():
        menu = action.menu()
        if menu is None:
            continue
        items = ["-" if a.isSeparator() else a.text() for a in menu.actions() if a.menu() is None]
        menus.append({"title": menu.title().replace("&", ""), "items": items})

    palette = [[label, group, action.shortcut().toString()] for label, group, action in w._commands]
    print(json.dumps({"ribbon": ribbon, "menus": menus, "palette": palette}))


if "--desktop-commands" in sys.argv:
    desktop_commands()
    sys.exit(0)

# ---------------------------------------------------------------------------

CLIENT = os.path.join(DEMO, "web", "client")
VITE = os.path.join(CLIENT, "node_modules", "vite", "bin", "vite.js")
failures = []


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

sys.path.insert(0, DEMO)
from core.navigation import fuzzy_score  # noqa: E402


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


API = {"port": 0}


def api(path, **params):
    query = ("?" + urllib.parse.urlencode(params)) if params else ""
    with urllib.request.urlopen(f"http://127.0.0.1:{API['port']}{path}{query}") as r:
        return json.loads(r.read())


def norm(label):
    """A menu label as the palette keys it: no mnemonics, single spaces."""
    return " ".join(label.replace("&", "").split())


def command_key(label):
    """MainWindow._command_key."""
    text = label.replace("&", "").strip().rstrip(".").lower()
    for filler in (" analysis", " analyses", "network ", " entity",
                   " identities", " case", " person", " links"):
        text = text.replace(filler, " ")
    return " ".join(text.split())


def png_bytes(width=8, height=10):
    """A tiny valid PNG, so the photo check needs no fixture file."""
    rows = b"".join(b"\x00" + b"".join(bytes([x * 30 % 256, y * 25 % 256, 120]) for x in range(width))
                    for y in range(height))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------------------
# page helpers

def active_tab(page):
    return page.locator(".center-tab[aria-selected='true'] .center-tab-title").inner_text()


def palette_run(page, text):
    page.keyboard.press("Escape")
    page.keyboard.press("Control+k")
    page.wait_for_selector(".palette-input")
    page.fill(".palette-input", text)
    page.wait_for_timeout(120)
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)


def settle(page, ms=350):
    page.wait_for_timeout(ms)
    page.wait_for_function("() => !document.querySelector('.stage-busy')", timeout=30000)


def open_ribbon_page(page, name):
    """Bring a ribbon page up, without folding the ribbon.

    Clicking the tab that is already open is the fold gesture, so a check that
    wants that page's buttons has to look before it clicks.
    """
    if page.locator(".ribbon-tab[aria-selected='true']").inner_text() != name:
        page.locator(".ribbon-tab", has_text=name).click()
    if page.locator(".ribbon-body").count() == 0:
        page.locator(".ribbon-fold").click()
    page.wait_for_selector(".ribbon-body:not(.flyout)")
    page.wait_for_timeout(80)


def dialog(page, title):
    return page.locator(f".dialog[aria-label='{title}']")


def clickable_point(page, name):
    """A point on `name`'s card where it is the topmost card, in page coords."""
    return page.evaluate("""(name) => {
      const e = window.__canvas, p = e.probe(), H = 202;
      const sel = new Set(p.selection);
      const order = [...p.nodes.filter(n => !sel.has(n.name)), ...p.nodes.filter(n => sel.has(n.name))];
      const card = p.nodes.find(n => n.name === name);
      const box = document.querySelector('.network-canvas').getBoundingClientRect();
      if (!card) return null;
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


WEB_TABLES = """async () => {
  const m = await import('/src/commands.ts');
  return {
    ribbon: m.RIBBON.map(p => ({ name: p.name, groups: p.groups.map(g => ({
      caption: g.caption,
      items: g.items.map(i => [m.command(i.command).label, i.size]) })) })),
    menus: m.MENUS.map(x => ({ title: x.title, items: x.items.map(i => i === '-' ? '-' : i.label) })),
    palette: m.PALETTE.map(e => [e.label, e.group, e.command.shortcut || '']),
  };
}"""


# ---------------------------------------------------------------------------

def check_command_surface(page, desk):
    print("\n== the command surface matches the desktop ==")
    web = page.evaluate(WEB_TABLES)

    check("the ribbon has the desktop's pages, groups and commands, in order",
          web["ribbon"] == desk["ribbon"],
          "" if web["ribbon"] == desk["ribbon"] else
          json.dumps([(a, b) for a, b in zip(web["ribbon"], desk["ribbon"]) if a != b])[:400])

    # "Exit" closes a desktop window; a page cannot close the tab it runs in.
    desk_menus = []
    for menu in desk["menus"]:
        items = [norm(i) if i != "-" else i for i in menu["items"] if i != "Exit"]
        while items and items[-1] == "-":
            items.pop()
        desk_menus.append({"title": menu["title"], "items": items})
    web_menus = [{"title": m["title"], "items": [norm(i) if i != "-" else i for i in m["items"]]}
                 for m in web["menus"]]
    check("the menus have the desktop's titles and items (Exit aside)", web_menus == desk_menus,
          "" if web_menus == desk_menus else
          json.dumps([(a, b) for a, b in zip(web_menus, desk_menus) if a != b])[:400])

    desk_palette = [(command_key(label), group) for label, group, _ in desk["palette"]
                    if label != "Exit"]
    web_palette = [(command_key(label), group) for label, group, _ in web["palette"]]
    check("the palette lists the desktop's commands under the desktop's groups",
          sorted(desk_palette) == sorted(web_palette),
          f"only desktop: {sorted(set(desk_palette) - set(web_palette))}  "
          f"only web: {sorted(set(web_palette) - set(desk_palette))}")
    check("  -> each command once", len(set(web_palette)) == len(web_palette))

    # By what the key runs, not by which spelling carries it: the web shows a
    # command's shortcut on its menu spelling too ("Run Extraction (LLM)" is
    # "Open FIR document"), where the desktop builds that menu entry as its
    # own action and leaves it bare.
    def by_shortcut(rows):
        out = {}
        for label, _group, shortcut in rows:
            if shortcut:
                out.setdefault(shortcut, set()).add(command_key(label))
        return out

    desk_keys, web_keys = by_shortcut(desk["palette"]), by_shortcut(web["palette"])
    check("  -> with the desktop's shortcuts, on the desktop's commands",
          set(desk_keys) == set(web_keys)
          and all(desk_keys[k] <= web_keys[k] for k in desk_keys),
          f"desktop {sorted(set(desk_keys) - set(web_keys))} web {sorted(set(web_keys) - set(desk_keys))}")

    print("\n== the palette ranks as the desktop does ==")
    labels = sorted({label for label, _, _ in desk["palette"]} | {label for label, _, _ in web["palette"]})
    queries = ["", "d", "dis", "kps", "res", "rid", "path", "zoom", "zi", "light", "ask", "mov",
               "exp", "sel", "ev", "led", "nw", "q", "pho", "xyz", "Case", "ENT", "tr"]
    pairs = [(q, t) for q in queries for t in labels + ["Movement & Meetings...", "a·b", "x-y z/w"]]
    web_scores = page.evaluate("""async (pairs) => {
      const m = await import('/src/commands.ts');
      return pairs.map(([q, t]) => m.fuzzyScore(q, t));
    }""", pairs)
    mismatched = [(q, t, w, fuzzy_score(q, t)) for (q, t), w in zip(pairs, web_scores)
                  if w != fuzzy_score(q, t)]
    check(f"fuzzyScore agrees with core.navigation on {len(pairs)} pairs", not mismatched,
          str(mismatched[:4]))

    # CommandPalette._refilter, in Python, over the entries the web lists. The
    # labels have to be the web's own: the desktop stores "Movement  Meetings"
    # with its mnemonic ampersand stripped, and that one character moves the
    # entry by a point. Whether the two agree on *labels* is the check above;
    # this one is about the ordering rule.
    def expected_rank(query):
        scored = []
        for label, group, _ in web["palette"]:
            score = fuzzy_score(query, f"{group} {label}")
            if score is None:
                score = fuzzy_score(query, label)
            if score is not None:
                scored.append((score, label))
        scored.sort(key=lambda row: (-row[0], row[1]))
        return [label for _, label in scored[:60]]

    web_ranks = page.evaluate("""async (queries) => {
      const m = await import('/src/commands.ts');
      return queries.map(q => m.rankPalette(q).map(e => e.label));
    }""", queries)
    differ = [q for q, ranked in zip(queries, web_ranks) if ranked != expected_rank(q)]
    check("rankPalette orders results as CommandPalette does", not differ, f"differs for {differ}")

    print("\n== the ribbon draws its table ==")
    drawn = []
    for p in web["ribbon"]:
        open_ribbon_page(page, p["name"])
        groups = page.evaluate("""() => [...document.querySelectorAll('.ribbon-body .ribbon-group')].map(g => ({
          caption: g.querySelector('.ribbon-caption').textContent,
          items: [...g.querySelectorAll('[data-command]')].map(b => [
            b.querySelector('.label').innerText.replace(/\\s+/g, ' ').trim(),
            b.classList.contains('ribbon-large') ? 'large' : 'small']) }))""")
        drawn.append({"name": p["name"], "groups": groups})
    # a toggle's label follows its state ("Link Mode: ON"); at rest it is the table's
    check("each page renders exactly the registry's groups and buttons", drawn == web["ribbon"],
          "" if drawn == web["ribbon"] else json.dumps(drawn)[:300])
    open_ribbon_page(page, "Home")

    shown = []
    for index, menu in enumerate(web["menus"]):
        page.locator(".menu-title").nth(index).click()
        page.wait_for_selector(".menu-popup")
        items = page.evaluate("""() => [...document.querySelector('.menu-popup').children].map(el =>
          el.tagName === 'HR' ? '-' : el.innerText.replace(/^✓/, '').trim())""")
        shown.append({"title": menu["title"], "items": items})
        page.keyboard.press("Escape")
    check("each menu renders the registry's items", shown == web["menus"],
          "" if shown == web["menus"] else json.dumps(shown)[:300])


def check_palette_and_keys(page):
    print("\n== the palette and the keyboard ==")
    page.keyboard.press("Control+k")
    check("Ctrl+K opens the palette", page.locator(".palette").is_visible())
    page.fill(".palette-input", "disr")
    page.wait_for_timeout(100)
    first = page.locator(".palette-row").first.inner_text()
    check("  -> typing ranks the matching command first", first.startswith("Disruption analysis"), first)
    page.keyboard.press("Enter")
    settle(page)
    check("  -> Enter runs it", active_tab(page) == "Disruption", active_tab(page))
    check("  -> and closes the palette", page.locator(".palette").count() == 0)

    page.keyboard.press("Control+k")
    page.keyboard.press("Escape")
    check("Escape closes the palette", page.locator(".palette").count() == 0)
    page.locator(".command-search").click()
    check("the menu row's search opens the palette", page.locator(".palette").is_visible())
    page.keyboard.press("Escape")

    page.keyboard.press("Control+g")
    page.wait_for_timeout(150)
    check("Ctrl+G brings the graph forward", active_tab(page) == "Network Graph", active_tab(page))
    page.keyboard.press("Control+f")
    page.wait_for_timeout(250)
    check("Ctrl+F opens Find Entity", active_tab(page) == "Find Entity", active_tab(page))
    check("  -> with its search box focused",
          page.evaluate("() => !!document.activeElement?.closest('.find-entity')"))
    page.keyboard.press("Control+Shift+K")
    check("Ctrl+Shift+K opens the AI settings",
          dialog(page, "AI Provider and Key").is_visible() if page.wait_for_selector(".dialog", timeout=3000) else False)
    page.keyboard.press("Escape")
    check("  -> and Escape closes it", page.locator(".dialog").count() == 0)
    page.keyboard.press("Control+g")


def check_ribbon_fold(page):
    print("\n== the ribbon folds ==")
    open_ribbon_page(page, "Home")
    page.locator(".ribbon-tab[aria-selected='true']").click()
    check("clicking the open tab folds the body away", page.locator(".ribbon-body").count() == 0)
    page.locator(".ribbon-tab", has_text="View").click()
    check("  -> another tab opens as a flyout", page.locator(".ribbon-body.flyout").is_visible())
    before = page.evaluate("() => window.__canvas.probe().lod")
    page.locator("[data-command='zoom.in']").click()
    page.wait_for_timeout(250)
    check("  -> a command runs from the flyout",
          page.evaluate("() => window.__canvas.probe().lod") > before)
    check("  -> and the flyout closes behind it", page.locator(".ribbon-body").count() == 0)
    page.locator(".ribbon-fold").click()
    check("the fold button brings the body back, docked",
          page.locator(".ribbon-body").is_visible() and page.locator(".ribbon-body.flyout").count() == 0)


def check_panels(page):
    print("\n== panels ==")
    open_ribbon_page(page, "View")
    inspector = page.locator("[data-command='panel.inspector']")
    check("every panel starts shown, and says so",
          all(page.locator(f"[data-command='panel.{p}']").get_attribute("aria-pressed") == "true"
              for p in ("inspector", "entities", "log")))
    inspector.click()
    check("hiding the inspector removes it", page.locator(".dock.inspector").count() == 0
          and inspector.get_attribute("aria-pressed") == "false")
    inspector.click()
    check("  -> and showing it brings it back", page.locator(".dock.inspector").count() == 1)

    page.locator("[data-command='panel.entities']").click()
    check("with Entities hidden the bottom slot shows the log alone",
          page.locator(".dock.bottom [role='tab']").all_inner_texts() == ["Analysis Log"])
    page.locator("[data-command='panel.log']").click()
    check("with both hidden the bottom slot goes", page.locator(".dock.bottom").count() == 0)

    page.locator(".dock.inspector .dock-button").click()
    check("a dock's own close button hides it", page.locator(".dock.inspector").count() == 0)
    page.locator("[data-command='panels.reset']").click()
    page.wait_for_timeout(150)
    check("Reset panel layout brings every panel back",
          page.locator(".dock.inspector").count() == 1
          and page.locator(".dock.bottom [role='tab']").count() == 2)
    open_ribbon_page(page, "Home")


def check_routing(page, base):
    print("\n== the URL ==")
    page.goto(f"{base}#/analysis/disruption")
    settle(page)
    check("#/analysis/disruption opens Disruption", active_tab(page) == "Disruption", active_tab(page))
    page.goto(f"{base}#/case/12%2F18")
    settle(page)
    check("#/case/12%2F18 opens that case",
          active_tab(page) == "Case Detail" and "12/18" in page.locator(".case-detail").inner_text())
    page.go_back()
    settle(page)
    check("Back returns to the previous view", active_tab(page) == "Disruption", active_tab(page))
    page.goto(f"{base}#/entity/Manoj%20Dutta")
    settle(page, 800)
    check("#/entity/… opens the subject's dossier", active_tab(page) == "Manoj Dutta"
          and page.locator(".dossier-scroll").is_visible())
    page.goto(f"{base}#/graph?conf=0.9&layout=grid")
    settle(page, 800)
    lenses = lambda: (page.locator("#confidence").input_value(),  # noqa: E731
                      page.locator(".rail-button[aria-pressed='true']").get_attribute("title").split("\n")[0])
    check("#/graph?conf=0.9&layout=grid sets the floor and the layout", lenses() == ("90", "Grid"),
          str(lenses()))
    page.reload()
    page.wait_for_function("() => window.__canvas && window.__canvas.probe().nodes.length > 0", timeout=30000)
    settle(page)
    check("  -> and a reload keeps both", lenses() == ("90", "Grid"), str(lenses()))
    check("  -> and the API was asked for exactly that",
          len(page.evaluate("() => window.__canvas.probe().edges")) ==
          len(api("/api/graph", min_confidence="0.9")["edges"]))
    page.goto(f"{base}#/graph")
    settle(page, 600)


def check_theme(page):
    print("\n== the theme ==")
    light = page.evaluate("""async () => (await import('/src/theme/palette.ts')).LIGHT.PANEL_BG""")
    dark = page.evaluate("""async () => (await import('/src/theme/palette.ts')).DARK.PANEL_BG""")
    token = lambda: page.evaluate(  # noqa: E731
        "() => getComputedStyle(document.documentElement).getPropertyValue('--panel-bg').trim()")
    check("the shell starts dark, from the web palette", token() == dark, token())
    palette_run(page, "Light theme")
    check("Light theme switches every token",
          page.evaluate("() => document.documentElement.dataset.theme") == "light" and token() == light)
    palette_run(page, "Light theme")
    check("  -> and back", token() == dark)


def check_print(page, base):
    print("\n== print ==")
    page.evaluate("""() => {
      window.__printed = [];
      window.print = () => {
        const root = document.getElementById('print-root');
        window.__printed.push({
          printing: document.body.classList.contains('printing'),
          images: root ? root.querySelectorAll('img').length : -1,
          canvases: root ? root.querySelectorAll('canvas').length : -1,
          paper: root ? root.querySelectorAll('.paper-page').length : -1,
          text: root ? root.innerText.slice(0, 200) : '',
        });
        window.dispatchEvent(new Event('afterprint'));
      };
    }""")
    page.keyboard.press("Control+g")
    palette_run(page, "Print current view")
    printed = page.evaluate("() => window.__printed")
    check("printing the graph prints one copy of its pane", len(printed) == 1 and printed[0]["printing"])
    check("  -> with the canvas as a picture, not a live canvas",
          printed and printed[0]["images"] >= 1 and printed[0]["canvases"] == 0)
    check("  -> and puts the page back afterwards",
          page.locator("#print-root").count() == 0
          and not page.evaluate("() => document.body.classList.contains('printing')"))

    page.goto(f"{base}#/entity/Manoj%20Dutta")
    settle(page, 800)
    palette_run(page, "Print current view")
    printed = page.evaluate("() => window.__printed")
    check("printing a dossier prints its paper page only",
          printed and printed[-1]["paper"] == 1 and "Manoj Dutta" in printed[-1]["text"]
          and "Set Photo" not in printed[-1]["text"])
    page.goto(f"{base}#/graph")
    settle(page, 600)


def check_mutations(page, base):
    print("\n== changing the case file ==")
    people_before = {r["name"] for r in api("/api/entities")}

    palette_run(page, "Add person")
    person = dialog(page, "Add Person")
    person.locator("#person-name").fill("Suite Witness")
    person.locator("#person-phone").fill("9000000001")
    person.locator("button", has_text="OK").click()
    page.wait_for_timeout(800)
    rows = {r["name"] for r in api("/api/entities")}
    check("Add Person adds them to the case file", "Suite Witness" in rows - people_before)
    check("  -> and the Entities dock shows them",
          page.locator(".dock.bottom tbody tr", has_text="Suite Witness").count() == 1)

    palette_run(page, "New case")
    case = dialog(page, "New Case")
    case.locator("#case-fir").fill("99/26")
    case.locator("#case-station").fill("Suite PS")
    case.locator("#case-year").fill("2026")
    case.locator("#case-sections").fill("420 IPC")
    case.locator("input[placeholder='Name']").first.fill("Suite Accused")
    case.locator("button", has_text="OK").click()
    page.wait_for_timeout(900)
    firs = {c["fir_number"]: c for c in api("/api/cases")}
    check("New Case writes the case", "99/26" in firs and firs["99/26"]["police_station"] == "Suite PS")
    check("  -> and the case tree lists it", page.locator(".tree-row", has_text="FIR 99/26").count() == 1)
    check("  -> and the case filter offers it", "99/26" in api("/api/overview")["firs"])

    page.locator(".tree-row", has_text="FIR 99/26").click(button="right")
    page.locator(".context-menu button", has_text="Edit Case").click()
    edit = dialog(page, "Edit Case")
    edit.locator("#case-station").fill("Suite PS North")
    edit.locator("button", has_text="OK").click()
    page.wait_for_timeout(900)
    firs = {c["fir_number"]: c for c in api("/api/cases")}
    check("Edit Case changes it in place",
          firs["99/26"]["police_station"] == "Suite PS North" and len(firs) == len(set(firs)))

    # identity resolution: the fixture's A. Sharma / Anil Sharma pair
    queue = api("/api/resolution/candidates")
    if check("the review queue has the fixture's duplicate", len(queue) >= 1, f"{len(queue)} proposals"):
        palette_run(page, "Resolve identities")
        settle(page)
        pane = page.locator(".tab-pane.active")
        pane.locator(".data-table").first.locator("tbody tr").first.click()
        pane.locator("button", has_text="Merge selected").click()
        page.wait_for_timeout(900)
        resolved = api("/api/resolution/resolved")
        check("Merge selected records the decision", len(resolved) == 1, str([r["name"] for r in resolved]))
        check("  -> and the status bar stops asking for review",
              "no merges pending" in page.locator(".statusbar").inner_text())
        pane.locator(".data-table").nth(1).locator("tbody tr").first.click()
        pane.locator("button", has_text="Undo selected merge").click()
        page.wait_for_timeout(900)
        check("Undo selected merge deletes the decision",
              api("/api/resolution/resolved") == [] and len(api("/api/resolution/candidates")) == len(queue))

    # a link asserted on the canvas
    page.keyboard.press("Control+g")
    settle(page, 500)
    graph = api("/api/graph")
    linked = {frozenset((e["u"], e["v"])) for e in graph["edges"]}
    names = sorted(n["name"] for n in graph["nodes"])
    pair = next(((a, b) for a in names for b in names
                 if a < b and frozenset((a, b)) not in linked
                 and clickable_point(page, a) and clickable_point(page, b)), None)
    if check("two unlinked cards are both clickable", pair is not None):
        palette_run(page, "Link mode")
        for name in pair:
            point = clickable_point(page, name)
            page.mouse.click(point["x"], point["y"])
            page.wait_for_timeout(250)
        link = dialog(page, "Link Entities")
        link.locator("#link-relation").fill("suite link")
        link.locator("button", has_text="OK").click()
        page.wait_for_timeout(900)
        rows = api("/api/evidence/links")
        check("Link Mode asserts the link, with the analyst as its source",
              any({r["u"], r["v"]} == set(pair) and r["relation"] == "suite link" for r in rows))
        palette_run(page, "Link mode")

    # a photo, through the browser's own file chooser
    subject = names[0]
    photo = os.path.join(OUT, "suite_photo.png")
    with open(photo, "wb") as f:
        f.write(png_bytes())
    page.locator(".nav-tab", has_text="Entities").click()
    page.locator(f".tree-row[data-id='entity:{subject}']").click()
    with page.expect_file_chooser() as chooser:
        page.locator(".inspector-body .link-button", has_text="Set photo").click()
    chooser.value.set_files(photo)
    page.wait_for_timeout(1200)
    node = next(n for n in api("/api/nodes") if n["name"] == subject)
    check("Set photo stores the picture", node["has_photo"], subject)
    check("  -> and the inspector shows it",
          page.locator(".inspector-body img.photo-frame").count() == 1)
    page.locator(".nav-tab", has_text="Cases").click()

    # a CSV source: preview first, then add
    sources_before = api("/api/overview")["counts"]["sources"]
    palette_run(page, "Import data source")
    importer = dialog(page, "Import Data Source")
    with page.expect_file_chooser() as chooser:
        importer.locator("button", has_text="Browse").click()
    chooser.value.set_files(os.path.join(DEMO, "information", "cdr_sample.csv"))
    importer.locator("button", has_text="Preview").click()
    page.wait_for_timeout(1500)
    check("Preview reads the file without adding it",
          api("/api/overview")["counts"]["sources"] == sources_before
          and "cdr_sample.csv" in importer.inner_text())
    importer.locator("button", has_text="Add to Network").click()
    page.wait_for_timeout(1500)
    check("Add to Network adds the source",
          api("/api/overview")["counts"]["sources"] == sources_before + 1)


# ---------------------------------------------------------------------------

def main():
    raw = subprocess.run([sys.executable, __file__, "--desktop-commands"],
                         capture_output=True, text=True, encoding="utf-8", cwd=DEMO)
    if raw.returncode != 0:
        print(raw.stderr[-2000:])
        check("the desktop window builds", False)
        return
    desk = json.loads(raw.stdout.strip().splitlines()[-1])

    API["port"] = free_port()
    start([sys.executable, os.path.join(DEMO, "tools", "serve_sandbox.py"),
           "--port", str(API["port"]), "--variants", "--no-env-keys"], cwd=DEMO)
    if not wait_for(f"http://127.0.0.1:{API['port']}/api/overview", 60):
        check("the sandbox API starts", False)
        return
    client_port = free_port()
    env = dict(os.environ, CNA_API=f"http://127.0.0.1:{API['port']}")
    start(["node", VITE, "--port", str(client_port), "--strictPort", "--host", "127.0.0.1"],
          cwd=CLIENT, env=env)
    if not wait_for(f"http://127.0.0.1:{client_port}/", 60):
        check("the Vite dev server starts", False)
        return
    base = f"http://127.0.0.1:{client_port}/"

    with sync_playwright() as pw:
        browser = None
        for channel in ("chrome", "msedge"):
            try:
                browser = pw.chromium.launch(channel=channel, headless=True)
                break
            except Exception:
                continue
        if browser is None:
            skip("no Chrome or Edge to drive")
        page = browser.new_page(viewport={"width": 1440, "height": 860}, device_scale_factor=1.5)
        console = []
        page.on("console", lambda m: console.append(f"{m.type}: {m.text}")
                if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: console.append(f"pageerror: {e}"))
        page.goto(base)
        page.wait_for_function("() => window.__canvas && window.__canvas.probe().nodes.length > 0",
                               timeout=60000)
        settle(page)

        check_command_surface(page, desk)
        check_palette_and_keys(page)
        check_ribbon_fold(page)
        check_panels(page)
        check_routing(page, base)
        check_theme(page)
        check_print(page, base)
        check_mutations(page, base)
        page.screenshot(path=os.path.join(OUT, "web_shell_end.png"))

        print("\n== the page itself ==")
        check("no console errors or warnings", not console, " | ".join(console[:3]))
        browser.close()


try:
    main()
finally:
    stop_all()

print(f"\n{'all clear' if not failures else f'{len(failures)} FAILED'}")
sys.exit(1 if failures else 0)
