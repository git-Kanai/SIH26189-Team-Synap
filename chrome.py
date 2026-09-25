"""
Application chrome: the window frame, the ribbon, dock title bars and the
command palette.

Almost none of this comes from Qt's defaults. Four pieces carry most of the
difference between a plain Qt window and a desktop tool:

1. The title bar is painted by Windows, not by Qt. A dark app under a bright
   accent-coloured caption bar looks unfinished, and no stylesheet can reach
   the caption because the desktop window manager draws it.
   `apply_window_chrome()` goes through DWM to colour it, so the frame
   matches the app instead of the user's accent colour.

2. The ribbon is tabbed and dense. The previous toolbar put thirteen large
   icon-over-text buttons in one row and filled the width with them.
   Maltego fits roughly thirty commands in the same space by stacking three
   small icon-beside-text rows per column and reserving the large treatment
   for the two or three commands that start a workflow. Tabs remove the
   width ceiling entirely, which made room for the analytics that were
   previously buried in menus.

3. Docks get a real title bar. Qt's default is a text label with two generic
   buttons. A panel header with a glyph, a tight caption and flat
   affordances follows the IDE convention instead.

4. Ctrl+K. A command palette is the cheapest route to a command that exists
   but cannot be found in the menus.
"""

import sys

from PyQt5.QtWidgets import (
    QWidget, QLabel, QToolButton, QVBoxLayout, QHBoxLayout, QGridLayout,
    QFrame, QTabBar, QStackedWidget, QSizePolicy, QDialog, QLineEdit,
    QListWidget, QListWidgetItem, QAbstractItemView, QApplication,
)
from PyQt5.QtCore import Qt, QSize, pyqtSignal
from PyQt5.QtGui import QColor, QKeySequence

import icons
from style import P
from core.navigation import fuzzy_score


# ---------------------------------------------------------------------------
# 1. Window frame
# ---------------------------------------------------------------------------

# Documented DWM window attributes. 20 is the Win10 1809+ "use the dark
# immersive caption" flag (19 on the earliest builds that had it at all);
# 35 and 36 are the Win11 22H2+ explicit caption/text colours, which are what
# actually let the frame match the app rather than merely being "dark".
_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_BORDER_COLOR = 34
_DWMWA_CAPTION_COLOR = 35
_DWMWA_TEXT_COLOR = 36


def _colorref(hex_color):
    """Win32 COLORREF is 0x00BBGGRR, byte-reversed from the usual #RRGGBB."""
    c = QColor(hex_color)
    return c.blue() << 16 | c.green() << 8 | c.red()


def apply_window_chrome(widget, dark=True):
    """Colour the native title bar to match the app.

    Returns True if the window manager accepted anything. Every call is
    best-effort: this is cosmetic, it is Windows-only, and the attributes
    arrived in different Windows builds, so failure has to be silent rather
    than fatal. On anything else the app simply keeps the system caption.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return False

    # winId() forces native window creation, which has to have happened before
    # DWM will accept attributes for the handle.
    hwnd = wintypes.HWND(int(widget.winId()))
    try:
        dwm = ctypes.windll.dwmapi
    except Exception:
        return False

    def set_attr(attribute, value):
        data = ctypes.c_int(value)
        return dwm.DwmSetWindowAttribute(
            hwnd, ctypes.c_uint(attribute), ctypes.byref(data), ctypes.sizeof(data)
        )

    ok = False
    flag = 1 if dark else 0
    if set_attr(_DWMWA_USE_IMMERSIVE_DARK_MODE, flag) == 0:
        ok = True
    else:
        ok = set_attr(_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, flag) == 0

    # Win11 22H2+: paint the caption in the app's own chrome colour so the
    # frame and the ribbon are literally the same surface. Older builds
    # reject these and keep the plain dark caption from above.
    if set_attr(_DWMWA_CAPTION_COLOR, _colorref(P.CHROME)) == 0:
        ok = True
        set_attr(_DWMWA_TEXT_COLOR, _colorref(P.TEXT))
        set_attr(_DWMWA_BORDER_COLOR, _colorref(P.BORDER))
    return ok


# ---------------------------------------------------------------------------
# 1b. Branded shell: an app-drawn title bar replacing the system caption
# ---------------------------------------------------------------------------

# Win32 messages and hit-test codes. Dragging and resizing are handed back to
# the window manager through these rather than being simulated in Qt, which
# is how this frameless window keeps snap, shake and the Aero layout
# preview. See TitleBar.mousePressEvent.
_WM_NCLBUTTONDOWN = 0x00A1
_HTCAPTION = 2
_HT_EDGES = {
    "left": 10, "right": 11, "top": 12, "topleft": 13, "topright": 14,
    "bottom": 15, "bottomleft": 16, "bottomright": 17,
}
RESIZE_MARGIN = 5


def _send_nc_drag(widget, hit_code):
    """Ask Windows to take over a drag or resize from here.

    A frameless window normally loses everything the OS gives a window for
    free: snap to half the screen, drag to the top to maximise, the
    translucent layout preview, shake-to-minimise. Releasing the mouse
    capture and posting WM_NCLBUTTONDOWN with the hit code under the pointer
    hands the gesture to the window manager mid-drag, which restores all of
    it. Returns False on anything but Windows so the caller can fall back to
    moving the window by hand.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.ReleaseCapture()
        user32.SendMessageW(int(widget.window().winId()),
                            _WM_NCLBUTTONDOWN, hit_code, 0)
        return True
    except Exception:
        return False


