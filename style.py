"""
Theme system + shared visual constants.

The app ships dark by default. Analyst tooling (Palantir, Splunk, IDA,
Ghidra, Grafana, modern Maltego) is dark because the operator stares at it
for a shift at a time, and because dark chrome leaves the bright pixels on
screen to the data.

Colours live in a palette object rather than module constants so the theme
can be switched at runtime:

    from style import P
    widget.setStyleSheet(f"color: {P.TEXT}")

`P` is mutated in place by `set_theme()`, so anything reading `P.X` at call
time (a `paint()`, a widget built after the switch, the global stylesheet)
follows the theme. Anything that bakes a colour into a string at
construction time does not, so chrome is styled through an object name in
`build_stylesheet()` rather than with a per-widget `setStyleSheet`.

Five rules hold the look together:

1. Chrome and content are different surfaces. Toolbars, headers, docks, tab
   bars and the status bar sit on CHROME. Content sits on PANEL_BG. The
   graph canvas sits on CANVAS_BG, the darkest surface in the app, so the
   cards on it appear lit.
2. Colour is a legend, not decoration. The app is near-monochrome. ACCENT is
   spent in three places only: what is selected, the active ribbon tab, and
   the minimap's viewport. Everything else that was once blue for being
   interactive is neutral and relies on contrast, position and hover.
   Saturated hue otherwise belongs to the evidence tiers and entity-type
   spines, where it carries information. A fourth blue element costs one of
   the three its meaning.
3. Density comes from tight padding and many panels on screen rather than
   from small type: ROW_HEIGHT is 26px and the body face 10pt. An analyst
   scanning two hundred call records needs rows per screen.
4. Everything sits on a 4px grid. Every padding and margin in the sheet is a
   multiple of 4 (2 only where a control is genuinely half-unit).
   Inconsistent gaps are invisible one at a time and unmistakable across a
   window.
5. Hierarchy is built from surface brightness: CANVAS_BG 0x0d, PANEL_BG
   0x19, CHROME 0x1f, ELEVATED 0x28. The node card is the brightest object
   in the window; chrome recedes.
"""

DARK = dict(
    NAME="dark",
    # surfaces, darkest to lightest. Near-neutral with a very slight cool
    # cast, enough that the greys do not look dead without becoming a
    # colour. See the "colour is a legend" note in the module docstring.
    CANVAS_BG="#0d0f12",     # the graph canvas: deepest, so cards appear lit
    BG="#131519",            # window ground behind panels
    PANEL_BG="#191c20",      # content: tables, panel interiors
    ALT_ROW="#1d2025",       # alternating table rows
    CHROME="#1f2227",        # toolbars, docks, headers, status bar
    CHROME_HI="#24272d",
    CHROME_LO="#1a1d21",
    ELEVATED="#282c33",      # node cards and popovers, above the canvas
    ELEVATED_HI="#31363e",   # the lit top edge of a card
    # lines
    BORDER="#2f343b",
    BORDER_SOFT="#24282d",
    # text
    TEXT="#e6e8ea",
    SUBTEXT="#8b929b",
    TEXT_FAINT="#5c626a",
    # interaction. ONE accent, spent in three places: what is selected, the
    # active ribbon tab, and the minimap's viewport. Everything that used to
    # be blue because it was interactive is now neutral and relies on
    # position and hover instead.
    ACCENT="#5d8ac4",
    ACCENT_HOVER="#76a2da",
    ACCENT_MUTED="#2a3844",
    SELECT_BG="#232e3a",
    SELECT_BORDER="#3a5064",
    HOVER_BG="#23272c",
    # evidence tiers: the only place in the app where saturated hue is
    # allowed, since here it carries information rather than decorating.
    # Calmed down from the previous set, which competed with the data.
    TIER_CORROBORATED="#4f9d79",
    TIER_SINGLE="#b18b40",
    TIER_HYPOTHESIS="#8a7cbb",
    CRITICAL="#c25f56",
    # Entity types. These are a 3px spine on the edge of a card, not a fill,
    # and PERSON is neutral: almost every entity is a person, so a hue there
    # turned the whole canvas into a field of one colour and left no
    # contrast for the less common types.
    TYPE_PERSON="#6d7580",
    TYPE_PHONE="#4f9d79",
    TYPE_ORGANIZATION="#b18b40",
    TYPE_VEHICLE="#c25f56",
    TYPE_LOCATION="#5d8ac4",
    # graph edges
    EDGE_CORROBORATED="#767d87",
    EDGE_SINGLE="#4b515a",
    EDGE_HYPOTHESIS="#6a5f8c",
    EDGE_VERIFIED="#4f9d79",
    ON_ACCENT="#0d0f12",
)

