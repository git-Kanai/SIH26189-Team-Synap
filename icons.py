"""
Toolbar/menu icons, drawn from inline SVG rather than shipped as image files.

QtSvg already ships with PyQt5, so rendering a handful of path strings at
startup costs nothing and needs no binary asset directory. It also lets one
glyph be recoloured per state (normal/dim/accent) instead of needing a
separate PNG per colour.

Every glyph is authored on the same 20x20 grid with a 1.5 stroke and round
caps, so they sit together at 16px without one looking heavier than the rest.
Pixmaps are rendered at 2x and tagged with a device pixel ratio; without
that they blur on high-DPI displays.

icon() returns an empty QIcon when QtSvg is unavailable, so the toolbar
degrades to its text labels rather than failing to build.
"""

from PyQt5.QtGui import QIcon, QPixmap, QPainter
from PyQt5.QtCore import QByteArray, Qt

try:
    from PyQt5.QtSvg import QSvgRenderer
    HAS_SVG = True
except ImportError:
    HAS_SVG = False

from style import P

_TEMPLATE = (
    # color= is set as well as stroke= so a glyph can use fill="currentColor"
    # for a solid region (the half-filled theme disc, the inverted-selection
    # triangle) and still follow the requested colour.
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" '
    'fill="none" color="{color}" stroke="{color}" stroke-width="1.5" '
    'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
)