class WindowButton(QToolButton):
    """One of the three caption buttons.

    Sized to the Windows convention (46x30 at 100% scale) rather than as a
    generic toolbutton; caption buttons of the wrong size stand out.
    """

    def __init__(self, glyph, tip, danger=False, parent=None):
        super().__init__(parent)
        self.setObjectName("WindowButtonDanger" if danger else "WindowButton")
        self.setFixedSize(48, 36)
        self.setToolTip(tip)
        self._glyph = glyph
        self.setFocusPolicy(Qt.NoFocus)
        self.refresh()

    def refresh(self):
        self.setIcon(icons.icon(self._glyph, P.SUBTEXT, 10))
        self.setIconSize(QSize(10, 10))

    def set_glyph(self, glyph):
        self._glyph = glyph
        self.refresh()


class TitleBar(QFrame):
    """The app's own caption bar.

    The system caption contributes generic buttons, the user's accent colour
    and a strip of dead space above the app. Replacing it costs the three
    window controls, reimplemented here, and gains a caption carrying the app
    mark, the menu bar and the document title on one row, which also saves a
    row of height over a system caption plus a separate menu bar.
    """

    def __init__(self, window, title="", menu_bar=None):
        super().__init__(window)
        self.setObjectName("TitleBar")
        # Never shorter than one menu-bar row, which is font-derived; see the
        # setFixedHeight on the menu bar below.
        self.setFixedHeight(38)
        self._window = window

        row = QHBoxLayout(self)
        row.setContentsMargins(7, 0, 0, 0)
        row.setSpacing(6)

        self._mark = QLabel()
        self._mark.setPixmap(icons.app_icon().pixmap(18, 18))
        row.addWidget(self._mark)

        if menu_bar is not None:
            menu_bar.setObjectName("ShellMenuBar")
            menu_bar.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
            # Never shorter than one menu row, or the items are laid out
            # outside the visible rect and the bar renders blank.
            menu_bar.setFixedHeight(max(self.height(),
                                        menu_bar.sizeHint().height()))
            row.addWidget(menu_bar)

        row.addStretch(1)
        self._title = QLabel(title)
        self._title.setObjectName("TitleBarText")
        row.addWidget(self._title)
        row.addStretch(1)

        self._minimise = WindowButton("win_min", "Minimise")
        self._minimise.clicked.connect(window.showMinimized)
        self._maximise = WindowButton("win_max", "Maximise")
        self._maximise.clicked.connect(self.toggle_maximised)
        self._close = WindowButton("win_close", "Close", danger=True)
        self._close.clicked.connect(window.close)
        for button in (self._minimise, self._maximise, self._close):
            row.addWidget(button)

    def setTitle(self, text):
        self._title.setText(text)

    def toggle_maximised(self):
        window = self._window
        if window.isMaximized():
            window.showNormal()
        else:
            window.showMaximized()
        self.sync_state()

    def sync_state(self):
        maximised = self._window.isMaximized()
        self._maximise.set_glyph("win_restore" if maximised else "win_max")
        self._maximise.setToolTip("Restore" if maximised else "Maximise")

    def refresh_theme(self):
        self._mark.setPixmap(icons.app_icon().pixmap(18, 18))
        for button in (self._minimise, self._maximise, self._close):
            button.refresh()
        self.sync_state()

    # -- dragging ----------------------------------------------------------

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        if self._window.isMaximized():
            # Dragging a maximised window has to restore it first, and the
            # restored window should land under the cursor rather than jumping
            # to wherever it happened to be before.
            ratio = event.globalPos().x() / max(self._window.width(), 1)
            self._window.showNormal()
            self.sync_state()
            geometry = self._window.frameGeometry()
            self._window.move(int(event.globalPos().x() - geometry.width() * ratio),
                              max(0, event.globalPos().y() - self.height() // 2))
        if not _send_nc_drag(self, _HTCAPTION):
            self._drag_origin = event.globalPos() - self._window.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        # Only reached on platforms where the native drag above is unavailable.
        origin = getattr(self, "_drag_origin", None)
        if origin is not None and event.buttons() & Qt.LeftButton:
            self._window.move(event.globalPos() - origin)

    def mouseReleaseEvent(self, event):
        self._drag_origin = None

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.toggle_maximised()


class ShellMixin:
    """Frameless-window behaviour for the main window.

    Removing the system caption also removes what the system provided along
    with it, so two things are restored here: the window's resize borders,
    and the caption button glyphs tracking the maximised state.
    """

    def install_shell(self, title, menu_bar=None):
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setMouseTracking(True)
        self.title_bar = TitleBar(self, title, menu_bar)
        self._resize_edge = None
        return self.title_bar

    def _edge_at(self, pos):
        """Which border, if any, the pointer is on."""
        if self.isMaximized():
            return None
        margin = RESIZE_MARGIN
        on_left = pos.x() <= margin
        on_right = pos.x() >= self.width() - margin
        on_top = pos.y() <= margin
        on_bottom = pos.y() >= self.height() - margin
        if on_top and on_left:
            return "topleft"
        if on_top and on_right:
            return "topright"
        if on_bottom and on_left:
            return "bottomleft"
        if on_bottom and on_right:
            return "bottomright"
        if on_left:
            return "left"
        if on_right:
            return "right"
        if on_top:
            return "top"
        if on_bottom:
            return "bottom"
        return None

    _EDGE_CURSORS = {
        "left": Qt.SizeHorCursor, "right": Qt.SizeHorCursor,
        "top": Qt.SizeVerCursor, "bottom": Qt.SizeVerCursor,
        "topleft": Qt.SizeFDiagCursor, "bottomright": Qt.SizeFDiagCursor,
        "topright": Qt.SizeBDiagCursor, "bottomleft": Qt.SizeBDiagCursor,
    }

    def mouseMoveEvent(self, event):
        edge = self._edge_at(event.pos())
        self.setCursor(self._EDGE_CURSORS.get(edge, Qt.ArrowCursor))
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        edge = self._edge_at(event.pos())
        if event.button() == Qt.LeftButton and edge:
            _send_nc_drag(self, _HT_EDGES[edge])
            return
        super().mousePressEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.WindowStateChange and hasattr(self, "title_bar"):
            self.title_bar.sync_state()
            # A maximised frameless window must not keep a rounded/inset look;
            # the margin is what leaves room for the resize border otherwise.
            self.setContentsMargins(0, 0, 0, 0)


# ---------------------------------------------------------------------------
# 2. Ribbon
# ---------------------------------------------------------------------------

# Three of these set the group height, so they account for the ribbon's whole
# vertical budget. At 9pt a label needs ~24px before its descenders start
# clipping.
RIBBON_SMALL_ROW = 24      # three of these stack inside one group
RIBBON_LARGE_H = RIBBON_SMALL_ROW * 3


class RibbonGroup(QFrame):
    """One captioned cluster of commands inside a ribbon page.

    Commands go in as either *large* (icon over label, full group height, for
    the one or two commands that begin a workflow) or *small* (icon beside
    label, one of three stacked rows). The three-row grid fits thirty
    commands into the height a row of thirteen large buttons needs.
    """

    def __init__(self, caption, parent=None):
        super().__init__(parent)
        self.setObjectName("RibbonGroup")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 3, 6, 1)
        outer.setSpacing(1)

        self._grid = QGridLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(1)
        self._grid.setVerticalSpacing(0)
        outer.addLayout(self._grid, 1)

        label = QLabel(caption)
        label.setObjectName("RibbonCaption")
        label.setAlignment(Qt.AlignCenter)
        outer.addWidget(label)

        self._column = 0        # next free grid column
        self._small_row = 0     # next free row within the current small column
        self._in_small_column = False

    def large(self, action):
        """A full-height icon-over-text button, for workflow starters only."""
        if self._in_small_column:
            self._column += 1
            self._in_small_column = False
            self._small_row = 0
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        button.setIconSize(QSize(24, 24))
        button.setObjectName("RibbonLarge")
        button.setFixedHeight(RIBBON_LARGE_H)
        button.setMinimumWidth(46)
        button.setCursor(Qt.PointingHandCursor)
        self._grid.addWidget(button, 0, self._column, 3, 1)
        self._column += 1
        return button

    def small(self, action):
        """One row of a three-row stack. Wraps to a new column automatically."""
        if not self._in_small_column or self._small_row >= 3:
            if self._in_small_column:
                self._column += 1
            self._in_small_column = True
            self._small_row = 0
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        button.setIconSize(QSize(16, 16))
        button.setObjectName("RibbonSmall")
        button.setFixedHeight(RIBBON_SMALL_ROW)
        button.setCursor(Qt.PointingHandCursor)
        button.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._grid.addWidget(button, self._small_row, self._column)
        self._small_row += 1
        return button

    def widget(self, custom, rowspan=3):
        """Drop an arbitrary control (a slider, a combo) into the group."""
        if self._in_small_column:
            self._column += 1
            self._in_small_column = False
            self._small_row = 0
        self._grid.addWidget(custom, 0, self._column, rowspan, 1)
        self._column += 1
        return custom


class RibbonPage(QWidget):
    """A horizontal run of groups, separated by hairlines."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("RibbonPage")
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(3, 2, 3, 0)
        self._row.setSpacing(0)
        self._row.addStretch(1)

    def group(self, caption):
        group = RibbonGroup(caption, self)
        # insert before the trailing stretch so groups stay left-packed
        self._row.insertWidget(self._row.count() - 1, group)
        return group


class Ribbon(QWidget):
    """Tabbed command surface.

    Tabs remove the width ceiling. The previous single-row toolbar had a hard
    budget: this display reports 144 logical DPI, where a labelled button
    costs about 100px, so seventeen of them silently fell into Qt's overflow
    menu and two whole groups disappeared. With pages, each page only has to
    fit its own commands, and every command stays on a surface rather than in
    a menu.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Ribbon")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        self.tab_bar = QTabBar()
        self.tab_bar.setObjectName("RibbonTabs")
        self.tab_bar.setDrawBase(False)
        self.tab_bar.setExpanding(False)
        self.tab_bar.setFocusPolicy(Qt.NoFocus)

        header = QWidget()
        header.setObjectName("RibbonHeader")
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(4, 0, 6, 0)
        header_row.setSpacing(4)
        header_row.addWidget(self.tab_bar)
        header_row.addStretch(1)
        self._header_row = header_row
        column.addWidget(header)

        self.pages = QStackedWidget()
        self.pages.setObjectName("RibbonBody")
        column.addWidget(self.pages)

        self.tab_bar.currentChanged.connect(self.pages.setCurrentIndex)
        self._pages_by_name = {}

    def page(self, name):
        """Get or create a ribbon page by name."""
        if name in self._pages_by_name:
            return self._pages_by_name[name]
        page = RibbonPage(self)
        self.pages.addWidget(page)
        self.tab_bar.addTab(name)
        self._pages_by_name[name] = page
        return page

    def add_corner_widget(self, widget):
        """Right-hand end of the tab strip: search boxes, mode toggles."""
        self._header_row.addWidget(widget)
        return widget


# ---------------------------------------------------------------------------
# 3. Dock title bars
# ---------------------------------------------------------------------------

class DockTitleBar(QWidget):
    """A flat panel header, in place of Qt's default dock caption.

    Qt's own title bar is a plain text label plus a float and a close button
    drawn from the widget style, the most conspicuous unstyled surface in a
    Qt app. This is the same three elements laid out tightly, with a glyph
    added, so a stack of panels matches the rest of the chrome.
    """

    def __init__(self, title, glyph=None, dock=None):
        super().__init__(dock)
        self.setObjectName("DockTitle")
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 4, 0)
        row.setSpacing(6)
        self.setFixedHeight(26)

        if glyph:
            mark = QLabel()
            mark.setPixmap(icons.icon(glyph, P.TEXT_FAINT, 14).pixmap(14, 14))
            row.addWidget(mark)

        self._label = QLabel(title.upper())
        self._label.setObjectName("DockTitleText")
        row.addWidget(self._label)
        row.addStretch(1)

        if dock is not None:
            for glyph_name, tip, slot in (
                ("panel_bottom", "Float", lambda: dock.setFloating(not dock.isFloating())),
                ("close", "Close", dock.close),
            ):
                button = QToolButton()
                button.setObjectName("DockButton")
                button.setIcon(icons.icon(glyph_name, P.TEXT_FAINT, 13))
                button.setIconSize(QSize(13, 13))
                button.setToolTip(tip)
                button.setFixedSize(21, 21)
                button.clicked.connect(slot)
                row.addWidget(button)

    def setTitle(self, text):
        self._label.setText(text.upper())