LIGHT = dict(
    NAME="light",
    CANVAS_BG="#fcfcfd",
    BG="#eeeff1",
    PANEL_BG="#ffffff",
    ALT_ROW="#f7f8f9",
    CHROME="#e8e9ec",
    CHROME_HI="#f3f4f6",
    CHROME_LO="#e4e5e9",
    ELEVATED="#ffffff",
    ELEVATED_HI="#ffffff",
    BORDER="#cdcfd4",
    BORDER_SOFT="#e7e8ec",
    TEXT="#16181c",
    SUBTEXT="#5e636c",
    TEXT_FAINT="#8c9099",
    ACCENT="#3a6296",
    ACCENT_HOVER="#2c4f7d",
    ACCENT_MUTED="#ccd7e4",
    SELECT_BG="#dde5ef",
    SELECT_BORDER="#a9bcd2",
    HOVER_BG="#eef0f3",
    TIER_CORROBORATED="#2b7355",
    TIER_SINGLE="#8d6a22",
    TIER_HYPOTHESIS="#5f4f96",
    CRITICAL="#a63c34",
    TYPE_PERSON="#6d7580",
    TYPE_PHONE="#2b7355",
    TYPE_ORGANIZATION="#8d6a22",
    TYPE_VEHICLE="#a63c34",
    TYPE_LOCATION="#3a6296",
    EDGE_CORROBORATED="#4a4f57",
    EDGE_SINGLE="#a9adb4",
    EDGE_HYPOTHESIS="#7a6ca8",
    EDGE_VERIFIED="#2b7355",
    ON_ACCENT="#ffffff",
)

PALETTES = {"dark": DARK, "light": LIGHT}


class Palette:
    """Attribute access over the active palette, mutated in place by
    set_theme() so live readers follow the theme."""

    def __init__(self, values):
        self.__dict__.update(values)

    def type_color(self, entity_type):
        return getattr(self, f"TYPE_{(entity_type or 'person').upper()}", self.TYPE_PERSON)

    def tier_color(self, tier):
        return {
            "corroborated": self.TIER_CORROBORATED,
            "single_source": self.TIER_SINGLE,
            "hypothesis": self.TIER_HYPOTHESIS,
        }.get(tier, self.SUBTEXT)


P = Palette(DARK)


def set_theme(name):
    P.__dict__.clear()
    P.__dict__.update(PALETTES.get(name, DARK))
    return P


# -- type ----------------------------------------------------------------
FONT_UI = '"Segoe UI", "Inter", sans-serif'
# Identifiers, numbers, timestamps and confidences are data, not prose.
# Consolas ships on every Windows install; Cascadia Mono ships with Win11.
MONO = '"Consolas", "Cascadia Mono", "DejaVu Sans Mono", monospace'
# 10pt body face, 26px rows. This display reports 144 logical DPI, so a
# "9pt" face rasterises at 18px, which once put every row in the app a size
# above the reference tools'. An earlier pass at 8.5pt/20px went too far the
# other way and was raised one step: density comes from tight padding and
# many panels on screen, not from type the operator has to lean in for.
FONT_PT = 10
FONT_PT_SMALL = 9
ROW_HEIGHT = 26

# Standard Indian passport photo is 3.5cm x 4.5cm. Photo frames in the
# profile dock and profile page are sized to this ratio so a passport photo
# drops in with no cropping.
PASSPORT_ASPECT = 3.5 / 4.5
# Inspector thumbnail: recognisable, but small enough that an empty
# one costs nothing. It used to be 132x170 and was almost always blank.
PROFILE_PHOTO_W, PROFILE_PHOTO_H = 56, round(56 / PASSPORT_ASPECT)
TAB_PHOTO_W, TAB_PHOTO_H = 150, round(150 / PASSPORT_ASPECT)

_mono_font = None


def mono_font():
    """QFont for identifier and numeric cells.

    Phone numbers, account IDs, tower IDs, timestamps and confidence values
    are data, not prose. A monospace face lines up the decimals and makes a
    column scannable instead of ragged. Qt is imported inside the function so
    this module stays usable from non-Qt code.
    """
    global _mono_font
    if _mono_font is None:
        from PyQt5.QtGui import QFont
        _mono_font = QFont("Consolas")
        # setPointSizeF, not the int constructor argument: FONT_PT is
        # fractional and QFont("Consolas", 8.5) silently truncates to 8.
        _mono_font.setPointSizeF(FONT_PT)
        _mono_font.setStyleHint(QFont.Monospace)
    return _mono_font


def apply_table_density(table, row_numbers=False):
    """The workbench treatment every table in the app should get.

    Alternating row fills and a fixed 22px row height are the difference
    between a table you can scan and a list you have to read; Qt gives both
    away free. Row numbers are off because these are result lists, not
    spreadsheets. The left gutter is better spent on the first real column.
    """
    from PyQt5.QtWidgets import QHeaderView
    table.setAlternatingRowColors(True)
    header = table.verticalHeader()
    header.setVisible(row_numbers)
    # minimumSectionSize FIRST. Qt clamps defaultSectionSize up to the
    # minimum, and the default minimum is derived from the style and the
    # font: 31px at this display's 144 DPI. Setting the default first
    # silently produced 31px rows no matter what ROW_HEIGHT said, which is
    # why the density pass appeared to do nothing to the tables.
    header.setMinimumSectionSize(ROW_HEIGHT)
    header.setDefaultSectionSize(ROW_HEIGHT)
    # Fixed, not ResizeToContents: otherwise a cell's own size hint wins and
    # every row grows back, undoing the same thing a second way.
    header.setSectionResizeMode(QHeaderView.Fixed)
    table.horizontalHeader().setHighlightSections(False)
    table.setShowGrid(False)
    return table