# Authored on a 20x20 grid at stroke 1.5. Glyphs carrying more than two
# or three strokes turn to mush at 16px.
_PATHS = {
    "case_open": '<path d="M5 2.5h6.5L15 6v11.5H5z"/><path d="M11.5 2.5V6H15"/>',
    "case_new": ('<path d="M5 2.5h6.5L15 6v11.5H5z"/><path d="M11.5 2.5V6H15"/>'
                 '<path d="M10 9v5M7.5 11.5h5"/>'),
    "extract": ('<path d="M5 2.5h6.5L15 6v11.5H5z"/><path d="M11.5 2.5V6H15"/>'
                '<circle cx="9" cy="10.3" r="2.5"/><path d="M10.9 12.2 12.8 14.1"/>'),
    "import": ('<path d="M10 3v8"/><path d="M6.6 7.6 10 11l3.4-3.4"/>'
               '<path d="M4 13v3.5h12V13"/>'),
    "export": ('<path d="M10 12.5v-9"/><path d="M6.6 6.9 10 3.5l3.4 3.4"/>'
               '<path d="M4 13v3.5h12V13"/>'),
    "refresh": ('<path d="M15.5 6.2A6 6 0 1 0 16 10"/>'
                '<path d="M16.4 3.2 15.5 6.4 12.4 5.4"/>'),
    "person_add": ('<circle cx="8" cy="7" r="3"/>'
                   '<path d="M2.5 17c0-3 2.5-5 5.5-5 1.1 0 2.2.3 3.1.8"/>'
                   '<path d="M14.5 12.5v5M12 15h5"/>'),
    "link": ('<path d="M8.8 11.2a3.2 3.2 0 0 0 4.6.1l2.1-2.1a3.2 3.2 0 0 0-4.5-4.5l-1.2 1.2"/>'
             '<path d="M11.2 8.8a3.2 3.2 0 0 0-4.6-.1l-2.1 2.1a3.2 3.2 0 0 0 4.5 4.5l1.2-1.2"/>'),
    "alert": '<path d="M10 3.2 18 16.8H2z"/><path d="M10 8.2v3.9M10 14.4v.1"/>',
    "grid": ('<rect x="3" y="3" width="6" height="6" rx="1"/>'
             '<rect x="11" y="3" width="6" height="6" rx="1"/>'
             '<rect x="3" y="11" width="6" height="6" rx="1"/>'
             '<rect x="11" y="11" width="6" height="6" rx="1"/>'),
    "merge": '<circle cx="7.6" cy="10" r="4.4"/><circle cx="12.4" cy="10" r="4.4"/>',
    "ledger": ('<rect x="3.5" y="3" width="13" height="14" rx="1.5"/>'
               '<path d="M6.8 3v14"/><path d="M9.3 7h4.5M9.3 10h4.5M9.3 13h3"/>'),
    "target": '<circle cx="10" cy="10" r="6.6"/><circle cx="10" cy="10" r="2.6"/>',
    "leads": ('<circle cx="5" cy="10" r="2.2"/><circle cx="15" cy="5.6" r="2.2"/>'
              '<circle cx="15" cy="14.4" r="2.2" stroke-dasharray="2 2"/>'
              '<path d="M7 9.1 13 6.7"/><path d="M7 10.9 13 13.3" stroke-dasharray="2 2"/>'),
    "timeline": ('<path d="M2.5 10h15"/><circle cx="6" cy="10" r="1.9"/>'
                 '<circle cx="11" cy="10" r="1.9"/><circle cx="16" cy="10" r="1.9"/>'),
    "movement": ('<path d="M10 17.5s5.4-5 5.4-8.9a5.4 5.4 0 1 0-10.8 0c0 3.9 5.4 8.9 5.4 8.9z"/>'
                 '<circle cx="10" cy="8.4" r="2"/>'),
    "ask": ('<path d="M3.5 5.6A1.6 1.6 0 0 1 5.1 4h9.8a1.6 1.6 0 0 1 1.6 1.6v6.8a1.6 1.6 0 0 1-1.6 1.6H8.2'
            'L4.8 17v-3h-.2a1.6 1.6 0 0 1-1.1-1.6z"/>'),
    "close": '<path d="M5.5 5.5l9 9M14.5 5.5l-9 9"/>',
    "graph": ('<circle cx="5" cy="6" r="2"/><circle cx="15" cy="6" r="2"/>'
              '<circle cx="10" cy="15" r="2"/>'
              '<path d="M6.6 7.4 8.8 13M13.4 7.4 11.2 13M7 6h6"/>'),

    # ---- graph layouts (the canvas rail) ----------------------------------
    # Each one is a miniature of the arrangement it produces, so the rail
    # is legible without labels.
    "layout_organic": ('<circle cx="10" cy="10" r="2"/><circle cx="4" cy="5.5" r="1.6"/>'
                       '<circle cx="16" cy="6.5" r="1.6"/><circle cx="5.5" cy="15.5" r="1.6"/>'
                       '<circle cx="15" cy="15" r="1.6"/>'
                       '<path d="M5.3 6.6 8.4 8.9M14.5 7.4 11.7 9M8.6 11.4 6.6 14.1'
                       'M11.6 11.3 13.6 13.6"/>'),
    "layout_hierarchy": ('<rect x="7.5" y="2.5" width="5" height="3.2" rx="0.8"/>'
                         '<rect x="2" y="14.3" width="5" height="3.2" rx="0.8"/>'
                         '<rect x="13" y="14.3" width="5" height="3.2" rx="0.8"/>'
                         '<path d="M10 5.7v4.3M4.5 14.3v-2.1h11v2.1M10 10h0"/>'),
    "layout_circle": ('<circle cx="10" cy="3.6" r="1.7"/><circle cx="16.4" cy="10" r="1.7"/>'
                      '<circle cx="10" cy="16.4" r="1.7"/><circle cx="3.6" cy="10" r="1.7"/>'
                      '<path d="M10 5.3a4.7 4.7 0 0 1 4.7 4.7M14.7 10a4.7 4.7 0 0 1-4.7 4.7'
                      'M10 14.7A4.7 4.7 0 0 1 5.3 10M5.3 10A4.7 4.7 0 0 1 10 5.3"/>'),
    "layout_grid": ('<circle cx="5" cy="5" r="1.5"/><circle cx="10" cy="5" r="1.5"/>'
                    '<circle cx="15" cy="5" r="1.5"/><circle cx="5" cy="10" r="1.5"/>'
                    '<circle cx="10" cy="10" r="1.5"/><circle cx="15" cy="10" r="1.5"/>'
                    '<circle cx="5" cy="15" r="1.5"/><circle cx="10" cy="15" r="1.5"/>'
                    '<circle cx="15" cy="15" r="1.5"/>'),
    "layout_radial": ('<circle cx="10" cy="10" r="2.2"/>'
                      '<circle cx="10" cy="3.2" r="1.4"/><circle cx="16.8" cy="10" r="1.4"/>'
                      '<circle cx="10" cy="16.8" r="1.4"/><circle cx="3.2" cy="10" r="1.4"/>'
                      '<path d="M10 4.6v3.2M15.4 10h-3.2M10 15.4v-3.2M4.6 10h3.2"/>'),

    # ---- view / zoom -------------------------------------------------------
    "zoom_fit": ('<path d="M3 7V3.5h3.5M17 7V3.5h-3.5M3 13v3.5h3.5M17 13v3.5h-3.5"/>'
                 '<rect x="7.2" y="7.2" width="5.6" height="5.6" rx="1"/>'),
    "zoom_in": ('<circle cx="8.8" cy="8.8" r="5.3"/><path d="M12.7 12.7 17 17"/>'
                '<path d="M8.8 6.6v4.4M6.6 8.8h4.4"/>'),
    "zoom_out": ('<circle cx="8.8" cy="8.8" r="5.3"/><path d="M12.7 12.7 17 17"/>'
                 '<path d="M6.6 8.8h4.4"/>'),
    "zoom_actual": ('<rect x="3" y="4.5" width="14" height="11" rx="1.5"/>'
                    '<path d="M7.6 8.2v3.6M12.4 8.2v3.6M9.4 10h1.2"/>'),
    "minimap": ('<rect x="2.5" y="4" width="15" height="12" rx="1.5"/>'
                '<rect x="5" y="6.4" width="6" height="5" rx="0.8"/>'),
    "search": '<circle cx="8.8" cy="8.8" r="5.3"/><path d="M12.7 12.7 17 17"/>',
    "filter": '<path d="M3 4h14l-5.4 6.4v5.3l-3.2 1.8v-7.1z"/>',
    "eye": ('<path d="M1.8 10S5 4.8 10 4.8 18.2 10 18.2 10 15 15.2 10 15.2 1.8 10 1.8 10z"/>'
            '<circle cx="10" cy="10" r="2.3"/>'),

    # ---- selection algebra -------------------------------------------------
    "select_all": ('<rect x="3" y="3" width="14" height="14" rx="1.5" stroke-dasharray="2.6 2"/>'
                   '<circle cx="7" cy="7" r="1.5"/><circle cx="13" cy="7" r="1.5"/>'
                   '<circle cx="7" cy="13" r="1.5"/><circle cx="13" cy="13" r="1.5"/>'),
    "select_none": '<rect x="3" y="3" width="14" height="14" rx="1.5" stroke-dasharray="2.6 2"/>',
    "select_invert": ('<rect x="3" y="3" width="14" height="14" rx="1.5"/>'
                      '<path d="M3 17 17 3v14z" fill="currentColor" stroke="none"/>'
                      '<path d="M3 17 17 3"/>'),
    "select_neighbours": ('<circle cx="10" cy="10" r="2.3" fill="currentColor"/>'
                          '<circle cx="4" cy="6" r="1.6"/><circle cx="16" cy="6" r="1.6"/>'
                          '<circle cx="4" cy="14" r="1.6"/><circle cx="16" cy="14" r="1.6"/>'
                          '<path d="M5.4 6.9 8 9M14.6 6.9 12 9M5.4 13.1 8 11M14.6 13.1 12 11"/>'),
    "expand_node": ('<circle cx="10" cy="10" r="2.6"/>'
                    '<path d="M10 7.4V3.2M12.6 10h4.2M10 12.6v4.2M7.4 10H3.2"/>'
                    '<path d="M8.6 4.6 10 3.2l1.4 1.4M15.4 8.6 16.8 10l-1.4 1.4'
                    'M11.4 15.4 10 16.8l-1.4-1.4M4.6 11.4 3.2 10l1.4-1.4"/>'),
    "path_between": ('<circle cx="3.8" cy="15" r="2"/><circle cx="16.2" cy="5" r="2"/>'
                     '<path d="M5.6 14A6 6 0 0 1 8 7.6a5 5 0 0 1 6.4 3.1" '
                     'stroke-dasharray="2.4 1.8"/><path d="M14.4 6.2 16.2 5"/>'),

    # ---- canvas tools ------------------------------------------------------
    "pin": ('<path d="M12.6 2.8 17.2 7.4l-2.4 1-1 4.2-5-5-4.2 1z"/>'
            '<path d="M8.8 11.2 3.4 16.6"/>'),
    "freeze": ('<path d="M10 2.6v14.8M3.6 6.3l12.8 7.4M16.4 6.3 3.6 13.7"/>'
               '<path d="M8.2 4.4 10 2.6l1.8 1.8M11.8 15.6 10 17.4l-1.8-1.8"/>'),
    "pan_hand": ('<path d="M7 9.4V4.8a1.3 1.3 0 0 1 2.6 0v4M9.6 8.8V3.9a1.3 1.3 0 0 1 2.6 0v4.9'
                 'M12.2 9.2V5.6a1.3 1.3 0 0 1 2.6 0v6.2a5 5 0 0 1-5 5H9a4 4 0 0 1-3-1.4'
                 'l-2.2-2.6a1.3 1.3 0 0 1 2-1.7L7 12.4V9.4a1.3 1.3 0 0 0-2.6 0"/>'),
    "pointer": '<path d="M5 2.6 15.4 10 10.6 11.2 8.4 16.6z"/>',
    "bookmark": '<path d="M5 3h10v14.2l-5-3.6-5 3.6z"/>',

    # ---- forensics / evidence ---------------------------------------------
    "fingerprint": ('<path d="M10 4.4a5.6 5.6 0 0 0-5.6 5.6v2.4"/>'
                    '<path d="M10 7.4A2.6 2.6 0 0 0 7.4 10v4.4"/>'
                    '<path d="M10 10v5.6"/><path d="M12.6 10a2.6 2.6 0 0 0-1.3-2.3"/>'
                    '<path d="M15.6 12.4V10A5.6 5.6 0 0 0 13 5.2"/>'),
    "hash": '<path d="M7 3 5.6 17M14.4 3 13 17M3.4 7.2h13.2M2.8 12.8H16"/>',
    # Two strokes and a ring: a bow, a shaft and one ward. More teeth than
    # that smudge into each other at 16px.
    "key": ('<circle cx="6.6" cy="13.4" r="3.2"/>'
            '<path d="M8.9 11.1 16.6 3.4M13.4 6.6l2.2 2.2M11.4 8.6l2 2"/>'),
    "shield": ('<path d="M10 2.8 16.4 5v5c0 4-2.7 6.2-6.4 7.2C6.3 16.2 3.6 14 3.6 10V5z"/>'
               '<path d="M7.6 10.2 9.4 12l3.2-3.4"/>'),
    "sim_burst": ('<circle cx="10" cy="10" r="3"/>'
                  '<path d="M10 2.6v2.8M17.4 10h-2.8M10 17.4v-2.8M2.6 10h2.8'
                  'M15.2 4.8 13.3 6.7M15.2 15.2l-1.9-1.9M4.8 15.2l1.9-1.9M4.8 4.8 6.7 6.7"/>'),
    "tower": ('<path d="M10 8.4v9M6.6 17.4h6.8"/>'
              '<path d="M6.2 9.4a5 5 0 0 1 0-7.1M13.8 2.3a5 5 0 0 1 0 7.1"/>'
              '<path d="M8 7.8a2.4 2.4 0 0 1 0-3.5M12 4.3a2.4 2.4 0 0 1 0 3.5"/>'),
    "bank": ('<path d="M3 8 10 3.4 17 8"/><path d="M4.6 8v7M8.2 8v7M11.8 8v7M15.4 8v7"/>'
             '<path d="M3 17h14"/>'),

    # ---- chrome ------------------------------------------------------------
    "command": ('<path d="M7.6 4.4a1.8 1.8 0 1 0-1.8 1.8h8.4a1.8 1.8 0 1 0-1.8-1.8v11.2'
                'a1.8 1.8 0 1 0 1.8-1.8H5.8a1.8 1.8 0 1 0 1.8 1.8z"/>'),
    "undo": '<path d="M3.4 8.6h8.2a4.6 4.6 0 0 1 0 9.2H7"/><path d="M6.6 4.8 3 8.6l3.6 3.8"/>',
    "redo": '<path d="M16.6 8.6H8.4a4.6 4.6 0 0 0 0 9.2H13"/><path d="M13.4 4.8 17 8.6l-3.6 3.8"/>',
    "theme": ('<circle cx="10" cy="10" r="6.4"/>'
              '<path d="M10 3.6a6.4 6.4 0 0 1 0 12.8z" fill="currentColor" stroke="none"/>'),
    "print": ('<path d="M6 7.4V3h8v4.4"/><rect x="3" y="7.4" width="14" height="6.2" rx="1.2"/>'
              '<path d="M6 11.6h8V17H6z"/>'),
    "chevron_down": '<path d="M5.4 7.8 10 12.4l4.6-4.6"/>',
    "chevron_right": '<path d="M7.8 5.4 12.4 10l-4.6 4.6"/>',
    # Caption buttons, drawn to the Windows convention: a bare rule, a
    # square, two offset squares, a cross. Caption glyphs of any other
    # shape mark the shell as a custom one at a glance.
    "win_min": '<path d="M4 10h12"/>',
    "win_max": '<rect x="4.4" y="4.4" width="11.2" height="11.2" rx="0.8"/>',
    "win_restore": ('<rect x="3.4" y="6.6" width="9" height="9" rx="0.8"/>'
                    '<path d="M6.6 6.6V4.4a1 1 0 0 1 1-1h8a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1h-2.2"/>'),
    "win_close": '<path d="M4.8 4.8 15.2 15.2M15.2 4.8 4.8 15.2"/>',

    # ---- entity types and case-file rows ----------------------------------
    # Content panels are icon-dense too, not just the toolbar: every row in
    # a palette, a tree or a result list carries the glyph for what it is.
    "type_person": ('<circle cx="10" cy="6.6" r="3.4"/>'
                    '<path d="M3.6 17c0-3.5 2.9-6 6.4-6s6.4 2.5 6.4 6"/>'),
    "type_phone": ('<rect x="6" y="2.5" width="8" height="15" rx="1.6"/>'
                   '<path d="M9 5.2h2M8.6 14.8h2.8"/>'),
    "type_organization": ('<path d="M3 8 10 3.4 17 8"/>'
                          '<path d="M4.6 8v7M8.2 8v7M11.8 8v7M15.4 8v7"/>'
                          '<path d="M3 17h14"/>'),
    "type_vehicle": ('<path d="M3.2 13.4V10l1.9-3.8h9.8L16.8 10v3.4"/>'
                     '<path d="M3.2 13.4h13.6"/><circle cx="6.4" cy="14.6" r="1.6"/>'
                     '<circle cx="13.6" cy="14.6" r="1.6"/>'),
    "type_location": ('<path d="M10 17.5s5.4-5 5.4-8.9a5.4 5.4 0 1 0-10.8 0c0 3.9 5.4 8.9 5.4 8.9z"/>'
                      '<circle cx="10" cy="8.4" r="2"/>'),
    "people": ('<circle cx="7.4" cy="7" r="2.8"/>'
               '<path d="M2.4 16.4c0-2.9 2.2-5 5-5s5 2.1 5 5"/>'
               '<path d="M13.4 4.8a2.8 2.8 0 0 1 0 5.4M14.6 11.9c1.8.7 3 2.4 3 4.5"/>'),
    "tag": ('<path d="M3.2 9.4V3.6h5.8l8 8-5.8 5.8z"/><circle cx="6.2" cy="6.6" r="1.1"/>'),
    "station": ('<path d="M10 2.8 16.4 5v5c0 4-2.7 6.2-6.4 7.2C6.3 16.2 3.6 14 3.6 10V5z"/>'
                '<path d="M10 7.2v5.2M7.4 9.8h5.2"/>'),

    "panel_left": ('<rect x="2.5" y="4" width="15" height="12" rx="1.5"/><path d="M8 4v12"/>'),
    "panel_right": ('<rect x="2.5" y="4" width="15" height="12" rx="1.5"/><path d="M12 4v12"/>'),
    "panel_bottom": ('<rect x="2.5" y="4" width="15" height="12" rx="1.5"/><path d="M2.5 12h15"/>'),
}

