"""
FIR Network Analysis - Desktop GUI (Modern Style Variant)

Same layout/functionality as fir_network_gui.py, but with a clean,
modern flat UI instead of the old-school Workbench look.

Graph tab draws simple connected "blocks" (nodes) with lines between
them on a QGraphicsScene: no browser/webengine, no internet dependency.

This module is the orchestration layer only: MainWindow wires together
the sidebar, tabs, profile dock, and menus/toolbar, and owns the
in-memory app state (cases, graph, photos, etc). The pieces it composes
live in their own modules:
    style.py        - colors, stylesheet, photo sizing constants
    persistence.py  - cases.json / photos.json load/save
    graph_model.py  - sample data + build_graph_from_cases (no Qt)
    dialogs.py      - AddPersonDialog, CaseDialog, ImportSourceDialog
    graph_view.py   - the QGraphicsScene graph canvas + interaction,
                      mixed in as GraphViewMixin since it needs the same
                      self.graph/self.photos state as MainWindow

Requirements:
    pip install PyQt5 networkx

Run:
    python fir_network_gui_modern.py
"""

import sys
import os
import shutil

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTreeWidget, QTreeWidgetItem, QTabWidget, QTableWidget,
    QTableWidgetItem, QSplitter, QToolBar, QAction, QLabel,
    QHeaderView, QStatusBar, QDockWidget, QFrame, QDialog,
    QLineEdit, QMessageBox, QToolButton, QTabBar, QSizePolicy,
    QScrollArea, QPushButton, QGroupBox, QGridLayout, QMenu, QFileDialog,
    QMenuBar,
)
from PyQt5.QtCore import Qt, QUrl, QSize
from PyQt5.QtGui import QFont, QPainter, QPixmap, QDesktopServices, QColor
from PyQt5.QtPrintSupport import QPrinter, QPrintDialog

from style import (
    P, build_stylesheet, set_theme, qt_palette, apply_paper_palette,
    PAPER_INK, PAPER_MUTED,
    ROW_HEIGHT, mono_font, apply_table_density,
    apply_single_line_cells, add_cell_tooltips, apply_column_weights,
    relayout_columns, fit_rows_to_content,
    PROFILE_PHOTO_W, PROFILE_PHOTO_H, TAB_PHOTO_W, TAB_PHOTO_H,
)
import icons
import chrome
from chrome import Ribbon, CommandPalette, dress_dock, apply_window_chrome
from persistence import (
    DATA_DIR, PHOTOS_DIR, SOURCES_DIR,
    load_data, save_data, load_photos, save_photos, _slugify,
)
from graph_model import HAS_GRAPH_LIBS
from graph_view import GraphViewMixin, initials
from dialogs import (
    AddPersonDialog, CaseDialog, ImportSourceDialog, AiSettingsDialog,
    FaceCompareDialog, HAS_INGESTION
)
import ai_providers
from core.engine import IntelligenceEngine
from core import casefile, caserefs, roster
from core import subject as subject_facts
from core.caserefs import is_fir_number as _is_fir_number
from intelligence_views import IntelligenceViewsMixin
from geospatial_view import MovementViewMixin
from profile_view import ProfileViewMixin

if HAS_GRAPH_LIBS:
    import networkx as nx

try:
    from fir_extraction import extract_case_from_image
    HAS_EXTRACTION = True
except ImportError:
    HAS_EXTRACTION = False

try:
    from analysis import compute_anomalies
    HAS_ANALYSIS = True
except ImportError:
    HAS_ANALYSIS = False


# Deliberately descriptive rather than a product name. An invented one was
# tried and rejected; do not add another without being asked.
APP_TITLE = "Criminal Network Analysis"


class MainTabs(QTabWidget):
    """The central tab strip.

    Exists only to replace Qt's default close button, which renders as a hard
    red cross on this platform and is the single cheapest-looking pixel in the
    window. tabInserted() is Qt's own hook for touching a tab as it appears, so
    every call site that adds a tab gets this without knowing about it.
    """

    def tabInserted(self, index):
        super().tabInserted(index)
        if not self.tabsClosable():
            return
        # Qt's own close button paints a style primitive and ignores setIcon(),
        # so the only way to change the glyph is to supply a different widget.
        button = QToolButton()
        button.setIcon(icons.icon("close", P.TEXT_FAINT, 9))
        button.setIconSize(QSize(9, 9))
        button.setAutoRaise(True)
        button.setFixedSize(14, 14)
        button.setCursor(Qt.PointingHandCursor)
        button.setToolTip("Close tab")
        button.clicked.connect(lambda: self._close_tab_for(button))
        self.tabBar().setTabButton(index, QTabBar.RightSide, button)

    def _close_tab_for(self, button):
        """Tabs are movable, so the index captured at creation goes stale.
        Find the tab this button currently belongs to."""
        bar = self.tabBar()
        for index in range(bar.count()):
            if bar.tabButton(index, QTabBar.RightSide) is button:
                self.tabCloseRequested.emit(index)
                return