def apply_single_line_cells(table):
    """For dense list tables: one line per row, elided rather than clipped.

    `apply_table_density()` fixes the row height, and Qt's default word wrap
    then *clips* anything that does not fit. A cell needing 181px in a 26px
    row draws its first line cut through the middle, with no indication that
    more text exists. Eliding puts the ellipsis where the reader can see it.
    Pair with `add_cell_tooltips()` so the full text is still reachable.
    """
    from PyQt5.QtCore import Qt
    table.setWordWrap(False)
    table.setTextElideMode(Qt.ElideRight)
    return table


def add_cell_tooltips(table):
    """Every cell carries its own full text, so an elided one can be read."""
    for row in range(table.rowCount()):
        for col in range(table.columnCount()):
            item = table.item(row, col)
            if item is not None and not item.toolTip() and item.text():
                item.setToolTip(item.text())
    return table


def apply_column_weights(table, weights):
    """Split the table's width between columns in proportion to `weights`.

    Qt's `Stretch` resize mode divides the width *equally*, which is only
    right when every column carries the same kind of value. In the
    recommendations table it gave the word "High" the same 230px as a
    twelve-word sentence, so the sentence wrapped to ten lines and the row
    grew to 282px to hold 124px of text, with three quarters of the priority
    column empty. Weights let a column's share match what it actually holds.

    The weights are re-applied on every resize through an event filter on the
    viewport, which is what keeps them proportional instead of being a
    one-time pixel guess that breaks the moment a dock takes width.

    A column never goes below the width of its own header text. A weight of 10
    gave "Priority" 79px and Qt drew the header as "RIORIT". A column too
    narrow to name itself is worse than an unbalanced one.
    """
    from PyQt5.QtCore import QObject, QEvent
    from PyQt5.QtGui import QFontMetrics
    from PyQt5.QtWidgets import QHeaderView

    class _Weighter(QObject):
        def __init__(self):
            super().__init__(table)
            self._busy = False
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
            table.viewport().installEventFilter(self)
            self.apply()

        def eventFilter(self, obj, event):
            if event.type() == QEvent.Resize:
                self.apply()
            return False

        def apply(self):
            # resizeRowsToContents() below resizes the viewport, which comes
            # back through eventFilter; without this the two bounce until the
            # stack gives out, the same shape as the three re-entrancy
            # segfaults elsewhere in this project, and just as quiet.
            if self._busy:
                return
            available = table.viewport().width()
            if available <= 0 or table.columnCount() != len(weights):
                return
            self._busy = True
            try:
                header = table.horizontalHeader()
                metrics = QFontMetrics(header.font())
                floors = []
                for index in range(table.columnCount()):
                    item = table.horizontalHeaderItem(index)
                    text = item.text() if item is not None else ""
                    # The stylesheet renders headers in caps, so the string Qt
                    # draws is wider than the one stored on the item.
                    # Measuring "Confidence" reserved too little for the
                    # "CONFIDENCE" that actually appears.
                    floors.append(max(44, metrics.horizontalAdvance(text.upper()) + 26))

                total = float(sum(weights)) or 1.0
                widths = [max(floor, int(available * weight / total))
                          for floor, weight in zip(floors, weights)]

                # Honouring the floors can overshoot the viewport; take the
                # excess back only from columns that are above their own floor,
                # in proportion to how much room they have to give.
                overflow = sum(widths) - available
                slack = [width - floor for width, floor in zip(widths, floors)]
                if overflow > 0 and sum(slack) > 0:
                    give = float(sum(slack))
                    widths = [width - int(overflow * part / give)
                              for width, part in zip(widths, slack)]
                widths[-1] = max(floors[-1], available - sum(widths[:-1]))

                for index, width in enumerate(widths):
                    table.setColumnWidth(index, width)
                fit_rows_to_content(table)
            finally:
                self._busy = False

    table._column_weighter = _Weighter()
    return table


# How much of a column's width is *not* available to its text: the 8px each
# side that `QTableWidget::item` sets in the stylesheet, plus the delegate's
# own margin. Measuring against the raw column width makes every wrapped cell
# come out one line short, which Qt then hides by eliding.
CELL_TEXT_INSET = 22


def fit_rows_to_content(table, padding=12):
    """Set each row's height from its own wrapped text.

    `QTableView.resizeRowsToContents()` cannot be trusted for wrapped cells:
    the default delegate hints the text's *unwrapped* size, so a cell needing
    five lines was given four and Qt elided the last one, so the row looked
    deliberately truncated ("...undisclosed ...") when there was nothing
    stopping it from growing. Measuring the wrap directly is both correct and
    checkable.
    """
    from PyQt5.QtCore import Qt, QRect
    from PyQt5.QtGui import QFontMetrics
    if not table.wordWrap():
        return table
    floor = table.verticalHeader().minimumSectionSize()
    for row in range(table.rowCount()):
        needed = floor
        for column in range(table.columnCount()):
            item = table.item(row, column)
            if item is None or not item.text():
                continue
            width = max(table.columnWidth(column) - CELL_TEXT_INSET, 24)
            # item.font() returns a default-constructed QFont unless a font
            # was explicitly set on that item, not the table's font. Measuring
            # with it wrapped the text at the wrong width, so every row came
            # out short and Qt elided the overflow.
            role = item.data(Qt.FontRole)
            metrics = QFontMetrics(role if role is not None else table.font())
            rect = metrics.boundingRect(
                QRect(0, 0, width, 10000), Qt.TextWordWrap | Qt.AlignLeft, item.text())
            needed = max(needed, rect.height() + padding)
        table.setRowHeight(row, needed)
    return table