def dress_dock(dock, glyph=None):
    """Give a QDockWidget the flat panel header above."""
    dock.setTitleBarWidget(DockTitleBar(dock.windowTitle(), glyph, dock))
    return dock


# ---------------------------------------------------------------------------
# 4. Command palette
# ---------------------------------------------------------------------------

#: Palette ranking lives in `core.navigation`, imported above and re-exported
#: here. The palette is its only caller today; a future web command bar ranks
#: from the same function instead of growing a second scoring rule.


class CommandPalette(QDialog):
    """Ctrl+K. Type a few letters, press Enter.

    Commands are supplied as (label, group, QAction) so one list drives both
    the palette and the ribbon. The palette holds no behaviour of its own and
    only dispatches actions that already exist, so it cannot drift out of
    sync with the menus.
    """

    def __init__(self, commands, parent=None):
        super().__init__(parent)
        self.setObjectName("CommandPalette")
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        self._commands = commands

        frame = QFrame(self)
        frame.setObjectName("PaletteFrame")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)

        column = QVBoxLayout(frame)
        column.setContentsMargins(1, 1, 1, 1)
        column.setSpacing(0)

        self.input = QLineEdit()
        self.input.setObjectName("PaletteInput")
        self.input.setPlaceholderText("Type a command…")
        self.input.textChanged.connect(self._refilter)
        column.addWidget(self.input)

        self.list = QListWidget()
        self.list.setObjectName("PaletteList")
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.itemActivated.connect(self._run)
        self.list.itemClicked.connect(self._run)
        column.addWidget(self.list)

        self.setFixedWidth(600)
        self._refilter("")

    def _refilter(self, query):
        self.list.clear()
        scored = []
        for label, group, action in self._commands:
            if not action.isEnabled():
                continue
            score = fuzzy_score(query, f"{group} {label}")
            if score is None:
                score = fuzzy_score(query, label)
            if score is None:
                continue
            scored.append((score, label, group, action))
        scored.sort(key=lambda row: (-row[0], row[1]))

        for _, label, group, action in scored[:60]:
            item = QListWidgetItem(f"{label}")
            item.setData(Qt.UserRole, action)
            shortcut = action.shortcut().toString(QKeySequence.NativeText)
            item.setData(Qt.UserRole + 1, group)
            if shortcut:
                item.setText(f"{label}  {shortcut}")
            if not action.icon().isNull():
                item.setIcon(action.icon())
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        # 22px a row, at most ten rows on screen at once
        rows = min(self.list.count(), 10)
        self.list.setFixedHeight(max(rows, 1) * 28 + 4)
        self.adjustSize()

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key_Down, Qt.Key_Up):
            count = self.list.count()
            if count:
                step = 1 if key == Qt.Key_Down else -1
                self.list.setCurrentRow((self.list.currentRow() + step) % count)
            return
        if key in (Qt.Key_Return, Qt.Key_Enter):
            item = self.list.currentItem()
            if item is not None:
                self._run(item)
            return
        if key == Qt.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)

    def _run(self, item):
        action = item.data(Qt.UserRole)
        self.accept()
        if action is not None:
            action.trigger()

    @staticmethod
    def open_for(parent, commands):
        """Show the palette centred near the top of the parent window.

        Near the top rather than dead centre: the result list grows
        downwards, so a palette anchored in the middle shifts while typing.
        """
        palette = CommandPalette(commands, parent)
        geometry = parent.geometry()
        palette.move(
            geometry.center().x() - palette.width() // 2,
            geometry.top() + max(90, geometry.height() // 8),
        )
        palette.show()
        palette.input.setFocus()
        return palette