class MainWindow(chrome.ShellMixin, IntelligenceViewsMixin, MovementViewMixin,
                 ProfileViewMixin, GraphViewMixin, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(icons.app_icon())
        # 1480x920, not 1250x780. The window is the app's first claim about
        # how much it has to show, and a small default made a multi-panel
        # workbench open looking cramped on the machines it is demoed on.
        self.resize(1480, 920)
        # Measured, not guessed: the widest ribbon page (Home) needs 1323px at
        # this display's 144 DPI now the body face is 10pt, and a minimum that
        # forces groups into Qt's overflow menu is how the first version of the
        # toolbar silently lost two whole groups. See t_ribbon.py.
        self.setMinimumSize(1380, 780)
        self._apply_theme()
        # Every QAction in the app registers here as (label, group, action) so
        # the ribbon, the menus and Ctrl+K all dispatch the same objects.
        self._commands = []

        self.cases = []
        self.graph = None
        self.unlinked_people = []          # (name, role) added manually, no FIR
        self.person_details_extra = {}     # name -> {address, phone, aliases, notes}
        self.manual_links = []             # (u, v, relation) drawn via Link Mode
        self.ingested_records = []         # normalized records from Import Data Source (see ingestion.py)
        self._anomalies = {"frequency_spikes": [], "financial_outliers": [], "recommendations": []}
        self.photos = {}                   # name -> relative path under data/, own file (photos.json)
        self._network_analysis = {}        # name -> {betweenness, eigenvector, community, is_bridge}
        self.decisions = {"merges": [], "verifications": []}   # analyst merge/verify decisions
        self.engine = IntelligenceEngine()  # owns entities, assertions and all derived analysis
        self._overview_tab = None
        self._resolution_tab = None
        self._evidence_tab = None
        self._disruption_tab = None
        self._leads_tab = None
        self._timeline_tab = None
        self._ask_tab = None
        self._movement_tab = None
        self._load_from_disk()
        self.entity_info = self._build_entity_info()

        self._current_case = None          # case dict currently shown in Case Detail tab

        self.person_tabs = {}              # name -> tab widget, for the full profile tabs
        self._current_profile_name = None
        self._find_entity_tab = None       # the single Find Entity tab, if open
        self._anomalies_tab = None         # the single Suspicious Patterns tab, if open

        self.link_mode_active = False
        self._link_source = None
        self.link_mode_action = QAction("Link Mode", self, checkable=True)
        self.link_mode_action.toggled.connect(self.toggle_link_mode)

        self._build_menu()
        # The shell replaces the system caption, so the menu bar built above is
        # never installed on its own: it lives inside our title bar, which
        # QMainWindow accepts in the slot the menu bar would have occupied.
        self.setMenuWidget(self.install_shell(APP_TITLE, self._menu_bar))
        self._build_toolbar()
        self._build_central_area()
        self._build_profile_dock()
        self._build_entity_list_dock()
        self._build_analysis_log_dock()
        self.tabifyDockWidget(self._entity_list_dock, self._analysis_log_dock)
        self._entity_list_dock.raise_()
        self._build_status_bar()
        self._register_menu_commands()

    def _rebuild_engine(self):
        """Re-derives entities, assertions and every downstream analysis from
        the raw sources, then republishes the results onto the attributes the
        rest of the window already reads (self.graph, self._network_analysis)."""
        self.engine.rebuild(
            cases=self.cases,
            unlinked_people=self.unlinked_people,
            manual_links=self.manual_links,
            ingested_records=self.ingested_records,
            person_details_extra=self.person_details_extra,
            decisions=self.decisions,
        )
        self.graph = self.engine.graph
        self._network_analysis = self.engine.network_analysis

    def _compute_network_analysis(self):
        """Centrality, community and gatekeeper status now come from the
        engine's role analysis rather than being computed here. Kept as a thin
        accessor because several views call it directly after a local change."""
        self._network_analysis = self.engine.network_analysis

    def _compute_anomalies(self):
        """Recomputes the two data-driven anomaly detectors (frequency
        spikes, financial outliers, see analysis.py). Structural bridge
        detection is already part of _compute_network_analysis() above
        and isn't duplicated here; the Suspicious Patterns tab reads
        is_bridge from self._network_analysis directly."""
        self._anomalies = {"frequency_spikes": [], "financial_outliers": [], "recommendations": []}
        if not HAS_ANALYSIS:
            return
        self._anomalies = compute_anomalies(
            self.ingested_records,
            self._network_analysis,
            self.graph,
            self.engine.extra_recommendations(),
        )

    def _load_from_disk(self):
        """Loads cases.json (seeding it from the sample data on first run)
        and builds the graph from it via the rule-based builder."""
        data = load_data()
        self.cases = data["cases"]
        self.unlinked_people = [tuple(x) for x in data.get("unlinked_people", [])]
        self.person_details_extra = data.get("person_details_extra", {})
        self.manual_links = [tuple(x) for x in data.get("manual_links", [])]
        self.ingested_records = data.get("ingested_records", [])
        self.decisions = data.get("decisions") or {"merges": [], "verifications": []}
        self.decisions.setdefault("merges", [])
        self.decisions.setdefault("verifications", [])
        self._rebuild_engine()
        self.photos = load_photos()
        self._compute_anomalies()

    def _persist(self):
        """Writes the current in-memory state back to cases.json. Called
        after every mutation (new/edited case, added person, manual link)
        so nothing is lost on close."""
        save_data({
            "cases": self.cases,
            "unlinked_people": [list(t) for t in self.unlinked_people],
            "person_details_extra": self.person_details_extra,
            "manual_links": [list(t) for t in self.manual_links],
            "ingested_records": self.ingested_records,
            "decisions": self.decisions,
        })

    def _sync_after_mutation(self):
        """Rebuilds every view that derives from self.cases/graph, then
        saves to disk. Call this after any case-level change (add/edit
        case, or a new source import). Not needed for add_person/
        link-mode, which already patch the graph and views incrementally
        for responsiveness."""
        self._rebuild_engine()
        self.entity_info = self._build_entity_info()
        self._compute_anomalies()
        self._populate_sidebar_tree()
        self._populate_ontology_panel()
        self._populate_results_table()
        if self._find_entity_tab is not None and self.tabs.indexOf(self._find_entity_tab) != -1:
            self._populate_find_entity_table()
        if self._anomalies_tab is not None and self.tabs.indexOf(self._anomalies_tab) != -1:
            self._populate_anomalies_tables()
        self.refresh_intelligence_tabs()
        self.refresh_graph_view()
        self._persist()

    def _build_menu(self):
        # Built detached rather than through self.menuBar(): the shell's title
        # bar takes ownership of it so the menu sits on the caption row, the
        # way a product shell does, instead of costing a row of its own.
        menubar = QMenuBar()
        self._menu_bar = menubar

        file_menu = menubar.addMenu("File")
        file_menu.addAction(QAction("Open FIR Document...", self,
                                     triggered=self.open_fir_extraction_dialog))
        file_menu.addAction(QAction("Import Data Source...", self,
                                     triggered=self.open_import_source_dialog))
        file_menu.addAction(QAction("Export Case Report...", self,
                                     triggered=self.export_case_report))
        file_menu.addSeparator()
        file_menu.addAction(QAction("Exit", self, triggered=self.close))

        edit_menu = menubar.addMenu("Edit")
        edit_menu.addAction(QAction("New Case...", self, triggered=self.open_new_case_dialog))
        edit_menu.addAction(QAction("Edit Selected Case...", self, triggered=self._edit_current_case))
        edit_menu.addSeparator()
        edit_menu.addAction(QAction("Add Person...", self, triggered=self.open_add_person_dialog))

        view_menu = menubar.addMenu("View")
        view_menu.addAction(QAction("Case Navigator", self))
        view_menu.addAction(QAction("Network Graph", self))
        view_menu.addSeparator()
        view_menu.addAction(QAction("Find Entity...", self, triggered=self.open_find_entity_tab))
        view_menu.addAction(QAction("Suspicious Patterns...", self, triggered=self.open_anomalies_tab))
        view_menu.addSeparator()
        self.theme_action = QAction("Light Theme", self, checkable=True)
        self.theme_action.toggled.connect(self._on_theme_toggled)
        view_menu.addAction(self.theme_action)

        intel_menu = menubar.addMenu("Intelligence")
        intel_menu.addAction(QAction("Overview...", self,
                                      triggered=self.open_overview_tab))
        intel_menu.addSeparator()
        intel_menu.addAction(QAction("Identity Resolution...", self,
                                      triggered=self.open_resolution_tab))
        intel_menu.addAction(QAction("Evidence Ledger...", self,
                                      triggered=self.open_evidence_tab))
        intel_menu.addSeparator()
        intel_menu.addAction(QAction("Network Disruption...", self,
                                      triggered=self.open_disruption_tab))
        intel_menu.addAction(QAction("Investigative Leads...", self,
                                      triggered=self.open_leads_tab))
        intel_menu.addAction(QAction("Network Timeline...", self,
                                      triggered=self.open_timeline_tab))
        intel_menu.addAction(QAction("Movement & Meetings...", self,
                                      triggered=self.open_movement_tab))
        intel_menu.addSeparator()
        intel_menu.addAction(QAction("Call Transcripts...", self,
                                      triggered=self.open_transcripts_tab))
        intel_menu.addAction(QAction("OSINT Console...", self,
                                      triggered=self.open_osint_tab))
        intel_menu.addAction(QAction("Ask the Case File...", self,
                                      triggered=self.open_ask_tab))

        query_menu = menubar.addMenu("Query")
        query_menu.addAction(QAction("Run Extraction (LLM)", self,
                                      triggered=self.open_fir_extraction_dialog))
        query_menu.addAction(self.link_mode_action)
        query_menu.addAction(QAction("Rebuild Graph", self,
                                      triggered=self.refresh_graph_view))

        tools_menu = menubar.addMenu("Tools")
        tools_menu.addAction(QAction("AI Provider and Key...", self,
                                     triggered=self.open_ai_settings_dialog))
        tools_menu.addAction(QAction("Compare Faces...", self,
                                     triggered=self.open_face_compare_dialog))

        help_menu = menubar.addMenu("Help")
        help_menu.addAction(QAction("About", self))

    def _act(self, label, glyph=None, handler=None, shortcut=None, tip=None,
             checkable=False, palette_group=None):
        """Build one QAction and register it with the command palette.

        Every command in the app goes through here, which is what keeps the
        ribbon, the menus, the canvas rail and Ctrl+K from drifting apart:
        they all dispatch the same QAction object rather than each wiring up
        its own copy of a handler. Passing palette_group=None keeps a command
        out of the palette. Used for the handful of entries that are pure
        chrome, like a group's own dropdown.
        """
        action = QAction(label, self)
        if glyph:
            action.setIcon(icons.icon(glyph))
        if handler is not None:
            action.triggered.connect(lambda _checked=False, fn=handler: fn())
        if shortcut:
            action.setShortcut(shortcut)
            action.setShortcutContext(Qt.ApplicationShortcut)
        if tip:
            action.setToolTip(f"{label}\n{tip}")
            action.setStatusTip(tip)
        if checkable:
            action.setCheckable(True)
        if palette_group:
            self._commands.append((label, palette_group, action))
        # Actions on a ribbon page that is not currently visible are not in the
        # window's action list, so their shortcuts would not fire. Adding them
        # to the window directly makes every shortcut global to the app.
        self.addAction(action)
        return action

    def _build_toolbar(self):
        """A tabbed ribbon in place of the single-row toolbar.

        The old toolbar had a hard width budget and lost to it: this display
        reports 144 logical DPI, a labelled icon-over-text button costs about
        100px, and thirteen of them already used 1188px of a 1250px window.
        Everything else (every layout, every selection operation, every
        panel toggle) had nowhere to go, so eight analyses sat behind menus
        and the app looked like it did a fraction of what it does.

        Pages remove the ceiling. Within a page, commands are *small* by
        default (icon beside label, three to a column) and only the one or two
        that begin a workflow get the large treatment, which is how the
        reference tools fit thirty commands into the space this app was
        spending on thirteen.
        """
        self.ribbon = Ribbon(self)

        # ---------------------------------------------------------- Home
        home = self.ribbon.page("Home")

        group = home.group("Case file")
        group.large(self._act("New case", "case_new", self.open_new_case_dialog,
                              "Ctrl+N", "Create a case and type its FIR fields", palette_group="Case file"))
        group.small(self._act("Open FIR document", "extract", self.open_fir_extraction_dialog,
                              "Ctrl+O", "Read a scanned FIR and extract its fields", palette_group="Case file"))
        group.small(self._act("Import data source", "import", self.open_import_source_dialog,
                              "Ctrl+I", "Load CDR, financial or free-text records", palette_group="Case file"))
        group.small(self._act("Edit selected case", "case_open", self._edit_current_case,
                              None, "Edit the case selected in the navigator", palette_group="Case file"))

        group = home.group("Entities")
        group.large(self._act("Add person", "person_add", self.open_add_person_dialog,
                              "Ctrl+Shift+P", "Add a person not named in any case", palette_group="Entities"))
        group.small(self._act("Resolve identities", "merge", self.open_resolution_tab,
                              "Ctrl+R", "Review proposed merges of duplicate records", palette_group="Entities"))
        self.link_mode_action.setIcon(icons.icon("link"))
        self.link_mode_action.setToolTip("Link Mode\nClick two cards on the canvas to assert a link")
        self._commands.append(("Link mode", "Entities", self.link_mode_action))
        group.small(self.link_mode_action)
        group.small(self._act("Set photo for selection", "person_add",
                              self._set_photo_for_selection, None,
                              "Attach a photograph to the selected entity", palette_group="Entities"))

        group = home.group("Find")
        group.large(self._act("Find entity", "search", self.open_find_entity_tab,
                              "Ctrl+F", "Search every entity by name", palette_group="Find"))
        group.small(self._act("Command palette", "command", self.open_command_palette,
                              "Ctrl+K", "Search every command in the app", palette_group="Find"))
        group.small(self._act("Suspicious patterns", "alert", self.open_anomalies_tab,
                              None, "Ranked anomalies and recommended actions", palette_group="Find"))
        group.small(self._act("Network graph", "graph", self.focus_graph_tab,
                              "Ctrl+G", "Bring the canvas to the front", palette_group="Find"))

        group = home.group("Report")
        group.large(self._act("Ask", "ask", self.open_ask_tab,
                              None, "Question the evidence base in plain language", palette_group="Report"))
        group.small(self._act("Export case report", "export", self.export_case_report,
                              "Ctrl+E", "Build a printable annexure", palette_group="Report"))
        group.small(self._act("View source document", "case_open", self._view_current_case_source,
                              None, "Open the scanned FIR behind this case", palette_group="Report"))
        group.small(self._act("AI provider", "key", self.open_ai_settings_dialog,
                              "Ctrl+Shift+K", "Choose the model and enter a key for this session",
                              palette_group="Report"))

        # ------------------------------------------------------- Analyse
        analyse = self.ribbon.page("Analyse")

        group = analyse.group("Network analysis")
        group.large(self._act("Overview", "grid", self.open_overview_tab,
                              None, "Key figures across the whole network", palette_group="Analysis"))
        group.small(self._act("Evidence ledger", "ledger", self.open_evidence_tab,
                              None, "Every link with its source, method and confidence",
                              palette_group="Analysis"))
        group.small(self._act("Disruption analysis", "target", self.open_disruption_tab,
                              None, "Borgatti key-player sets: which removals fragment the network",
                              palette_group="Analysis"))
        group.small(self._act("Predicted links", "leads", self.open_leads_tab,
                              None, "Adamic-Adar lead generation over non-adjacent pairs",
                              palette_group="Analysis"))

        group = analyse.group("Layout")
        for kind in ("organic", "hierarchy", "circular", "grid", "radial"):
            import graph_layouts
            group.small(self._act(
                graph_layouts.LAYOUT_LABELS[kind], graph_layouts.LAYOUT_GLYPHS[kind],
                lambda k=kind: self.apply_layout(k), None,
                graph_layouts.LAYOUT_TIPS[kind], palette_group="Layout"))

        group = analyse.group("Selection")
        group.small(self._act("Select all", "select_all", self.select_all_nodes,
                              "Ctrl+A", "Select every entity on the canvas", palette_group="Selection"))
        group.small(self._act("Select none", "select_none", self.select_no_nodes,
                              "Ctrl+Shift+A", "Clear the selection", palette_group="Selection"))
        group.small(self._act("Invert selection", "select_invert", self.invert_selection,
                              "Ctrl+Shift+I", "Select everything not currently selected",
                              palette_group="Selection"))
        group.small(self._act("Add neighbours", "select_neighbours", self.select_neighbours,
                              "Ctrl+Shift+N", "Grow the selection by one hop",
                              palette_group="Selection"))
        group.small(self._act("Select whole cluster", "expand_node", self.select_component,
                              None, "Select everything reachable from the selection",
                              palette_group="Selection"))

        # -------------------------------------------------------- Forensics
        forensics = self.ribbon.page("Forensics")

        group = forensics.group("Time and place")
        group.large(self._act("Movement", "movement", self.open_movement_tab,
                              None, "Tower co-location: who was physically together",
                              palette_group="Forensics"))
        group.large(self._act("Timeline", "timeline", self.open_timeline_tab,
                              None, "What the investigation knew, year by year",
                              palette_group="Forensics"))
        group.large(self._act("Patterns", "alert", self.open_anomalies_tab,
                              None, "Call-volume spikes and financial outliers",
                              palette_group="Forensics"))

        group = forensics.group("Media evidence")
        group.large(self._act("Call transcripts", "ask", self.open_transcripts_tab,
                              None, "Transcribe and translate intercepted call recordings",
                              palette_group="Forensics"))
        group.small(self._act("Compare faces", "merge", self.open_face_compare_dialog,
                              None, "Score two photos for a likely face match",
                              palette_group="Forensics"))
        group.small(self._act("OSINT console", "search", self.open_osint_tab,
                              None, "Find which platforms an email address is registered on",
                              palette_group="Forensics"))

        group = forensics.group("Path tracing")
        group.small(self._act("Set path source", "path_between", self._set_path_source_from_selection,
                              None, "Mark the selected entity as the start of a path",
                              palette_group="Forensics"))
        group.small(self._act("Trace path to selection", "path_between",
                              self._trace_path_to_selection, None,
                              "Shortest path from the source, reported with its weakest link",
                              palette_group="Forensics"))
        group.small(self._act("Clear traced path", "close", self.clear_path,
                              None, "Remove the path highlight", palette_group="Forensics"))

        group = forensics.group("Exploration")
        group.small(self._act("Explore from selection", "expand_node",
                              self._explore_from_selection, None,
                              "Show only the selected entity and its neighbourhood",
                              palette_group="Forensics"))
        group.small(self._act("Show whole network", "zoom_fit", self.clear_explore,
                              None, "Stop exploring a subset", palette_group="Forensics"))
        group.small(self._act("Identity resolution", "merge", self.open_resolution_tab,
                              None, "Fellegi-Sunter record-linkage review queue",
                              palette_group="Forensics"))

        # ------------------------------------------------------------ View
        view = self.ribbon.page("View")

        group = view.group("Zoom")
        group.large(self._act("Fit network", "zoom_fit", self._fit_canvas,
                              "Ctrl+0", "Fit the whole network in the canvas", palette_group="View"))
        group.small(self._act("Zoom in", "zoom_in", lambda: self._zoom_canvas(1.2),
                              "Ctrl+=", "Zoom the canvas in", palette_group="View"))
        group.small(self._act("Zoom out", "zoom_out", lambda: self._zoom_canvas(1 / 1.2),
                              "Ctrl+-", "Zoom the canvas out", palette_group="View"))
        group.small(self._act("Zoom to selection", "zoom_actual", self._zoom_to_selection,
                              None, "Fill the canvas with what is selected", palette_group="View"))

        group = view.group("Panels")
        self.panel_actions = {}
        for label, glyph, attr in (
            ("Entity inspector", "panel_right", "_profile_dock"),
            ("Entities", "panel_bottom", "_entity_list_dock"),
            ("Analysis log", "ledger", "_analysis_log_dock"),
        ):
            action = self._act(label, glyph, None, None,
                               f"Show or hide the {label} panel", checkable=True,
                               palette_group="Panels")
            action.setChecked(True)
            action.toggled.connect(lambda shown, a=attr: self._toggle_dock(a, shown))
            self.panel_actions[attr] = action
            group.small(action)

        group = view.group("Appearance")
        self.theme_action.setIcon(icons.icon("theme"))
        self._commands.append(("Light theme", "Appearance", self.theme_action))
        group.small(self.theme_action)
        group.small(self._act("Reset panel layout", "grid", self._reset_panel_layout,
                              None, "Put every panel back where it started",
                              palette_group="Appearance"))
        group.small(self._act("Print current view", "print", self._print_current_tab,
                              "Ctrl+P", "Send the active tab to a printer", palette_group="Appearance"))

        # A search box on the tab strip, the way every ribbon app has one.
        self.ribbon_search = QLineEdit()
        self.ribbon_search.setObjectName("RibbonSearch")
        # The placeholder has to fit the box it sits in: "Search commands
        # (Ctrl+K)" measured 252px against a 178px field, so the shortcut it
        # was advertising was itself cut off. The shortcut lives on the tooltip
        # and on the Find group's own button instead.
        #
        # 192, not 178: the shortened placeholder is 159px of glyphs and the
        # stylesheet's 9px padding either side plus the 1px border leaves only
        # 158px usable at 178, so it clipped by a single pixel, which reads as a
        # rendering fault rather than a field that is too small. 192 leaves
        # 13px of headroom, which is what keeps it safe against a font
        # substitution; the tab strip has the room at the 1380px minimum.
        self.ribbon_search.setPlaceholderText("Search commands")
        self.ribbon_search.setToolTip("Search every command in the app  (Ctrl+K)")
        self.ribbon_search.setFixedWidth(192)
        self.ribbon_search.installEventFilter(self)
        self.ribbon.add_corner_widget(self.ribbon_search)

        holder = QToolBar("Ribbon")
        holder.setMovable(False)
        holder.setFloatable(False)
        holder.setContentsMargins(0, 0, 0, 0)
        holder.addWidget(self.ribbon)
        holder.setObjectName("RibbonHolder")
        self.addToolBar(holder)

    # ------------------------------------------------------------------
    # Command dispatch
    # ------------------------------------------------------------------

    @staticmethod
    def _command_key(label):
        """Normalised command label, for spotting the same command twice.

        A menu says "Network Disruption..." where the ribbon says "Disruption
        analysis"; both run the same handler. Folding case, the trailing
        ellipsis, the mnemonic ampersand and the generic nouns that only one
        of the two spellings carries is enough to collapse them.
        """
        text = label.replace("&", "").strip().rstrip(".").lower()
        for filler in (" analysis", " analyses", "network ", " entity",
                       " identities", " case", " person", " links"):
            text = text.replace(filler, " ")
        return " ".join(text.split())

    def _register_menu_commands(self):
        """Fold anything that only exists on a menu into the palette too.

        The palette is only useful if it is both complete and clean: a command
        it cannot find is worse than no palette, and so is a result list with
        the same command in it three times under three spellings. Walking the
        menus catches what `_act` did not build; the key check drops the rest.
        """
        known = {action for _, _, action in self._commands}
        seen = {self._command_key(label) for label, _, _ in self._commands}
        for menu in self._menu_bar.findChildren(QMenu):
            title = menu.title().replace("&", "") or "Menu"
            for action in menu.actions():
                if action.isSeparator() or action.menu() is not None:
                    continue
                if action in known or not action.text():
                    continue
                label = action.text().replace("&", "")
                key = self._command_key(label)
                if key in seen:
                    continue
                # A menu action built before the ribbon existed has no glyph,
                # and an iconless row in a list of icons reads as broken.
                if action.icon().isNull():
                    action.setIcon(icons.icon("chevron_right"))
                self._commands.append((label, title, action))
                known.add(action)
                seen.add(key)

    def open_command_palette(self):
        CommandPalette.open_for(self, self._commands)

    def eventFilter(self, obj, event):
        # The ribbon's search box is a doorway to the palette rather than a
        # second search implementation: one fuzzy matcher, one result list.
        if obj is getattr(self, "ribbon_search", None) and event.type() == event.FocusIn:
            self.open_command_palette()
            self.ribbon_search.clearFocus()
            return True
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------
    # Canvas commands: these operate on the graph tab from the ribbon
    # ------------------------------------------------------------------

    def focus_graph_tab(self):
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index) == "Network Graph":
                self.tabs.setCurrentIndex(index)
                return

    def _selected_entity(self):
        """The one entity the ribbon's per-entity commands act on.

        Falls back to whatever the inspector is showing, so these commands
        still work when the analyst picked a name from a table rather than
        from the canvas.
        """
        selected = self._selected_names() if hasattr(self, "_selected_names") else set()
        if len(selected) == 1:
            return next(iter(selected))
        if selected:
            return sorted(selected)[0]
        return self._current_profile_name

    def _require_entity(self, verb):
        name = self._selected_entity()
        if not name:
            self.statusBar().showMessage(
                f"Select an entity on the canvas first, then {verb}.", 5000)
        return name

    def _explore_from_selection(self):
        name = self._require_entity("explore from it")
        if name:
            self.focus_graph_tab()
            self.explore_from(name)

    def _set_path_source_from_selection(self):
        name = self._require_entity("set it as the path source")
        if name:
            self.set_path_source(name)

    def _trace_path_to_selection(self):
        name = self._require_entity("trace a path to it")
        if name:
            self.focus_graph_tab()
            self.trace_path_to(name)

    def _set_photo_for_selection(self):
        name = self._require_entity("attach a photo")
        if name:
            self.set_person_photo(name)

    def _fit_canvas(self):
        self.focus_graph_tab()
        if hasattr(self, "graph_view"):
            self.graph_view.fit_to_contents()

    def _zoom_canvas(self, factor):
        if hasattr(self, "graph_view"):
            self.graph_view.zoom_by(factor)

    def _zoom_to_selection(self):
        self.focus_graph_tab()
        if hasattr(self, "graph_view"):
            self.graph_view.fit_to_selection()

    # ------------------------------------------------------------------
    # Panels
    # ------------------------------------------------------------------

    def _toggle_dock(self, attr, shown):
        dock = getattr(self, attr, None)
        if dock is not None:
            dock.setVisible(shown)

    def _reset_panel_layout(self):
        """Put every dock back where it started.

        Worth having because docks are movable and floatable, and a panel
        dragged off somewhere unhelpful is otherwise permanent; the app has
        no other route back to the default arrangement.
        """
        for dock, area in (
            (self._profile_dock, Qt.RightDockWidgetArea),
            (self._entity_list_dock, Qt.BottomDockWidgetArea),
            (self._analysis_log_dock, Qt.BottomDockWidgetArea),
        ):
            dock.setFloating(False)
            dock.setVisible(True)
            self.addDockWidget(area, dock)
        self.tabifyDockWidget(self._entity_list_dock, self._analysis_log_dock)
        self._entity_list_dock.raise_()
        self.resizeDocks([self._entity_list_dock], [150], Qt.Vertical)
        self.resizeDocks([self._profile_dock], [320], Qt.Horizontal)
        for action in self.panel_actions.values():
            action.setChecked(True)

    def _print_current_tab(self):
        widget = self.tabs.currentWidget()
        if widget is not None:
            self._print_widget(widget)

    # ------------------------------------------------------------------
    # Activity log
    # ------------------------------------------------------------------

    def log_activity(self, step, detail):
        """Append an analyst action to the Analysis Log.

        The log already reports what the engine derived on every rebuild; this
        puts what the *analyst* did on the same timeline, which is the first
        half of an audit trail. It stays in memory only: it describes a
        session, and derived state never goes back into cases.json.
        """
        if not hasattr(self, "analysis_log_table"):
            return
        self.engine.run_log.append((step, detail))
        self._refresh_analysis_log()

    def _build_sidebar(self):
        tree = QTreeWidget()
        tree.setHeaderLabel("CASES")
        tree.setColumnCount(1)
        tree.itemClicked.connect(self.on_case_selected)
        tree.setIndentation(14)
        tree.setContextMenuPolicy(Qt.CustomContextMenu)
        tree.customContextMenuRequested.connect(self._on_sidebar_context_menu)
        self.sidebar_tree = tree
        self._populate_sidebar_tree()
        return tree

    def _build_ontology_panel(self):
        """Every entity the engine derived, grouped by type.

        **This panel is read-only and derived, and that is the whole point.**
        A palette you can drag new typed entities out of was considered and
        dropped, because entity IDs come from the name alone (see
        `core/entity.py`). Hand-creating a typed entity is therefore a silent
        route to two people becoming one, or one becoming two, in
        `cases.json`. This reads the graph the engine already built and writes
        nothing at all, so it cannot corrupt the case file under any sequence
        of clicks; it is a navigator, not an editor.

        What it buys is the thing the reference tools' left palette buys: the
        ontology is visible. You can see at a glance that the network is nine
        people and one company rather than having to infer it from the canvas.
        """
        tree = QTreeWidget()
        tree.setHeaderLabel("ENTITIES BY TYPE")
        tree.setColumnCount(1)
        tree.setIndentation(14)
        tree.setRootIsDecorated(True)
        tree.itemClicked.connect(self._on_ontology_clicked)
        self.ontology_tree = tree
        self._populate_ontology_panel()
        return tree

    def _populate_ontology_panel(self):
        """(Re)builds the type tree. Expansion state survives, as in the case
        navigator. Runs on every data change."""
        tree = getattr(self, "ontology_tree", None)
        if tree is None:
            return
        opened = {tree.topLevelItem(i).data(0, Qt.UserRole + 1)
                  for i in range(tree.topLevelItemCount())
                  if tree.topLevelItem(i).isExpanded()}
        scroll = tree.verticalScrollBar().value()
        tree.clear()
        if self.graph is None:
            return

        by_type = {}
        for name in self.graph.nodes():
            node_type = self.graph.nodes[name].get("node_type", "person")
            by_type.setdefault(node_type, []).append(name)

        analysis = self._network_analysis or {}
        for node_type in sorted(by_type):
            names = sorted(by_type[node_type])
            header = QTreeWidgetItem(tree, [f"{node_type.capitalize()}  ({len(names)})"])
            header.setIcon(0, icons.entity_icon(node_type))
            header.setData(0, Qt.UserRole + 1, node_type)
            header.setFirstColumnSpanned(True)
            for name in names:
                row = QTreeWidgetItem(header, [name])
                row.setIcon(0, icons.entity_icon(node_type))
                row.setData(0, Qt.UserRole, name)
                role = (analysis.get(name) or {}).get("role")
                degree = self.graph.degree(name)
                row.setToolTip(0, f"{name}\n{role or 'Unclassified'} · {degree} links")
            # Default open: with one or two types the collapsed form would hide
            # every entity and leave a panel showing two rows.
            header.setExpanded(node_type in opened or not opened)
        tree.verticalScrollBar().setValue(scroll)

    def _on_ontology_clicked(self, item, _column):
        """Selecting an entity here focuses it everywhere else."""
        name = item.data(0, Qt.UserRole)
        if not name:
            return
        self._populate_profile(name)
        if hasattr(self, "_set_selection") and getattr(self, "_node_items", None):
            self._set_selection({name})

    def _populate_sidebar_tree(self):
        """(Re)builds the case tree from self.cases. Safe to call again
        after a case is added or edited. Clears and refills rather than
        appending.

        Cases start **collapsed**. Expanding everything turned four cases into
        roughly thirty rows of police stations, sections and names, so the
        navigator opened already scrolling and the FIR list, the thing it
        exists to navigate, did not fit on screen. Only "All Cases" is opened,
        which shows every FIR and nothing else.

        Whatever the analyst opened is then restored, because this runs again
        after every data change and an unconditional collapse would shut the
        case they were reading each time they edited it."""
        tree = self.sidebar_tree
        expanded = self._expanded_firs()
        scroll = tree.verticalScrollBar().value()
        tree.clear()

        root = QTreeWidgetItem(tree, ["All Cases"])
        root.setIcon(0, icons.icon("grid", P.TEXT_FAINT, 14))
        for case in self.cases:
            case_item = QTreeWidgetItem(root, [f"FIR {case['fir_number']} · {case['year']}"])
            case_item.setData(0, Qt.UserRole, case["fir_number"])
            case_item.setIcon(0, icons.icon("case_open", P.SUBTEXT, 14))
            # Every row carries the glyph for what it is. A tree of bare text
            # is one of the plainer "unfinished" tells, and the reference tools
            # are icon-dense in their content panels, not only on the toolbar.
            station = QTreeWidgetItem(case_item, [f"PS: {case['police_station']}"])
            station.setIcon(0, icons.icon("station", P.TEXT_FAINT, 14))
            sections = QTreeWidgetItem(
                case_item, [f"Sections: {', '.join(case['sections_of_law'])}"])
            sections.setIcon(0, icons.icon("tag", P.TEXT_FAINT, 14))
            accused_root = QTreeWidgetItem(case_item, ["Accused"])
            accused_root.setIcon(0, icons.icon("people", P.TEXT_FAINT, 14))
            for acc in case["accused"]:
                child = QTreeWidgetItem(accused_root, [acc["name"]])
                child.setIcon(0, icons.entity_icon("person"))
            if case.get("victims"):
                victim_root = QTreeWidgetItem(case_item, ["Victims"])
                victim_root.setIcon(0, icons.icon("people", P.TEXT_FAINT, 14))
                for vic in case["victims"]:
                    child = QTreeWidgetItem(victim_root, [vic["name"]])
                    child.setIcon(0, icons.entity_icon("person"))
            if case["fir_number"] in expanded:
                case_item.setExpanded(True)
                for index in range(case_item.childCount()):
                    case_item.child(index).setExpanded(True)

        root.setExpanded(True)
        tree.verticalScrollBar().setValue(scroll)

    def _expanded_firs(self):
        """Which FIRs are currently open, so a rebuild can put them back."""
        tree = getattr(self, "sidebar_tree", None)
        if tree is None or tree.topLevelItemCount() == 0:
            return set()
        root = tree.topLevelItem(0)
        return {root.child(i).data(0, Qt.UserRole)
                for i in range(root.childCount())
                if root.child(i).isExpanded()}

    def _on_sidebar_context_menu(self, pos):
        item = self.sidebar_tree.itemAt(pos)
        if item is None:
            return
        # walk up to the case-level item if a child row (PS/Sections/etc) was clicked
        node = item
        fir = node.data(0, Qt.UserRole)
        while fir is None and node.parent() is not None:
            node = node.parent()
            fir = node.data(0, Qt.UserRole)
        if fir is None:
            return
        case = next((c for c in self.cases if c["fir_number"] == fir), None)
        if case is None:
            return
        menu = QMenu(self)
        menu.addAction("Edit Case...", lambda: self.open_edit_case_dialog(case))
        menu.exec_(self.sidebar_tree.viewport().mapToGlobal(pos))

    def _build_central_area(self):
        splitter = QSplitter(Qt.Horizontal)

        # Two navigators sharing one panel: the case file, and the derived
        # entity ontology. Tabbed rather than stacked so neither costs the
        # other any height, the same arrangement the reference tools use for
        # their palette and run views.
        navigator = QTabWidget()
        navigator.setObjectName("Navigator")
        navigator.setDocumentMode(True)
        navigator.addTab(self._build_sidebar(), "Cases")
        navigator.addTab(self._build_ontology_panel(), "Entities")
        navigator.setMinimumWidth(252)
        navigator.setMaximumWidth(380)
        self.navigator = navigator
        splitter.addWidget(navigator)

        self.tabs = MainTabs()
        self.tabs.setObjectName("MainTabs")
        self.tabs.setTabsClosable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self._on_tab_close_requested)
        self._add_case_detail_tab()
        self._add_graph_tab()
        splitter.addWidget(self.tabs)
        splitter.setSizes([292, 1188])

        self.setCentralWidget(splitter)

    def _build_entity_list_dock(self):
        """The entity list moves out of the centre and into a bottom dock,
        tabbed with the Analysis Log.

        It used to be bolted permanently under the tab area, costing a fixed
        ~200px of height on every screen including the canvas, where it is
        redundant since the graph shows the same entities, and it duplicates
        the Find Entity tab besides. Sharing one bottom slot with the log is
        also how the reference tools handle secondary panels: docks that tab
        over each other rather than stack.
        """
        dock = QDockWidget("Entities", self)
        dock.setFeatures(QDockWidget.DockWidgetMovable
                         | QDockWidget.DockWidgetFloatable
                         | QDockWidget.DockWidgetClosable)

        self.results_table = QTableWidget()
        self.results_table.setColumnCount(3)
        self.results_table.setHorizontalHeaderLabels(["Entity", "Type", "Linked Case(s)"])
        apply_table_density(self.results_table)
        apply_single_line_cells(self.results_table)
        # A name and a type are short; the case list is what runs long.
        apply_column_weights(self.results_table, [40, 20, 40])
        self._populate_results_table()
        self.results_table.cellClicked.connect(self.on_entity_row_clicked)
        self.results_table.cellDoubleClicked.connect(self.on_entity_row_double_clicked)
        dock.setWidget(self.results_table)

        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        dress_dock(dock, "grid")
        self._entity_list_dock = dock

    def _add_case_detail_tab(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 8, 16, 16)

        header_row = QHBoxLayout()
        header_col = QVBoxLayout()
        header = QLabel("Case Detail")
        header.setObjectName("SectionHeader")
        header_col.addWidget(header)
        sub = QLabel("Structured fields extracted from the selected FIR")
        sub.setObjectName("SubHeader")
        header_col.addWidget(sub)
        header_row.addLayout(header_col)
        header_row.addStretch()

        self.edit_case_btn = QPushButton("Edit Case")
        self.edit_case_btn.setObjectName("Primary")
        self.edit_case_btn.setEnabled(False)
        self.edit_case_btn.setCursor(Qt.PointingHandCursor)
        self.edit_case_btn.clicked.connect(self._edit_current_case)
        header_row.addWidget(self.edit_case_btn, alignment=Qt.AlignTop)

        self.view_source_btn = QPushButton("View Source Document")
        self.view_source_btn.setEnabled(False)
        self.view_source_btn.setCursor(Qt.PointingHandCursor)
        self.view_source_btn.clicked.connect(self._view_current_case_source)
        header_row.addWidget(self.view_source_btn, alignment=Qt.AlignTop)
        layout.addLayout(header_row)

        self.case_detail_table = QTableWidget()
        self.case_detail_table.setColumnCount(2)
        self.case_detail_table.setHorizontalHeaderLabels(["Field", "Value"])
        self.case_detail_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.case_detail_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        apply_table_density(self.case_detail_table)
        # Sized to its ten rows rather than stretched: a Field/Value table
        # stretched to fill the tab left roughly 400px of dead space under it,
        # which was the largest single element in the window and said nothing.
        self.case_detail_table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        layout.addWidget(self.case_detail_table)

        people_label = QLabel("People named in this case")
        people_label.setObjectName("SectionLabel")
        layout.addWidget(people_label)

        self.case_people_table = QTableWidget()
        self.case_people_table.setColumnCount(5)
        self.case_people_table.setHorizontalHeaderLabels(
            ["Name", "Role in case", "Network role", "Links", "Other FIRs"])
        self.case_people_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.case_people_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.case_people_table.setEditTriggers(QTableWidget.NoEditTriggers)
        apply_table_density(self.case_people_table)
        self.case_people_table.cellClicked.connect(self._on_case_person_clicked)
        layout.addWidget(self.case_people_table, 1)

        self.tabs.addTab(panel, "Case Detail")

    def _on_tab_close_requested(self, index):
        widget = self.tabs.widget(index)
        # if this was a full-profile tab, drop it from the tracking dict too
        for name, w in list(self.person_tabs.items()):
            if w is widget:
                del self.person_tabs[name]
                break
        if widget is self._find_entity_tab:
            self._find_entity_tab = None
        self.tabs.removeTab(index)

    def _build_profile_dock(self):
        """Right-hand dock: a compact identity header over a property grid.

        This was a 132x170 dashed photo frame, almost always empty because
        photos are almost never on file, sitting above a paragraph of bold
        label/value prose that wrapped badly in a narrow dock. It occupied the
        most valuable panel in the window and said very little.

        Every reference tool this was measured against (Maltego's Property
        View, Workbench's Properties panel) answers this the same way: a dense
        two-column grid of real metadata. Everything in it here is already
        derived on each rebuild; the grid only reads.
        """
        dock = QDockWidget("Entity Inspector", self)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        dock.setMinimumWidth(268)

        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setObjectName("Toolstrip")
        head_row = QHBoxLayout(header)
        head_row.setContentsMargins(10, 8, 10, 8)
        head_row.setSpacing(9)

        # A thumbnail, not a portrait frame: enough to recognise a face, small
        # enough that an empty one costs nothing.
        self.profile_image = QLabel()
        self.profile_image.setFixedSize(PROFILE_PHOTO_W, PROFILE_PHOTO_H)
        self.profile_image.setAlignment(Qt.AlignCenter)
        self.profile_image.setObjectName("PhotoFrame")
        head_row.addWidget(self.profile_image, alignment=Qt.AlignTop)

        head_col = QVBoxLayout()
        head_col.setSpacing(2)
        self.profile_name = QLabel("No entity selected")
        self.profile_name.setWordWrap(True)
        self.profile_name.setObjectName("ProfileName")
        head_col.addWidget(self.profile_name)

        self.profile_role = QLabel("Click a card on the canvas, or a row below.")
        self.profile_role.setWordWrap(True)
        self.profile_role.setObjectName("ProfileRole")
        head_col.addWidget(self.profile_role)

        button_row = QHBoxLayout()
        button_row.setSpacing(5)
        self.profile_photo_btn = QPushButton("Set photo")
        self.profile_photo_btn.setEnabled(False)
        self.profile_photo_btn.setCursor(Qt.PointingHandCursor)
        self.profile_photo_btn.clicked.connect(
            lambda: self.set_person_photo(self._current_profile_name))
        button_row.addWidget(self.profile_photo_btn)

        self.profile_open_btn = QPushButton("Full profile")
        self.profile_open_btn.setEnabled(False)
        self.profile_open_btn.setObjectName("Primary")
        self.profile_open_btn.setCursor(Qt.PointingHandCursor)
        self.profile_open_btn.clicked.connect(self._open_current_profile)
        button_row.addWidget(self.profile_open_btn)
        button_row.addStretch(1)
        head_col.addLayout(button_row)
        head_row.addLayout(head_col, 1)
        layout.addWidget(header)

        self.profile_table = QTableWidget()
        self.profile_table.setColumnCount(2)
        self.profile_table.setHorizontalHeaderLabels(["Property", "Value"])
        self.profile_table.verticalHeader().setVisible(False)
        self.profile_table.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        # Not Fixed like the other tables: a wrapped value ("120B IPC, 323,
        # 379, 380, 411 IPC, 506") genuinely needs two or three lines, and
        # this is the one grid where clipping loses information.
        self.profile_table.verticalHeader().setMinimumSectionSize(ROW_HEIGHT)
        self.profile_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.profile_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.profile_table.setWordWrap(True)
        self.profile_table.setAlternatingRowColors(True)
        self.profile_table.setShowGrid(False)
        self.profile_table.horizontalHeader().setHighlightSections(False)
        # Interactive with a cap, not ResizeToContents: the longest label here
        # is "Corroborated links", and letting it set the column width left so
        # little for the value column that the entity's own name came out as
        # "Rakesh ...". The label column is the one that can afford to wrap.
        self.profile_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.profile_table.horizontalHeader().resizeSection(0, 152)
        self.profile_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        layout.addWidget(self.profile_table, 1)

        dock.setWidget(panel)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        dress_dock(dock, "fingerprint")
        # The panel toggle and Reset panel layout both find the dock by this
        # name. It was never set, so the toggle did nothing and the reset
        # raised inside a slot, which PyQt turns into an abort.
        self._profile_dock = dock
        self.resizeDocks([dock], [372], Qt.Horizontal)
        # 360, not 320: the property grid's label column is wide enough
        # ("Sections invoked", "Corroborated links") that at 320 the value
        # column elided the entity's own name to "Rakesh ...".
        self.resizeDocks([dock], [360], Qt.Horizontal)
        self._populate_profile_table(None)

    # -- the property grid ---------------------------------------------------

    def _profile_rows(self, name):
        """Rows for the inspector grid: ("section", title) or
        ("row", label, value, mono). Built in `core.subject` so the grid and
        the printed dossier cannot disagree about a subject's facts."""
        return subject_facts.profile_rows(
            name,
            engine=self.engine,
            graph=self.graph,
            network_analysis=self._network_analysis,
            details=self._get_person_details(name),
        )

    def _populate_profile_table(self, name):
        table = self.profile_table
        table.clearSpans()
        if not name:
            table.setRowCount(0)
            return

        rows = self._profile_rows(name)
        mono = mono_font()
        table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            if row[0] == "section":
                item = QTableWidgetItem(row[1].upper())
                item.setForeground(QColor(P.SUBTEXT))
                font = item.font()
                font.setBold(True)
                font.setPointSizeF(7.5)
                item.setFont(font)
                item.setBackground(QColor(P.CHROME))
                table.setItem(index, 0, item)
                table.setItem(index, 1, QTableWidgetItem(""))
                table.setSpan(index, 0, 1, 2)
                continue

            label = QTableWidgetItem(row[1])
            label.setForeground(QColor(P.SUBTEXT))
            table.setItem(index, 0, label)
            value = QTableWidgetItem(row[2])
            if row[3]:
                value.setFont(mono)
            value.setToolTip(row[2])
            table.setItem(index, 1, value)
        table.resizeRowsToContents()

    def on_entity_row_clicked(self, row, column):
        name = self.results_table.item(row, 0).text()
        self._populate_profile(name)

    def on_entity_row_double_clicked(self, row, column):
        name = self.results_table.item(row, 0).text()
        self._populate_profile(name)
        self.open_person_tab(name)

    def _open_current_profile(self):
        if self._current_profile_name:
            self.open_person_tab(self._current_profile_name)

    def open_person_tab(self, name):
        """Open (or focus, if already open) a dedicated, printable full-
        profile tab for `name`, separate from the sidebar Person
        Profile dock, which stays as the quick-glance version."""
        existing = self.person_tabs.get(name)
        if existing is not None and self.tabs.indexOf(existing) != -1:
            self.tabs.setCurrentWidget(existing)
            return

        widget = self._build_person_detail_widget(name)
        index = self.tabs.addTab(widget, name)
        self.person_tabs[name] = widget
        self.tabs.setCurrentIndex(index)

    def _print_widget(self, page):
        """Renders the printable page widget (photo block + all sections)
        straight to the printer/PDF, at its full content size regardless
        of how much of it is currently scrolled into view."""
        printer = QPrinter(QPrinter.HighResolution)
        dialog = QPrintDialog(printer, self)
        if dialog.exec_() != QDialog.Accepted:
            return

        page.adjustSize()
        painter = QPainter(printer)
        target = painter.viewport()
        size = page.size()
        size.scale(target.size(), Qt.KeepAspectRatio)
        painter.setViewport(target.x(), target.y(), size.width(), size.height())
        painter.setWindow(page.rect())
        page.render(painter)
        painter.end()

    def _get_person_details(self, name):
        """Case-file facts plus network position for `name`. See
        `core.subject.person_details`.

        The body moved out because it carried **the risk rule**, which is a
        domain decision and not a property of this window. It is now
        `core.subject.risk_level()`, where it can be read, tested and changed
        in one place.
        """
        return subject_facts.person_details(
            name,
            entity_info=self.entity_info,
            cases=self.cases,
            person_details_extra=self.person_details_extra,
            graph=self.graph,
            network_analysis=self._network_analysis,
        )

    def _photo_abspath(self, name):
        """Absolute path to name's stored photo, or None if they don't
        have one on file (or the file's gone missing from disk)."""
        rel = self.photos.get(name)
        if not rel:
            return None
        path = os.path.join(DATA_DIR, rel)
        return path if os.path.exists(path) else None

    def _apply_photo_to_label(self, label, name, w, h):
        """Fills a fixed-size QLabel with name's photo (cropped to fill), or a
        placeholder when they don't have one.

        The placeholder has to suit whichever surface it lands on. A label
        named PaperPhotoFrame sits on a printable page and must stay light with
        dark text; anything else is app chrome and follows the theme. The frame
        in the inspector is only 56px wide, which cannot hold "No photo on
        file", which showed as a clipped "o phot on file", so small frames get
        the person's initials instead.
        """
        photo_path = self._photo_abspath(name)
        if photo_path:
            pix = QPixmap(photo_path)
            if not pix.isNull():
                label.setPixmap(pix.scaled(w, h, Qt.KeepAspectRatioByExpanding,
                                           Qt.SmoothTransformation))
                label.setText("")
                label.setStyleSheet("border-radius: 3px;")
                return

        label.setPixmap(QPixmap())
        label.setText(initials(name) if w < 90 else "No photo\non file")
        if label.objectName() == "PaperPhotoFrame":
            label.setStyleSheet(
                f"background-color: #f1f2f6; border: 1px dashed #c9cdd6; "
                f"border-radius: 3px; color: {PAPER_MUTED}; font-size: 9pt;")
        else:
            label.setStyleSheet(
                f"background-color: {P.PANEL_BG}; border: 1px dashed {P.BORDER}; "
                f"border-radius: 3px; color: {P.TEXT_FAINT}; "
                f"font-size: {'11pt' if w < 90 else '9pt'}; font-weight: 600;")

    def set_person_photo(self, name):
        """Prompts for an image file, copies it into data/photos/, and
        records it in photos.json against this person's name. Refreshes
        every view currently showing them (dock, full profile tab, graph
        block)."""
        if not name:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, f"Set Photo — {name}", "",
            "Images (*.png *.jpg *.jpeg *.webp)"
        )
        if not path:
            return

        os.makedirs(PHOTOS_DIR, exist_ok=True)
        ext = os.path.splitext(path)[1].lower() or ".jpg"
        dest_path = os.path.join(PHOTOS_DIR, f"{_slugify(name)}{ext}")
        try:
            shutil.copy2(path, dest_path)
        except OSError as e:
            QMessageBox.critical(self, "Set Photo", f"Could not save that photo:\n\n{e}")
            return

        self.photos[name] = os.path.join("photos", os.path.basename(dest_path))
        save_photos(self.photos)

        if self._current_profile_name == name:
            self._populate_profile(name)

        tab = self.person_tabs.get(name)
        if tab is not None and self.tabs.indexOf(tab) != -1:
            idx = self.tabs.indexOf(tab)
            new_widget = self._build_person_detail_widget(name)
            self.tabs.removeTab(idx)
            self.tabs.insertTab(idx, new_widget, name)
            self.tabs.setCurrentIndex(idx)
            self.person_tabs[name] = new_widget

        if self.graph is not None and name in self.graph:
            self.refresh_graph_view()

        self.statusBar().showMessage(f"Photo saved for {name}.", 4000)

    def _populate_profile(self, name):
        """Fill the Entity Inspector for `name`. Shared by the results table
        (row click) and the graph canvas (card click)."""
        self._current_profile_name = name
        self.profile_name.setText(name)
        self.profile_open_btn.setEnabled(True)
        self.profile_photo_btn.setEnabled(True)
        self._apply_photo_to_label(self.profile_image, name, PROFILE_PHOTO_W, PROFILE_PHOTO_H)

        details = self._get_person_details(name)
        role = (self._network_analysis or {}).get(name, {}).get("role")
        bits = [" / ".join(details["roles"])]
        if role:
            bits.append(role)
        bits.append(f"{details['degree']} link{'s' if details['degree'] != 1 else ''}")
        self.profile_role.setText("  ·  ".join(bits))

        self._populate_profile_table(name)

    def _apply_theme(self):
        app = QApplication.instance()
        if app is not None:
            app.setPalette(qt_palette())
        self.setStyleSheet(build_stylesheet())
        # Icons are rasterised in a fixed colour and cached, so a theme switch
        # has to drop the cache or every glyph keeps the old theme's ink.
        icons.clear_cache()
        if hasattr(self, "title_bar"):
            self.title_bar.refresh_theme()
        # Harmless on the frameless shell, and the one thing that still makes
        # the taskbar/thumbnail preview match in both themes.
        apply_window_chrome(self, dark=P.NAME == "dark")

    def _on_theme_toggled(self, light):
        """Swaps the palette and re-applies the global sheet.

        Chrome follows immediately because it is styled by object name in
        build_stylesheet(). The canvas has to be rebuilt by hand: node and edge
        colours are read inside paint(), but the view's own background brush
        and the legend's colour samples were baked in when they were created.
        """
        set_theme("light" if light else "dark")
        self._apply_theme()
        if getattr(self, "graph_view", None) is not None:
            self.graph_view.setBackgroundBrush(QColor(P.CANVAS_BG))
            self.refresh_graph_view()
        self.refresh_intelligence_tabs()
        self.statusBar().showMessage(
            f"Switched to the {'light' if light else 'dark'} theme.", 4000)

    def _build_analysis_log_dock(self):
        """A run log of what the last derivation actually found.

        The engine already runs resolution, roles, key-player, link prediction,
        co-location, crime linkage and the timeline on every rebuild, then threw
        away the fact that it had. Surfacing it does two things: it makes the
        derivation pipeline visible instead of implied, and it reports nil
        results honestly: "no case pairs above threshold (sections disjoint)"
        is the correct output for crime linkage on this sample data, and saying
        so is better than looking like nothing ran.
        """
        dock = QDockWidget("Analysis Log", self)
        dock.setFeatures(QDockWidget.DockWidgetMovable
                         | QDockWidget.DockWidgetFloatable
                         | QDockWidget.DockWidgetClosable)
        dock.setMinimumHeight(84)

        self.analysis_log_table = QTableWidget()
        self.analysis_log_table.setColumnCount(2)
        self.analysis_log_table.setHorizontalHeaderLabels(["Step", "Result"])
        self.analysis_log_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.analysis_log_table.setEditTriggers(QTableWidget.NoEditTriggers)
        apply_table_density(self.analysis_log_table)
        # A log line runs long ("no case pairs above threshold (sections
        # disjoint)"), and in a fixed-height row Qt clipped it through the
        # middle of the glyphs rather than eliding. One line, ellipsis, tooltip.
        apply_single_line_cells(self.analysis_log_table)
        apply_column_weights(self.analysis_log_table, [26, 74])
        dock.setWidget(self.analysis_log_table)

        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        dress_dock(dock, "ledger")
        self._analysis_log_dock = dock
        self._refresh_analysis_log()
        # Qt gives a new bottom dock a third of the window by default, which
        # squeezed both the canvas and the entity list. It wants four rows.
        self.resizeDocks([dock], [150], Qt.Vertical)

    def _refresh_analysis_log(self):
        table = getattr(self, "analysis_log_table", None)
        if table is None:
            return
        entries = getattr(self.engine, "run_log", []) or []
        table.setRowCount(len(entries))
        for row, (step, result) in enumerate(entries):
            step_item = QTableWidgetItem(step)
            step_item.setForeground(QColor(P.SUBTEXT))
            table.setItem(row, 0, step_item)
            result_item = QTableWidgetItem(result)
            result_item.setToolTip(result)
            table.setItem(row, 1, result_item)
        add_cell_tooltips(table)

    def _build_status_bar(self):
        """Permanent state on the right, transient messages on the left.

        Everything here used to be one showMessage() that expired after a few
        seconds and left an empty strip. The graph's filter state was the worst
        casualty: which FIRs are selected and what the confidence floor is lived
        only in controls on the Graph tab, so switching tabs made it invisible.
        Segments go in as permanent widgets so showMessage() keeps the left half
        to itself and cannot paint over them.
        """
        bar = QStatusBar()
        bar.setSizeGripEnabled(False)
        self._status_segments = {}
        for key in ("people", "links", "cases", "confidence", "ai", "review"):
            label = QLabel()
            label.setObjectName("StatusSegAlert" if key == "review" else "StatusSeg")
            bar.addPermanentWidget(label)
            self._status_segments[key] = label
        self._status_segments["review"].setObjectName("StatusSegLast")
        self.setStatusBar(bar)
        self._refresh_status_bar()

    def _refresh_status_bar(self):
        segments = getattr(self, "_status_segments", None)
        if not segments:
            return

        nodes = self.graph.number_of_nodes() if self.graph is not None else 0
        edges = self.graph.number_of_edges() if self.graph is not None else 0
        segments["people"].setText(f"{nodes} entities")
        segments["links"].setText(f"{edges} links")

        segments["cases"].setText(caserefs.case_filter_status(
            self.engine.case_filter, len(self.engine.available_fir_numbers())))

        floor = self.engine.min_confidence
        segments["confidence"].setText("all evidence" if floor <= 0 else f"conf ≥ {floor:.2f}")

        # Which model is behind the AI features, and whether one is reachable at
        # all, is state the analyst is entitled to see without opening a dialog,
        # the same argument as the confidence floor and the case filter.
        ai_segment = segments["ai"]
        ai_segment.setText(ai_providers.status_text())
        ai_segment.setToolTip(
            "Ctrl+Shift+K to change provider, model or key.\n"
            "The key is held for this session only and never written to disk."
        )

        self._refresh_analysis_log()

        pending = len(self.engine.merge_candidates)
        review = self._status_segments["review"]
        review.setText(f"{pending} to review" if pending else "no merges pending")
        review.setObjectName("StatusSegAlert" if pending else "StatusSegLast")
        review.style().unpolish(review)
        review.style().polish(review)

    def _build_entity_info(self):
        """name -> list of (role, FIR or source file). See `core.roster`."""
        return roster.entity_info(self.cases, self.ingested_records)

    def _entity_rows(self):
        """Shared row source (name, type, FIR/source) for the bottom results
        table and the Find Entity tab, so they never drift apart."""
        return roster.entity_rows(self.cases, self.unlinked_people,
                                  self.ingested_records)

    def _populate_results_table(self):
        rows = self._entity_rows()
        mono = mono_font()
        self.results_table.setRowCount(len(rows))
        for r, (name, etype, fir) in enumerate(rows):
            entity_item = QTableWidgetItem(name)
            # Typed by what the graph says the entity IS, not by its role in a
            # case: "Accused" is a role and several types can hold it.
            node_type = "person"
            if self.graph is not None and name in self.graph.nodes:
                node_type = self.graph.nodes[name].get("node_type", "person")
            entity_item.setIcon(icons.entity_icon(node_type))
            self.results_table.setItem(r, 0, entity_item)
            self.results_table.setItem(r, 1, QTableWidgetItem(etype))
            source_item = QTableWidgetItem(fir)
            source_item.setFont(mono)   # FIR numbers and file names are identifiers
            self.results_table.setItem(r, 2, source_item)
        add_cell_tooltips(self.results_table)

    def open_anomalies_tab(self):
        """View > Suspicious Patterns: one tab, four stacked sections:
        recommended actions, frequency spikes, financial outliers (all
        from analysis.py, driven by self.ingested_records), plus
        structural bridges (already computed in
        _compute_network_analysis, just surfaced here instead of only
        living inside individual profile pages). Wrapped in a QScrollArea
        so the PAGE scrolls as one unit. Four tables stacked in a fixed-
        height panel with no outer scroll would each get squeezed to a
        sliver and show one truncated row with their own confusing
        internal scrollbar, which is what happened before this fix."""
        if not HAS_ANALYSIS:
            QMessageBox.warning(
                self, "Suspicious Patterns",
                "Anomaly detection isn't available. Make sure analysis.py "
                "is next to this script, then restart the app."
            )
            return

        if self._anomalies_tab is not None and self.tabs.indexOf(self._anomalies_tab) != -1:
            self.tabs.setCurrentWidget(self._anomalies_tab)
            return

        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 8, 16, 16)
        layout.setSpacing(6)

        header = QLabel("Suspicious Patterns")
        header.setObjectName("SectionHeader")
        layout.addWidget(header)
        sub = QLabel(
            "Frequency spikes and financial outliers are computed from imported "
            "CDR/financial sources (File > Import Data Source). Structural bridges "
            "come from the current network graph."
        )
        sub.setObjectName("SubHeader")
        sub.setWordWrap(True)
        layout.addWidget(sub)

        def section(title_text):
            lab = QLabel(title_text)
            lab.setObjectName("SectionLabel")
            layout.addWidget(lab)

        def make_table(n_cols, headers, on_click):
            table = QTableWidget()
            table.setColumnCount(n_cols)
            table.setHorizontalHeaderLabels(headers)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            table.setSelectionBehavior(QTableWidget.SelectRows)
            table.setWordWrap(True)
            apply_table_density(table)
            # No fixed height here: _size_table_to_contents() sets an exact
            # height once the real row count/content is known, so the table
            # shows fully with no internal scrollbar of its own. An earlier
            # version guessed a fixed band (160-260px); once wrapped text
            # pushed rows past that, tables got their own tiny scrollbar
            # nested inside the page's outer one: two scrollbars fighting,
            # showing a cut-off row with nothing visible above it. Sizing to
            # the actual content avoids that entirely for normal-sized data.
            table.cellClicked.connect(on_click)
            return table

        section("Recommended Actions")
        rec_sub = QLabel(
            "Synthesized from the signals below — each recommendation states the "
            "exact metric behind it. Rule-based heuristics, not a trained model "
            "(see note below)."
        )
        rec_sub.setObjectName("SubHeader")
        rec_sub.setWordWrap(True)
        layout.addWidget(rec_sub)
        self.recommendations_table = make_table(
            4, ["Priority", "Issue", "Why", "Recommended Action"],
            self._on_recommendation_row_clicked
        )
        # One word, a short phrase, and two sentences: an equal split gave
        # "High" the same width as a twelve-word action, which wrapped it to
        # ten lines and made the row 282px tall to hold 124px of text.
        apply_column_weights(self.recommendations_table, [10, 24, 33, 33])
        layout.addWidget(self.recommendations_table)

        section("Frequency Spikes")
        self.spikes_table = make_table(
            5, ["Pair", "Date", "Calls that day", "Baseline avg/day", "Z-score"],
            self._on_spike_row_clicked
        )
        apply_column_weights(self.spikes_table, [34, 15, 17, 20, 14])
        layout.addWidget(self.spikes_table)

        section("Financial Outliers")
        self.outliers_table = make_table(
            5, ["From", "To", "Amount", "Date", "Reason"],
            self._on_outlier_row_clicked
        )
        apply_column_weights(self.outliers_table, [24, 24, 16, 15, 21])
        layout.addWidget(self.outliers_table)

        section("Structural Bridges")
        bridges_sub = QLabel(
            "Entities whose removal would split the network into disconnected "
            "pieces — often worth a closer look."
        )
        bridges_sub.setObjectName("SubHeader")
        bridges_sub.setWordWrap(True)
        layout.addWidget(bridges_sub)
        self.bridges_table = make_table(
            3, ["Entity", "Connections", "Betweenness"], self._on_bridge_row_clicked
        )
        apply_column_weights(self.bridges_table, [52, 24, 24])
        layout.addWidget(self.bridges_table)

        layout.addStretch()
        scroll.setWidget(panel)
        outer_layout.addWidget(scroll)

        self._anomalies_tab = outer
        index = self.tabs.addTab(outer, "Suspicious Patterns")
        self._populate_anomalies_tables()
        self.tabs.setCurrentIndex(index)

    def _populate_anomalies_tables(self):
        recs = self._anomalies.get("recommendations", [])
        self.recommendations_table.setRowCount(len(recs))
        priority_colors = {"High": "#dc2626", "Medium": "#d97706", "Low": "#16a34a"}
        for r, rec in enumerate(recs):
            priority_item = QTableWidgetItem(rec["priority"])
            priority_item.setForeground(QColor(priority_colors.get(rec["priority"], P.TEXT)))
            font = priority_item.font()
            font.setBold(True)
            priority_item.setFont(font)
            priority_item.setData(Qt.UserRole, rec.get("entity"))
            self.recommendations_table.setItem(r, 0, priority_item)
            self.recommendations_table.setItem(r, 1, QTableWidgetItem(rec["title"]))
            self.recommendations_table.setItem(r, 2, QTableWidgetItem(rec["justification"]))
            self.recommendations_table.setItem(r, 3, QTableWidgetItem(rec["action"]))
        if not recs:
            self.recommendations_table.setRowCount(1)
            self.recommendations_table.setItem(
                0, 0, QTableWidgetItem("No recommendations — nothing flagged yet.")
            )

        spikes = self._anomalies.get("frequency_spikes", [])
        self.spikes_table.setRowCount(len(spikes))
        for r, f in enumerate(spikes):
            self.spikes_table.setItem(r, 0, QTableWidgetItem(" ↔ ".join(f["pair"])))
            self.spikes_table.setItem(r, 1, QTableWidgetItem(str(f["date"])))
            self.spikes_table.setItem(r, 2, QTableWidgetItem(str(f["count"])))
            self.spikes_table.setItem(r, 3, QTableWidgetItem(str(f["baseline_mean"])))
            self.spikes_table.setItem(r, 4, QTableWidgetItem(str(f["z_score"])))
        if not spikes:
            self.spikes_table.setRowCount(1)
            self.spikes_table.setItem(0, 0, QTableWidgetItem("No frequency spikes detected."))

        outliers = self._anomalies.get("financial_outliers", [])
        self.outliers_table.setRowCount(len(outliers))
        for r, f in enumerate(outliers):
            self.outliers_table.setItem(r, 0, QTableWidgetItem(f["from"] or ""))
            self.outliers_table.setItem(r, 1, QTableWidgetItem(f["to"] or ""))
            self.outliers_table.setItem(r, 2, QTableWidgetItem(f"{f['amount']:,.2f}"))
            self.outliers_table.setItem(r, 3, QTableWidgetItem(f["date"] or "Unknown"))
            self.outliers_table.setItem(r, 4, QTableWidgetItem(f["reason"]))
        if not outliers:
            self.outliers_table.setRowCount(1)
            self.outliers_table.setItem(0, 0, QTableWidgetItem("No financial outliers detected."))

        bridges = casefile.bridges(self.graph, self._network_analysis)
        self.bridges_table.setRowCount(len(bridges))
        for r, bridge in enumerate(bridges):
            self.bridges_table.setItem(r, 0, QTableWidgetItem(bridge["name"]))
            self.bridges_table.setItem(r, 1, QTableWidgetItem(str(bridge["degree"])))
            self.bridges_table.setItem(r, 2, QTableWidgetItem(f"{bridge['betweenness']:.3f}"))
        if not bridges:
            self.bridges_table.setRowCount(1)
            self.bridges_table.setItem(0, 0, QTableWidgetItem("No structural bridges in the current network."))

        # multi-line cells (mainly Why/Recommended Action) need the row
        # height recalculated after population, or wrapped text just gets
        # clipped with "..." instead of showing in full. Then each table
        # is sized to its ACTUAL content height (not a guessed band) so
        # it shows every row with no internal scrollbar of its own. The
        # one outer page scroll (see open_anomalies_tab) handles moving
        # between sections instead of nesting a second scrollbar inside
        # a cramped table.
        for table in (self.recommendations_table, self.spikes_table, self.outliers_table, self.bridges_table):
            self._size_table_to_contents(table)

    def _size_table_to_contents(self, table, max_height=480):
        relayout_columns(table)     # widths first, or the rows measure against stale ones
        fit_rows_to_content(table)
        total = table.horizontalHeader().height() + 2 * table.frameWidth() + 4
        for r in range(table.rowCount()):
            total += table.rowHeight(r)
        fitted = min(total, max_height)
        table.setFixedHeight(fitted)
        # if content genuinely exceeds max_height (a LOT of flagged rows),
        # this table alone gets a scrollbar as a fallback; everything
        # under that cap shows with none.
        table.setVerticalScrollBarPolicy(
            Qt.ScrollBarAsNeeded if total > max_height else Qt.ScrollBarAlwaysOff
        )

    def _on_recommendation_row_clicked(self, row, column):
        item = self.recommendations_table.item(row, 0)
        if item is None:
            return
        name = item.data(Qt.UserRole)
        if name:
            self._populate_profile(name)
            self.open_person_tab(name)

    def _on_spike_row_clicked(self, row, column):
        item = self.spikes_table.item(row, 0)
        if item is None or " ↔ " not in item.text():
            return
        name = item.text().split(" ↔ ")[0]
        self._populate_profile(name)
        self.open_person_tab(name)

    def _on_outlier_row_clicked(self, row, column):
        item = self.outliers_table.item(row, 0)
        if item is None or not item.text():
            return
        self._populate_profile(item.text())
        self.open_person_tab(item.text())

    def _on_bridge_row_clicked(self, row, column):
        item = self.bridges_table.item(row, 0)
        if item is None:
            return
        name = item.text()
        if name in self.entity_info or (self.graph is not None and name in self.graph):
            self._populate_profile(name)
            self.open_person_tab(name)

    def open_find_entity_tab(self):
        """View > Find Entity: a searchable version of the results table,
        in its own tab. Clicking a row jumps straight to that entity's
        full profile. Only one instance is kept open at a time."""
        if self._find_entity_tab is not None and self.tabs.indexOf(self._find_entity_tab) != -1:
            self.tabs.setCurrentWidget(self._find_entity_tab)
            self.find_entity_search.setFocus()
            return

        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 8, 16, 16)

        header = QLabel("Find Entity")
        header.setObjectName("SectionHeader")
        layout.addWidget(header)
        sub = QLabel("Search every person on record. Click a row to open their full profile.")
        sub.setObjectName("SubHeader")
        sub.setWordWrap(True)
        layout.addWidget(sub)

        self.find_entity_search = QLineEdit()
        self.find_entity_search.setPlaceholderText("Search by name...")
        self.find_entity_search.textChanged.connect(self._filter_find_entity_table)
        layout.addWidget(self.find_entity_search)

        self.find_entity_table = QTableWidget()
        self.find_entity_table.setColumnCount(3)
        self.find_entity_table.setHorizontalHeaderLabels(["Entity", "Type", "Linked Case(s)"])
        self.find_entity_table.setSelectionBehavior(QTableWidget.SelectRows)
        apply_table_density(self.find_entity_table)
        apply_single_line_cells(self.find_entity_table)
        apply_column_weights(self.find_entity_table, [36, 18, 46])
        self.find_entity_table.cellClicked.connect(self._on_find_entity_row_clicked)
        layout.addWidget(self.find_entity_table)

        self._find_entity_tab = panel
        index = self.tabs.addTab(panel, "Find Entity")
        self._populate_find_entity_table()
        self.tabs.setCurrentIndex(index)
        self.find_entity_search.setFocus()

    def _populate_find_entity_table(self):
        rows = self._entity_rows()
        self.find_entity_table.setRowCount(len(rows))
        for r, (name, etype, fir) in enumerate(rows):
            self.find_entity_table.setItem(r, 0, QTableWidgetItem(name))
            self.find_entity_table.setItem(r, 1, QTableWidgetItem(etype))
            self.find_entity_table.setItem(r, 2, QTableWidgetItem(fir))
        add_cell_tooltips(self.find_entity_table)
        self._filter_find_entity_table(self.find_entity_search.text())

    def _filter_find_entity_table(self, text):
        text = text.strip().lower()
        for r in range(self.find_entity_table.rowCount()):
            name = self.find_entity_table.item(r, 0).text().lower()
            self.find_entity_table.setRowHidden(r, text not in name)

    def _on_find_entity_row_clicked(self, row, column):
        item = self.find_entity_table.item(row, 0)
        if item is None:
            return
        name = item.text()
        self._populate_profile(name)
        self.open_person_tab(name)

    def on_case_selected(self, item, column):
        node = item
        fir = node.data(0, Qt.UserRole)
        while fir is None and node.parent() is not None:
            node = node.parent()
            fir = node.data(0, Qt.UserRole)
        if fir is None:
            return
        for case in self.cases:
            if case["fir_number"] == fir:
                self._show_case_detail(case)
                self.tabs.setCurrentIndex(0)
                return

    def _edit_current_case(self):
        if self._current_case is not None:
            self.open_edit_case_dialog(self._current_case)
        else:
            self.statusBar().showMessage("Select a case first.", 3000)

    def _case_source_abspath(self, case):
        """Absolute path to a case's original FIR document (jpg/pdf), if
        it has one and the copy is still on disk, None otherwise (e.g.
        a manually-created case, which was never extracted from a file)."""
        rel = case.get("source_document")
        if not rel:
            return None
        path = os.path.join(DATA_DIR, rel)
        return path if os.path.exists(path) else None

    def _view_current_case_source(self):
        if self._current_case is None:
            return
        path = self._case_source_abspath(self._current_case)
        if path is None:
            QMessageBox.information(
                self, "View Source Document",
                "This case has no source document on file — either it was "
                "created manually, or the saved copy is missing."
            )
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def open_new_case_dialog(self):
        dialog = CaseDialog(self)
        if dialog.exec_() != QDialog.Accepted:
            return
        data = dialog.get_data()
        if any(c["fir_number"] == data["fir_number"] for c in self.cases):
            QMessageBox.warning(self, "New Case", f"FIR {data['fir_number']} already exists.")
            return
        self.cases.append(data)
        self._sync_after_mutation()
        self.statusBar().showMessage(f"Case FIR {data['fir_number']} created.", 4000)

    def open_edit_case_dialog(self, case):
        dialog = CaseDialog(self, case=case)
        if dialog.exec_() != QDialog.Accepted:
            return
        data = dialog.get_data()
        new_fir = data["fir_number"]
        if new_fir != case["fir_number"] and any(c["fir_number"] == new_fir for c in self.cases):
            QMessageBox.warning(self, "Edit Case", f"FIR {new_fir} already exists.")
            return
        # CaseDialog's form doesn't have a field for this, so it's not in
        # get_data()'s result, so carry it over explicitly or a manual edit
        # would silently detach the case from its source document.
        if "source_document" in case:
            data["source_document"] = case["source_document"]
        idx = self.cases.index(case)
        self.cases[idx] = data
        self._sync_after_mutation()
        self._show_case_detail(data)
        self.statusBar().showMessage(f"Case FIR {new_fir} updated.", 4000)

    def open_import_source_dialog(self):
        """File > Import Data Source: the Feature 1 entry point. Runs an
        adapter (see ingestion.py) against a CSV or pasted text, shows a
        preview, and only merges into self.ingested_records / the graph
        if the user confirms."""
        if not HAS_INGESTION:
            QMessageBox.warning(
                self, "Import Data Source",
                "Data ingestion isn't available. Make sure ingestion.py is "
                "next to this script, then restart the app."
            )
            return

        dialog = ImportSourceDialog(self)
        if dialog.exec_() != QDialog.Accepted or dialog.result_record is None:
            return

        self.ingested_records.append(dialog.result_record)
        self._sync_after_mutation()
        record = dialog.result_record
        self.statusBar().showMessage(
            f"Imported {len(record['entities'])} entities from {record['source_file']}.", 5000
        )

    def open_ai_settings_dialog(self):
        """Pick the provider, the model and the key from inside the app.

        The key is held for this session only (see ai_providers), so this
        dialog is the normal way in rather than a fallback for when an
        environment variable is missing.
        """
        dialog = AiSettingsDialog(self)
        if dialog.exec_() != QDialog.Accepted:
            self._refresh_status_bar()      # a Test may have changed the state
            return
        self._refresh_status_bar()
        self.statusBar().showMessage(f"AI: {ai_providers.status_text()}.", 6000)

    def open_face_compare_dialog(self):
        """Score two photos for a likely face match.

        Standalone matching tool: it doesn't touch the case file, the
        entity store or the merge-decision ledger. See core/face_match.py
        for the mechanism and dialogs.FaceCompareDialog for the UI. Wiring
        a match into the resolution engine's review queue is a later step.
        """
        dialog = FaceCompareDialog(self)
        dialog.exec_()

    def _require_ai_configured(self):
        """Offer the settings dialog instead of an error, then re-check.

        Being told "no API key" and left to find the menu yourself is the kind
        of dead end that costs a demo a minute; opening the dialog at the point
        of use costs nothing and is what the user was going to do anyway.
        """
        if ai_providers.is_ready():
            return True
        reply = QMessageBox.question(
            self, "AI not configured",
            f"No API key is set for {ai_providers.active()['label']}.\n\n"
            "Set a provider and key now? The key is kept for this session only "
            "and is never written to disk.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes
        )
        if reply != QMessageBox.Yes:
            return False
        self.open_ai_settings_dialog()
        return ai_providers.is_ready()

    def open_fir_extraction_dialog(self):
        """Open FIR / Extract: pick an image or PDF, send it to the configured
        model, pre-fill CaseDialog with the result for the user to review and
        correct, then save through the normal case path. Never commits
        AI output directly; the review step is mandatory."""
        if not HAS_EXTRACTION:
            QMessageBox.warning(
                self, "AI Extraction",
                "AI extraction isn't available — fir_extraction.py could not be "
                "imported. Make sure it is next to this script, then restart the app."
            )
            return

        if not self._require_ai_configured():
            return

        path, _ = QFileDialog.getOpenFileName(
            self, "Open FIR Document", "",
            "FIR Documents (*.png *.jpg *.jpeg *.webp *.pdf);;All Files (*)"
        )
        if not path:
            return

        self.statusBar().showMessage(f"Extracting case data from {os.path.basename(path)}...")
        QApplication.processEvents()  # let the status message actually paint before the blocking call

        try:
            data = extract_case_from_image(path)
        except Exception as e:
            self.statusBar().clearMessage()
            QMessageBox.critical(
                self, "AI Extraction Failed",
                f"Could not extract case data from this file:\n\n{e}\n\n"
                "You can fill the case in manually instead (New Case)."
            )
            return

        self.statusBar().clearMessage()

        dialog = CaseDialog(self, case=data)
        dialog.setWindowTitle("Review Extracted Case — check before saving")
        if dialog.exec_() != QDialog.Accepted:
            return

        reviewed = dialog.get_data()
        if not reviewed["fir_number"]:
            QMessageBox.warning(self, "AI Extraction", "FIR Number is required.")
            return

        existing = next((c for c in self.cases if c["fir_number"] == reviewed["fir_number"]), None)
        if existing is not None:
            reply = QMessageBox.question(
                self, "AI Extraction",
                f"FIR {reviewed['fir_number']} already exists. Overwrite it with this "
                "extracted version?",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply != QMessageBox.Yes:
                return

        # Keep a copy of the source document (jpg/pdf it was extracted from)
        # next to the app's own data, not just a reference to wherever the
        # user originally had it. Otherwise "View Source Document" breaks
        # the moment that file gets moved, renamed, or deleted.
        os.makedirs(SOURCES_DIR, exist_ok=True)
        ext = os.path.splitext(path)[1].lower() or ".pdf"
        dest_name = f"{_slugify(reviewed['fir_number'])}{ext}"
        dest_path = os.path.join(SOURCES_DIR, dest_name)
        try:
            shutil.copy2(path, dest_path)
            reviewed["source_document"] = os.path.join("sources", dest_name)
        except OSError as e:
            # Not fatal: the case still saves, it just won't have a
            # clickable source document attached.
            QMessageBox.warning(
                self, "AI Extraction",
                f"Case data extracted fine, but couldn't save a copy of the "
                f"source document:\n\n{e}"
            )

        if existing is not None:
            self.cases[self.cases.index(existing)] = reviewed
        else:
            self.cases.append(reviewed)

        self._sync_after_mutation()
        self.statusBar().showMessage(
            f"Case FIR {reviewed['fir_number']} imported from document.", 4000
        )

    def _on_case_person_clicked(self, row, _column):
        item = self.case_people_table.item(row, 0)
        if item is not None:
            self._populate_profile(item.text())

    def _populate_case_people(self, case):
        """The people in this FIR, with what the network analysis says about
        each. Fills what used to be dead space under the field table, and turns
        the Case Detail tab into a way into the graph rather than a dead end."""
        table = self.case_people_table
        # Composed in core.casefile, which the web Case Detail reads too.
        people = casefile.case_people(
            case, engine=self.engine, graph=self.graph,
            network_analysis=self._network_analysis, entity_info=self.entity_info)
        mono = mono_font()
        table.setRowCount(len(people))
        for index, person in enumerate(people):
            table.setItem(index, 0, QTableWidgetItem(person["name"]))
            table.setItem(index, 1, QTableWidgetItem(person["role"]))
            table.setItem(index, 2, QTableWidgetItem(person["network_role"]))
            degree_item = QTableWidgetItem(str(person["degree"]))
            degree_item.setFont(mono)
            degree_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            table.setItem(index, 3, degree_item)
            others_item = QTableWidgetItem(person["other_firs"])
            others_item.setFont(mono)
            table.setItem(index, 4, others_item)

    def _show_case_detail(self, case):
        self._current_case = case
        self.edit_case_btn.setEnabled(True)
        self._populate_case_people(case)
        self.view_source_btn.setEnabled(self._case_source_abspath(case) is not None)
        fields = casefile.case_fields(case)
        table = self.case_detail_table
        mono = mono_font()
        table.setRowCount(len(fields))
        for r, (k, v, is_mono) in enumerate(fields):
            table.setItem(r, 0, QTableWidgetItem(k))
            value = QTableWidgetItem(v)
            if is_mono:
                value.setFont(mono)
            table.setItem(r, 1, value)
        # A Fixed size policy uses the widget's sizeHint, not its content, so
        # the last row was clipped and the table grew its own scrollbar inside
        # a tab that had room to spare. Height it from the rows it actually has.
        table.resizeRowsToContents()
        height = table.horizontalHeader().height() + 2 * table.frameWidth() + 2
        height += sum(table.rowHeight(r) for r in range(table.rowCount()))
        table.setFixedHeight(height)

    def open_add_person_dialog(self):
        fir_numbers = [case["fir_number"] for case in self.cases]
        dialog = AddPersonDialog(fir_numbers, self)
        if dialog.exec_() != QDialog.Accepted:
            return
        data = dialog.get_data()
        if not data["name"]:
            QMessageBox.warning(self, "Add Person", "Name is required.")
            return
        if roster.name_taken(data["name"], entity_info=self.entity_info, graph=self.graph):
            QMessageBox.warning(self, "Add Person", f"{data['name']} already exists in the network.")
            return
        self.add_person(data)

    def add_person(self, data):
        """Create a new person: link them into an existing case if one
        was chosen (updates the case's accused/victim list and the
        results table), otherwise add them as a standalone, unlinked
        block. Either way they get a node in the graph so they can be
        manually connected to others via Link Mode."""
        name, role, fir = data["name"], data["role"], data["fir"]

        # The recipe lives in core.roster, which the web API runs too. These
        # are this window's own lists, so the change lands in what _persist
        # writes.
        roster.add_person({"cases": self.cases,
                           "unlinked_people": self.unlinked_people,
                           "person_details_extra": self.person_details_extra}, data)
        self.entity_info.setdefault(name, []).append((role, fir or "Unlinked"))

        self._rebuild_engine()
        self.refresh_graph_view()
        self.refresh_intelligence_tabs()
        self._populate_results_table()
        self._populate_sidebar_tree()
        self._persist()
        self.statusBar().showMessage(f"Added {name} ({role}).", 4000)


def main():
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 9))
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