def autofit_rows(table):
    """Re-measure row heights whenever the table's width changes.

    Fitting once at populate time is not enough: a tab is built before it is
    shown, so its columns are laid out again when it first appears, and any
    row height measured against the old widths is then wrong. The Leads table
    kept 40px rows holding 68px of text for exactly this reason.
    `apply_column_weights()` already does its own refit, so a weighted table
    does not need this as well.
    """
    from PyQt5.QtCore import QObject, QEvent

    class _Refitter(QObject):
        def __init__(self):
            super().__init__(table)
            self._busy = False
            self._pending = False
            table.viewport().installEventFilter(self)
            # A ResizeToContents column re-measures itself when items are set,
            # which changes the column width without resizing the viewport,
            # so watching the viewport alone missed it and the rows kept
            # heights measured against the widths from before the populate.
            table.horizontalHeader().sectionResized.connect(self.refit)

        def refit(self, *_args):
            # Setting row heights relayouts the table, which makes a
            # ResizeToContents column re-measure and emit sectionResized
            # *during* this call. A plain re-entrancy guard drops that signal
            # and it never comes back, leaving whichever rows were measured
            # against the older widths short. Remember the request instead and
            # settle in a bounded loop.
            if self._busy:
                self._pending = True
                return
            self._busy = True
            try:
                for _ in range(3):
                    self._pending = False
                    fit_rows_to_content(table)
                    if not self._pending:
                        break
            finally:
                self._busy = False

        def eventFilter(self, obj, event):
            if event.type() == QEvent.Resize:
                self.refit()
            return False

    table._row_refitter = _Refitter()
    return table


def relayout_columns(table):
    """Re-run a weighted table's layout after its rows have changed.

    Widths are applied when the table is built and on every resize, but row
    heights are measured against the widths *in force at the time*. A table
    populated afterwards had its rows sized against the old geometry, so the
    last line of a long cell was elided even though the row could have grown.
    Call this after a populate pass, before measuring the table's height.
    """
    weighter = getattr(table, "_column_weighter", None)
    if weighter is not None:
        weighter.apply()
    return table


PAPER_BG = "#ffffff"
PAPER_INK = "#14171f"
PAPER_MUTED = "#4a5163"


def apply_paper_palette(widget):
    """Force a printable paper look on a widget and its children.

    The printable pages are document previews and must stay white with dark
    text in BOTH themes, because they get sent to a printer. Doing that via the
    stylesheet alone does not work: a plain QWidget paints its background from
    the palette, not from CSS, so the #ProfilePage background rule was ignored
    while its dark-on-paper text colour still applied, and the whole profile
    rendered as near-black text on the near-black app background. Setting the
    palette is the part that actually takes, and it propagates to children.
    """
    from PyQt5.QtGui import QPalette, QColor
    palette = widget.palette()
    for role in (QPalette.Window, QPalette.Base, QPalette.Button):
        palette.setColor(role, QColor(PAPER_BG))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(role, QColor(PAPER_INK))
    widget.setPalette(palette)
    widget.setAutoFillBackground(True)
    return widget


def qt_palette():
    """A real QPalette for the active theme.

    The stylesheet alone is not enough. Plain containers (a bare QWidget, a
    QScrollArea viewport, a dock's inner panel) paint their background from
    the application *palette*, not from CSS, so with only a stylesheet they
    keep Qt's default light background. Under the old light theme that was
    invisible; under a dark one every such container glares white.
    """
    from PyQt5.QtGui import QPalette, QColor

    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(P.BG))
    pal.setColor(QPalette.WindowText, QColor(P.TEXT))
    pal.setColor(QPalette.Base, QColor(P.PANEL_BG))
    pal.setColor(QPalette.AlternateBase, QColor(P.ALT_ROW))
    pal.setColor(QPalette.Text, QColor(P.TEXT))
    pal.setColor(QPalette.Button, QColor(P.CHROME))
    pal.setColor(QPalette.ButtonText, QColor(P.TEXT))
    pal.setColor(QPalette.BrightText, QColor(P.CRITICAL))
    pal.setColor(QPalette.Link, QColor(P.ACCENT))
    pal.setColor(QPalette.Highlight, QColor(P.SELECT_BG))
    pal.setColor(QPalette.HighlightedText, QColor(P.TEXT))
    pal.setColor(QPalette.ToolTipBase, QColor(P.ELEVATED))
    pal.setColor(QPalette.ToolTipText, QColor(P.TEXT))
    pal.setColor(QPalette.PlaceholderText, QColor(P.TEXT_FAINT))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(P.TEXT_FAINT))
    return pal