_APP_MARK = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="13" fill="#5b8dee"/>'
    '<g stroke="#0f1319" stroke-width="3.4" stroke-linecap="round" fill="#0f1319">'
    '<path d="M20 20 L44 27 M20 20 L27 44 M44 27 L37 44 M27 44 L37 44" fill="none"/>'
    '<circle cx="20" cy="20" r="5.6"/><circle cx="44" cy="27" r="4.4"/>'
    '<circle cx="27" cy="44" r="4.4"/><circle cx="37" cy="44" r="4.4"/>'
    '</g></svg>'
)

_cache = {}
_app_icon = None


def app_icon():
    """The window/taskbar mark: a small node-and-link glyph.

    The title bar and the taskbar are the only surfaces that carry a mark,
    so the default Qt icon is replaced rather than left in place.
    """
    global _app_icon
    if _app_icon is None:
        if not HAS_SVG:
            return QIcon()
        renderer = QSvgRenderer(QByteArray(_APP_MARK.encode("utf-8")))
        combined = QIcon()
        for size in (16, 24, 32, 48, 64, 128):
            pixmap = QPixmap(size, size)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()
            combined.addPixmap(pixmap)
        _app_icon = combined
    return _app_icon


def entity_icon(node_type, size=14):
    """The glyph for an entity type, in that type's own colour.

    One place decides what a type looks like, so the case tree, the entity
    table, the ontology panel and the node card stay consistent about it.
    """
    kind = (node_type or "person").lower()
    name = f"type_{kind}"
    if name not in _PATHS:
        name = "type_person"
    return icon(name, P.type_color(kind), size)


def clear_cache():
    """Drop every rasterised glyph.

    Colours are baked into the pixmap at render time, so after a theme switch
    the cache is holding the previous theme's ink for every icon in the app.
    `MainWindow._apply_theme` calls this before rebuilding the stylesheet.
    """
    _cache.clear()


def icon(name, color=None, size=16):
    """QIcon for one glyph. Cached per (name, colour, size)."""
    color = color or P.SUBTEXT
    key = (name, color, size)
    if key in _cache:
        return _cache[key]

    if not HAS_SVG or name not in _PATHS:
        result = QIcon()
    else:
        svg = _TEMPLATE.format(color=color, body=_PATHS[name])
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        pixmap = QPixmap(size * 2, size * 2)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(2.0)
        result = QIcon(pixmap)

    _cache[key] = result
    return result