def build_stylesheet():
    """The global sheet, rebuilt against the active palette.

    Chrome belongs here under an object name rather than in a per-widget
    setStyleSheet. A colour baked into a widget at construction time does not
    follow a theme switch, and per-widget styles are why buttons used to drift
    between modules.
    """
    grad = (f"qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            f"stop:0 {P.CHROME_HI}, stop:1 {P.CHROME_LO})")

    return f"""
QMainWindow, QDialog {{ background-color: {P.BG}; }}
QWidget {{
    font-family: {FONT_UI};
    font-size: {FONT_PT}pt;
    color: {P.TEXT};
}}
QToolTip {{
    background-color: {P.ELEVATED};
    color: {P.TEXT};
    border: 1px solid {P.BORDER};
    padding: 4px 8px;
}}

/* ---- menu bar ---- */
QMenuBar {{
    background: {grad};
    color: {P.TEXT};
    border-bottom: 1px solid {P.BORDER};
    padding: 2px 4px;
}}
QMenuBar::item {{ padding: 4px 8px; border-radius: 3px; }}
QMenuBar::item:selected {{ background-color: {P.SELECT_BG}; color: {P.TEXT}; }}
QMenu {{
    background-color: {P.PANEL_BG};
    color: {P.TEXT};
    border: 1px solid {P.BORDER};
    padding: 3px;
}}
QMenu::item {{ padding: 4px 24px 4px 20px; border-radius: 3px; }}
QMenu::item:selected {{ background-color: {P.SELECT_BG}; color: {P.TEXT}; }}
QMenu::separator {{ height: 1px; background: {P.BORDER_SOFT}; margin: 4px 8px; }}
QMenu::indicator:checked {{ background-color: {P.ACCENT}; border-radius: 2px; }}

/* ---- toolbar / ribbon ---- */
QToolBar {{
    background: {grad};
    border: none;
    border-bottom: 1px solid {P.BORDER};
    padding: 0px;
    spacing: 0px;
}}
QToolBar::separator {{ width: 1px; background: {P.BORDER}; margin: 2px 3px; }}
QToolButton {{
    background-color: transparent;
    color: {P.TEXT};
    padding: 2px 5px;
    border-radius: 3px;
    border: 1px solid transparent;
}}
QToolButton:hover {{ background-color: {P.HOVER_BG}; border: 1px solid {P.BORDER}; }}
QToolButton:checked, QToolButton:pressed {{
    background-color: {P.SELECT_BG};
    color: {P.TEXT};
    border: 1px solid {P.SELECT_BORDER};
}}
/* ---- branded shell: our own caption bar ----
   The window has no system frame, so this row IS the top of the application.
   It carries the mark, the menu bar and the title, and the three caption
   buttons follow the Windows convention: flat until hover, close turning
   red, because that is the part users notice when it is wrong. */
QFrame#TitleBar {{
    background: {P.CHROME_LO};
    border-bottom: 1px solid {P.BORDER};
}}
QLabel#TitleBarText {{
    color: {P.SUBTEXT};
    font-size: {FONT_PT_SMALL}pt;
    font-weight: 600;
    letter-spacing: 0.3px;
}}
QToolButton#WindowButton, QToolButton#WindowButtonDanger {{
    background: transparent;
    border: none;
    border-radius: 0px;
    padding: 0px;
}}
QToolButton#WindowButton:hover {{ background: {P.HOVER_BG}; }}
QToolButton#WindowButton:pressed {{ background: {P.SELECT_BG}; }}
QToolButton#WindowButtonDanger:hover {{ background: #c42b1c; }}
QToolButton#WindowButtonDanger:pressed {{ background: #a02216; }}
QMenuBar#ShellMenuBar {{
    background: transparent;
    border: none;
    padding: 0px;
    color: {P.SUBTEXT};
}}
QMenuBar#ShellMenuBar::item {{
    padding: 4px 8px;
    border-radius: 3px;
    font-size: {FONT_PT_SMALL}pt;
}}
QMenuBar#ShellMenuBar::item:selected {{ background: {P.HOVER_BG}; color: {P.TEXT}; }}
QWidget#ShellBody {{ background: {P.BG}; border: 1px solid {P.BORDER}; }}

/* ---- tabbed ribbon ----
   The tab strip and the ribbon body are the same surface, joined by the
   selected tab: its background matches the body and only an accent rule on
   top marks it, so the two read as one panel rather than as a tab control
   sitting on a toolbar. */
QWidget#Ribbon {{ background: {P.CHROME}; }}
QWidget#RibbonHeader {{
    background: {P.CHROME_LO};
    border-bottom: 1px solid {P.BORDER};
}}
QTabBar#RibbonTabs {{ background: transparent; }}
QTabBar#RibbonTabs::tab {{
    background: transparent;
    color: {P.SUBTEXT};
    border: none;
    border-top: 2px solid transparent;
    padding: 4px 12px 4px 12px;
    margin: 0px;
    font-size: {FONT_PT_SMALL}pt;
    font-weight: 600;
}}
QTabBar#RibbonTabs::tab:selected {{
    background: {P.CHROME};
    color: {P.TEXT};
    border-top: 2px solid {P.ACCENT};
}}
QTabBar#RibbonTabs::tab:hover:!selected {{ color: {P.TEXT}; background: {P.HOVER_BG}; }}
QStackedWidget#RibbonBody {{
    background: {P.CHROME};
    border-bottom: 1px solid {P.BORDER};
}}
QWidget#RibbonPage {{ background: transparent; }}
QFrame#RibbonGroup {{
    background: transparent;
    border: none;
    border-right: 1px solid {P.BORDER_SOFT};
}}
QLabel#RibbonCaption {{
    color: {P.TEXT_FAINT};
    font-size: 8.5pt;
    padding: 0px;
}}
QToolButton#RibbonLarge {{
    padding: 2px 8px 0px 8px;
    border-radius: 3px;
    font-size: {FONT_PT_SMALL}pt;
}}
QToolButton#RibbonSmall {{
    padding: 0px 8px 0px 4px;
    border-radius: 3px;
    text-align: left;
    font-size: {FONT_PT_SMALL}pt;
}}
QToolButton#RibbonSmall:hover, QToolButton#RibbonLarge:hover {{
    background-color: {P.HOVER_BG};
    border: 1px solid {P.BORDER};
}}
QToolButton#RibbonSmall:checked, QToolButton#RibbonLarge:checked {{
    background-color: {P.SELECT_BG};
    border: 1px solid {P.SELECT_BORDER};
}}
QLineEdit#RibbonSearch {{
    background: {P.PANEL_BG};
    border: 1px solid {P.BORDER};
    border-radius: 9px;
    padding: 1px 9px;
    max-height: 17px;
    color: {P.SUBTEXT};
}}
QLineEdit#RibbonSearch:focus {{ border: 1px solid {P.SUBTEXT}; color: {P.TEXT}; }}

/* ---- canvas tool rail ---- */
QFrame#ToolRail {{
    background: {P.CHROME_LO};
    border: none;
    border-right: 1px solid {P.BORDER};
}}
QToolButton#RailButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
}}
QToolButton#RailButton:hover {{ background: {P.HOVER_BG}; border: 1px solid {P.BORDER}; }}
QToolButton#RailButton:checked {{
    background: {P.SELECT_BG};
    border: 1px solid {P.SELECT_BORDER};
}}
QFrame#RailDivider {{ background: {P.BORDER}; border: none; max-height: 1px; }}

/* ---- canvas overlays ---- */
QGraphicsView#MiniMap {{
    background: {P.CANVAS_BG};
    border: 1px solid {P.BORDER};
    border-radius: 3px;
}}
QLabel#ZoomBadge {{
    background: {P.CHROME};
    border: 1px solid {P.BORDER};
    border-radius: 3px;
    color: {P.SUBTEXT};
    font-family: {MONO};
    font-size: 9pt;
}}
QWidget#ExploreBar {{
    background: {P.SELECT_BG};
    border-bottom: 1px solid {P.SELECT_BORDER};
}}
QLabel#ExploreLabel {{ color: {P.TEXT}; font-size: {FONT_PT_SMALL}pt; }}
QToolButton#ExploreButton {{
    background: {P.CHROME};
    border: 1px solid {P.BORDER};
    border-radius: 3px;
    padding: 0px 8px;
    font-size: {FONT_PT_SMALL}pt;
}}
QToolButton#ExploreButton:hover {{ background: {P.HOVER_BG}; border-color: {P.SUBTEXT}; }}

/* ---- dock panel headers ---- */
QWidget#DockTitle {{
    background: {P.CHROME_LO};
    border-bottom: 1px solid {P.BORDER};
}}
QLabel#DockTitleText {{
    color: {P.SUBTEXT};
    font-size: 8.5pt;
    font-weight: 700;
    letter-spacing: 0.7px;
}}
QToolButton#DockButton {{ background: transparent; border: none; border-radius: 2px; }}
QToolButton#DockButton:hover {{ background: {P.HOVER_BG}; }}

/* ---- command palette ---- */
QFrame#PaletteFrame {{
    background: {P.ELEVATED};
    border: 1px solid {P.BORDER};
    border-radius: 4px;
}}
QLineEdit#PaletteInput {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {P.BORDER};
    border-radius: 0px;
    padding: 12px 16px;
    font-size: 11pt;
    color: {P.TEXT};
}}
QListWidget#PaletteList {{
    background: transparent;
    border: none;
    outline: none;
    padding: 2px;
}}
QListWidget#PaletteList::item {{
    padding: 2px 12px;
    min-height: 18px;
    border-radius: 3px;
    color: {P.SUBTEXT};
}}
QListWidget#PaletteList::item:selected {{ background: {P.SELECT_BG}; color: {P.TEXT}; }}

/* ---- trees / lists ---- */
QTreeWidget, QListWidget {{
    background-color: {P.PANEL_BG};
    color: {P.TEXT};
    border: none;
    border-right: 1px solid {P.BORDER};
    outline: none;
}}
QTreeWidget::item, QListWidget::item {{
    padding: 0px 8px;
    min-height: {ROW_HEIGHT - 3}px;
    max-height: {ROW_HEIGHT + 1}px;
}}
QTreeWidget::item:selected, QListWidget::item:selected {{
    background-color: {P.SELECT_BG};
    color: {P.TEXT};
}}
QTreeWidget::item:hover:!selected, QListWidget::item:hover:!selected {{
    background-color: {P.HOVER_BG};
}}
QHeaderView {{ background: {P.CHROME}; }}
QHeaderView::section {{
    background: {grad};
    color: {P.SUBTEXT};
    padding: 3px 8px;
    font-size: 8.5pt;
    text-transform: uppercase;
    border: none;
    border-right: 1px solid {P.BORDER_SOFT};
    border-bottom: 1px solid {P.BORDER};
    font-weight: 600;
}}
QHeaderView::section:hover {{ background: {P.HOVER_BG}; }}

/* ---- tabs ---- */
QTabWidget::pane {{ border: 1px solid {P.BORDER}; background-color: {P.PANEL_BG}; top: -1px; }}
QTabBar {{ background: {P.CHROME}; }}
QTabBar::tab {{
    background: {P.CHROME_LO};
    color: {P.SUBTEXT};
    padding: 4px 12px;
    /* One weight for every tab: bolding only the selected one made its
       label wider than the size hint Qt computed at normal weight, and the
       overflow ran underneath the close button. */
    margin-right: 1px;
    border: 1px solid {P.BORDER};
    border-bottom: none;
    border-top-left-radius: 3px;
    border-top-right-radius: 3px;
}}
QTabBar::tab:selected {{
    background-color: {P.PANEL_BG};
    color: {P.TEXT};
    border-top: 2px solid {P.SUBTEXT};
}}
QTabBar::tab:hover:!selected {{ background-color: {P.HOVER_BG}; color: {P.TEXT}; }}
QTabBar::close-button {{ subcontrol-position: right; }}
QTabWidget#MainTabs > QTabBar::tab {{ padding-right: 28px; }}

/* ---- tables ---- */
QTableWidget {{
    background-color: {P.PANEL_BG};
    alternate-background-color: {P.ALT_ROW};
    gridline-color: {P.BORDER_SOFT};
    border: 1px solid {P.BORDER};
    selection-background-color: {P.SELECT_BG};
    selection-color: {P.TEXT};
    outline: none;
}}
QTableWidget::item {{ padding: 0px 8px; border: none; }}
QTableWidget::item:selected {{ background-color: {P.SELECT_BG}; color: {P.TEXT}; }}
QTableCornerButton::section {{ background: {P.CHROME_LO}; border: none; }}

/* ---- inputs ---- */
QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser, QSpinBox, QComboBox {{
    background-color: {P.PANEL_BG};
    color: {P.TEXT};
    border: 1px solid {P.BORDER};
    border-radius: 3px;
    padding: 2px 8px;
    selection-background-color: {P.SELECT_BG};
    selection-color: {P.TEXT};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus,
QSpinBox:focus, QComboBox:focus {{ border: 1px solid {P.SUBTEXT}; }}
QComboBox::drop-down {{ border: none; width: 16px; }}
QComboBox QAbstractItemView {{
    background-color: {P.PANEL_BG};
    border: 1px solid {P.BORDER};
    selection-background-color: {P.SELECT_BG};
    selection-color: {P.TEXT};
}}

/* ---- buttons ---- */
QPushButton {{
    background: {grad};
    color: {P.TEXT};
    border: 1px solid {P.BORDER};
    border-radius: 3px;
    padding: 4px 12px;
}}
QPushButton:hover {{ background: {P.HOVER_BG}; border: 1px solid {P.SUBTEXT}; }}
QPushButton:pressed {{ background: {P.SELECT_BG}; }}
QPushButton:disabled {{ color: {P.TEXT_FAINT}; background: {P.CHROME}; }}
QPushButton#Primary {{
    background: {P.SELECT_BG};
    color: {P.TEXT};
    border: 1px solid {P.SELECT_BORDER};
    font-weight: 600;
}}
QPushButton#Primary:hover {{ background: {P.ACCENT_MUTED}; border-color: {P.ACCENT}; }}
QPushButton#Primary:disabled {{
    background: {P.CHROME}; color: {P.TEXT_FAINT}; border: 1px solid {P.BORDER};
}}

/* ---- checkboxes / sliders ---- */
QCheckBox {{ padding: 2px 0px; spacing: 6px; }}
QCheckBox::indicator {{
    width: 13px; height: 13px;
    border: 1px solid {P.BORDER};
    border-radius: 2px;
    background: {P.PANEL_BG};
}}
QCheckBox::indicator:checked {{ background: {P.SUBTEXT}; border-color: {P.SUBTEXT}; }}
QSlider::groove:horizontal {{ height: 3px; background: {P.BORDER}; border-radius: 1px; }}
QSlider::sub-page:horizontal {{ background: {P.SUBTEXT}; border-radius: 1px; }}
QSlider::handle:horizontal {{
    background: {P.TEXT};
    border: none;
    width: 10px;
    margin: -5px 0;
    border-radius: 2px;
}}

/* ---- docks ---- */
QDockWidget::title {{
    background: {grad};
    border-bottom: 1px solid {P.BORDER};
    padding: 4px 8px;
    text-align: left;
    font-weight: 600;
    color: {P.SUBTEXT};
}}

/* ---- splitter grips ---- */
QSplitter::handle {{ background: {P.BG}; }}
QSplitter::handle:horizontal {{ width: 4px; border-left: 1px solid {P.BORDER}; }}
QSplitter::handle:vertical {{ height: 4px; border-top: 1px solid {P.BORDER}; }}
QSplitter::handle:hover {{ background: {P.ACCENT_MUTED}; }}

/* ---- status bar ---- */
QStatusBar {{
    background: {grad};
    color: {P.SUBTEXT};
    border-top: 1px solid {P.BORDER};
}}
QStatusBar::item {{ border: none; }}
QLabel#StatusSeg {{ color: {P.SUBTEXT}; padding: 0px 12px; font-size: 9pt; border-right: 1px solid {P.BORDER}; }}
QLabel#StatusSegLast {{ color: {P.SUBTEXT}; padding: 0px 12px; font-size: 9pt; }}
QLabel#StatusSegAlert {{
    color: {P.TIER_SINGLE}; font-weight: 600; font-size: 9pt;
    padding: 0px 12px; border-right: 1px solid {P.BORDER};
}}

/* ---- scrollbars ---- */
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 0px; }}
QScrollBar::handle:vertical {{
    background: {P.BORDER}; border-radius: 5px; min-height: 26px; margin: 2px;
}}
QScrollBar::handle:vertical:hover {{ background: {P.SUBTEXT}; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 0px; }}
QScrollBar::handle:horizontal {{
    background: {P.BORDER}; border-radius: 5px; min-width: 26px; margin: 2px;
}}
QScrollBar::handle:horizontal:hover {{ background: {P.SUBTEXT}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0px; width: 0px; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---- group boxes ---- */
QGroupBox {{
    border: 1px solid {P.BORDER};
    border-radius: 3px;
    margin-top: 8px;
    padding-top: 8px;
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 8px; padding: 0px 4px;
    color: {P.SUBTEXT}; font-weight: 600;
}}

/* ---- named content styles (replacing per-widget setStyleSheet) ---- */
QLabel#SectionHeader {{
    color: {P.TEXT}; font-size: 12pt; font-weight: 600; padding: 8px 2px 4px 2px;
}}
QLabel#SubHeader {{ color: {P.SUBTEXT}; font-size: 9.5pt; padding: 0px 2px 6px 2px; }}
QLabel#SectionLabel {{
    color: {P.TEXT}; font-weight: 600; font-size: 10.5pt; padding: 12px 0px 2px 0px;
}}
QLabel#Note {{ color: {P.SUBTEXT}; }}
QToolButton#AboutToggle {{ color: {P.TEXT_FAINT}; font-size: 9.5pt; padding: 2px 4px; }}
QToolButton#AboutToggle:hover {{ color: {P.ACCENT}; background: transparent; border: 1px solid transparent; }}
QLabel#Hint {{ color: {P.SUBTEXT}; padding: 4px 0px; }}
QLabel#Legend {{
    color: {P.SUBTEXT};
    font-size: 9pt;
    background: {P.CHROME};
    border: 1px solid {P.BORDER};
    border-radius: 3px;
    padding: 8px;
}}
QWidget#StatCard {{
    background: {P.PANEL_BG}; border: 1px solid {P.BORDER}; border-radius: 3px;
}}
QLabel#StatValue {{ font-size: 19pt; font-weight: 600; color: {P.TEXT}; }}
QLabel#StatLabel {{ color: {P.SUBTEXT}; font-size: 9.5pt; }}
QLabel#PhotoFrame {{
    background-color: {P.PANEL_BG};
    border: 1px dashed {P.BORDER};
    border-radius: 3px;
    color: {P.TEXT_FAINT};
    font-size: 9pt;
}}
QLabel#ProfileName {{ font-size: 11.5pt; font-weight: 600; }}
QLabel#ProfileRole {{ color: {P.SUBTEXT}; font-size: 9.5pt; }}
QLabel#ProfileDetails {{ color: {P.TEXT}; font-size: 9pt; padding-top: 8px; }}
QWidget#Toolstrip {{
    background: {grad};
    border-bottom: 1px solid {P.BORDER};
}}
QScrollArea {{ background: transparent; border: none; }}
QDockWidget {{ color: {P.SUBTEXT}; }}
QLabel#ProfilePlaceholder {{ color: {P.TEXT_FAINT}; font-size: 9.5pt; }}
QLabel#Callout {{
    background: {P.PANEL_BG};
    color: {P.TEXT};
    border: 1px solid {P.BORDER};
    border-left: 3px solid {P.BORDER};
    border-radius: 3px;
    padding: 10px 12px;
}}
QWidget#CanvasFrame {{ background: {P.CANVAS_BG}; border: 1px solid {P.BORDER}; }}

/* ---- the left navigator: case file and entity ontology, tabbed ---- */
QTabWidget#Navigator::pane {{
    border: none;
    border-right: 1px solid {P.BORDER};
    background: {P.PANEL_BG};
}}
QTabWidget#Navigator > QTabBar::tab {{
    padding: 5px 14px;
    background: {P.CHROME_LO};
    border: none;
    border-right: 1px solid {P.BORDER};
    border-bottom: 2px solid transparent;
    color: {P.SUBTEXT};
}}
QTabWidget#Navigator > QTabBar::tab:selected {{
    background: {P.PANEL_BG};
    color: {P.TEXT};
    border-bottom: 2px solid {P.SUBTEXT};
}}
QTabWidget#Navigator > QTabBar::tab:hover:!selected {{ color: {P.TEXT}; }}

/* ---- printable pages keep a paper-white document look in both themes ---- */
QFrame#ReportPage, QFrame#ProfilePage {{ background-color: {PAPER_BG}; }}
QFrame#ReportPage QWidget, QFrame#ProfilePage QWidget {{ background-color: transparent; }}
QFrame#ReportPage QLabel, QFrame#ProfilePage QLabel {{ color: {PAPER_INK}; font-size: 10pt; }}
QLabel#PaperPhotoFrame {{
    background-color: #f1f2f6;
    border: 1px dashed #c9cdd6;
    border-radius: 3px;
    color: #8b92a2;
    font-size: 8.5pt;
}}
QFrame#ReportPage QGroupBox, QFrame#ProfilePage QGroupBox {{
    color: {PAPER_MUTED}; border: 1px solid #d6d9e3;
}}
"""


# Applied once at startup; call build_stylesheet() again after set_theme().
STYLE_SHEET = build_stylesheet()
