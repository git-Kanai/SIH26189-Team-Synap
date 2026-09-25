"""
Intelligence tabs: the analyst-facing surfaces for the engine's output.

Mixed into MainWindow rather than built as standalone widgets, for the same
reason GraphViewMixin is: these views read and act on the window's live state
(self.engine, self.cases, self.decisions) and push changes back through its
mutation path.

Across all of them the tool proposes and the analyst decides. The resolution
queue never merges on its own, predicted links are drawn as hypotheses and
never as facts, and the AI tab answers only from the evidence ledger with
citations. Anything that changes the data is behind a button press.
"""

import os
from collections import deque

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget, QTableWidgetItem,
    QHeaderView, QScrollArea, QFrame, QPushButton, QMessageBox, QTextBrowser,
    QLineEdit, QSpinBox, QSlider, QComboBox, QApplication, QAbstractItemView,
    QToolButton, QFileDialog, QPlainTextEdit, QSplitter,
    QDialog, QGroupBox, QGridLayout,
)
from PyQt5.QtCore import Qt, QObject, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QColor

from style import (
    P, ROW_HEIGHT, mono_font, apply_table_density, apply_paper_palette,
    PAPER_INK, PAPER_MUTED, add_cell_tooltips, fit_rows_to_content, autofit_rows,
    apply_column_weights, apply_single_line_cells,
)
import persistence
from dialogs import CallRecordingDialog
from core import casefile, roster
from core.casefile import TIER_LABEL

try:
    import ai_assistant
    HAS_AI = True
except ImportError:
    HAS_AI = False

try:
    import call_transcription
    HAS_TRANSCRIPTION = True
except ImportError:
    HAS_TRANSCRIPTION = False

try:
    import osint
    HAS_OSINT = True
except ImportError:
    HAS_OSINT = False


class _AiWorker(QObject):
    """Runs one Gemini call off the UI thread so the window stays responsive."""
    done = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, fn, args):
        super().__init__()
        self._fn = fn
        self._args = args

    def run(self):
        try:
            self.done.emit(self._fn(*self._args))
        except Exception as exc:
            self.failed.emit(str(exc))


class _ResultWorker(_AiWorker):
    """Same thing for a call that returns a dict rather than text.

    `_AiWorker.done` is declared `pyqtSignal(str)`, so emitting a transcript
    record through it would coerce the dict to its repr. This subclass
    redeclares the signal as `object`.
    """
    done = pyqtSignal(object)
    failed = pyqtSignal(str)


# Console colours. The terminal sits on CANVAS_BG, the darkest surface in the
# app, so these are lighter counterparts of the evidence-tier hues used
# elsewhere, which are mixed for a light panel and go muddy on black.
OSINT_GREEN = "#6FCF97"
OSINT_AMBER = "#E0B050"
OSINT_RED = "#E57373"
OSINT_DIM = "#6B7280"


class _OsintWorker(QObject):
    """Runs one enumeration off the UI thread, reporting each site as it
    answers rather than only at the end.

    `osint.scan` calls back from this thread; emitting a Qt signal is what
    carries each row over to the UI thread safely.
    """
    listed = pyqtSignal(object)        # the module names, before any request
    result = pyqtSignal(object)        # one site's row
    finished_ok = pyqtSignal(object)   # every row, once the scan completes
    failed = pyqtSignal(str)

    def __init__(self, email, include_adult=False):
        super().__init__()
        self._email = email
        self._include_adult = include_adult

    def run(self):
        try:
            rows = osint.scan(
                self._email,
                on_result=self.result.emit,
                on_start=self.listed.emit,
                include_adult=self._include_adult,
            )
            self.finished_ok.emit(rows)
        except Exception as exc:
            self.failed.emit(str(exc))


def _source_label(source_key):
    """Display form of a ledger source key; see `core.casefile.source_label`."""
    return casefile.source_label(source_key)


class IntelligenceViewsMixin:

    # -- shared helpers ------------------------------------------------------

    def _new_scroll_tab(self, title, subtitle):
        """Shell for an intelligence tab.

        No 12pt heading: the tab bar already names the view. The method notes
        live in a collapsed "About this analysis" strip.
        """
        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 8, 12, 12)
        layout.setSpacing(6)

        self._about_strip(layout, subtitle)

        scroll.setWidget(panel)
        outer_layout.addWidget(scroll)
        return outer, layout

    def _about_strip(self, layout, text):
        """A one-line disclosure that expands to the method behind the view."""
        toggle = QToolButton()
        toggle.setText("About this analysis")
        toggle.setCheckable(True)
        toggle.setChecked(False)
        toggle.setArrowType(Qt.RightArrow)
        toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        toggle.setCursor(Qt.PointingHandCursor)
        toggle.setObjectName("AboutToggle")

        body = QLabel(text)
        body.setObjectName("Note")
        body.setWordWrap(True)
        body.setVisible(False)

        def on_toggled(shown):
            body.setVisible(shown)
            toggle.setArrowType(Qt.DownArrow if shown else Qt.RightArrow)

        toggle.toggled.connect(on_toggled)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(toggle)
        row.addStretch(1)
        holder = QWidget()
        holder.setLayout(row)
        layout.addWidget(holder)
        layout.addWidget(body)
        return toggle, body

    def _section_label(self, layout, text):
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        layout.addWidget(label)
        return label

    def _note(self, layout, text):
        label = QLabel(text)
        label.setObjectName("Note")
        label.setWordWrap(True)
        layout.addWidget(label)
        return label

    def _make_table(self, headers, on_click=None, stretch_col=None, weights=None):
        """One table treatment for every intelligence view.

        `weights` is the preferred way to shape a table (see
        `style.apply_column_weights`). `stretch_col` is kept for tables that
        have not been given weights yet, but it is the weaker option: it puts
        every other column on `ResizeToContents`, which feeds a loop.
        Content-sized columns make rows taller, taller rows raise a scrollbar,
        the scrollbar narrows the stretch column, and the text that no longer
        fits is silently elided. Weighted columns are measured from the
        viewport, so the scrollbar is accounted for and the layout settles.
        """
        table = QTableWidget()
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setWordWrap(True)
        apply_table_density(table)
        header = table.horizontalHeader()
        if weights is not None:
            apply_column_weights(table, weights)
        elif stretch_col is None:
            header.setSectionResizeMode(QHeaderView.Stretch)
            autofit_rows(table)
        else:
            for idx in range(len(headers)):
                header.setSectionResizeMode(
                    idx, QHeaderView.Stretch if idx == stretch_col else QHeaderView.ResizeToContents
                )
            autofit_rows(table)
        if on_click is not None:
            table.cellClicked.connect(on_click)
        return table

    def _mono_columns(self, table, columns, align_right=()):
        """Sets identifier/numeric columns in the monospace face after a
        populate pass, so figures line up down the column.

        This is the post-populate hook every intelligence table already calls,
        so it is also where rows get sized to their wrapped text. Leaving that
        to Qt left the Leads table with 40px rows holding 66px of text, with
        the second line elided.
        """
        font = mono_font()
        for row in range(table.rowCount()):
            for col in columns:
                item = table.item(row, col)
                if item is None:
                    continue
                item.setFont(font)
                if col in align_right:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        add_cell_tooltips(table)
        fit_rows_to_content(table)

    def _show_tab(self, widget, title):
        self.tabs.addTab(widget, title)
        self.tabs.setCurrentWidget(widget)

    def _tab_is_open(self, widget):
        return widget is not None and self.tabs.indexOf(widget) != -1

    def refresh_intelligence_tabs(self):
        """Repopulates whichever intelligence tabs are currently open."""
        if self._tab_is_open(getattr(self, "_overview_tab", None)):
            self._populate_overview()
        if self._tab_is_open(self._resolution_tab):
            self._populate_resolution_table()
        if self._tab_is_open(self._disruption_tab):
            self._populate_disruption()
        if self._tab_is_open(self._leads_tab):
            self._populate_leads()
        if self._tab_is_open(getattr(self, "_evidence_tab", None)):
            self._populate_evidence_table()
        if self._tab_is_open(self._timeline_tab):
            self._populate_timeline()
        if self._tab_is_open(getattr(self, "_movement_tab", None)):
            self._populate_movement()

    # =======================================================================
    # Identity Resolution
    # =======================================================================

    def open_resolution_tab(self):
        if self._tab_is_open(self._resolution_tab):
            self.tabs.setCurrentWidget(self._resolution_tab)
            self._populate_resolution_table()
            return

        outer, layout = self._new_scroll_tab(
            "Identity Resolution",
            "Records that may describe the same person. Scored by probabilistic record "
            "linkage (Fellegi-Sunter) over names, phonetics and hard identifiers such as "
            "shared phone numbers. Nothing is merged until you decide — and every decision "
            "is reversible, because merges are stored separately from the source data."
        )

        self._section_label(layout, "Proposed merges")
        self.resolution_table = self._make_table(
            ["Record A", "Record B", "Score", "Likelihood", "Evidence"],
            weights=[20, 20, 11, 14, 35],
        )
        layout.addWidget(self.resolution_table)

        buttons = QHBoxLayout()
        merge_btn = QPushButton("Merge selected")
        merge_btn.clicked.connect(self._on_accept_merge)
        reject_btn = QPushButton("Not the same person")
        reject_btn.clicked.connect(self._on_reject_merge)
        ai_btn = QPushButton("Ask AI for a second opinion")
        ai_btn.clicked.connect(self._on_adjudicate_merge)
        buttons.addWidget(merge_btn)
        buttons.addWidget(reject_btn)
        buttons.addWidget(ai_btn)
        buttons.addStretch(1)
        holder = QWidget()
        holder.setLayout(buttons)
        layout.addWidget(holder)

        self.resolution_ai_output = QTextBrowser()
        self.resolution_ai_output.setMaximumHeight(120)
        self.resolution_ai_output.setVisible(False)
        layout.addWidget(self.resolution_ai_output)

        self._section_label(layout, "Resolved identities")
        self._note(layout, "Records already merged into a single identity.")
        self.resolved_table = self._make_table(
            ["Identity", "Merged from", "Identifiers"], weights=[30, 35, 35]
        )
        layout.addWidget(self.resolved_table)

        undo_btn = QPushButton("Undo selected merge")
        undo_btn.clicked.connect(self._on_undo_merge)
        layout.addWidget(undo_btn)

        layout.addStretch(1)
        self._resolution_tab = outer
        self._show_tab(outer, "Identity Resolution")
        self._populate_resolution_table()

    def _populate_resolution_table(self):
        candidates = self.engine.merge_candidates
        table = self.resolution_table
        table.setRowCount(len(candidates))
        for row, candidate in enumerate(candidates):
            table.setItem(row, 0, QTableWidgetItem(candidate.name_a))
            table.setItem(row, 1, QTableWidgetItem(candidate.name_b))

            score_item = QTableWidgetItem(f"{candidate.score:.1f} bits")
            if candidate.strength == "strong":
                score_item.setForeground(QColor(P.TIER_CORROBORATED))
            table.setItem(row, 2, score_item)

            table.setItem(row, 3, QTableWidgetItem(f"{candidate.probability:.0%}"))
            table.setItem(row, 4, QTableWidgetItem("; ".join(candidate.reasons)))
        self._mono_columns(table, (2, 3), align_right=(3,))
        self._size_table_to_contents(table)

        merged = casefile.resolved_identities(self.engine)
        self.resolved_table.setRowCount(len(merged))
        for row, identity in enumerate(merged):
            self.resolved_table.setItem(row, 0, QTableWidgetItem(identity["name"]))
            self.resolved_table.setItem(
                row, 1, QTableWidgetItem(", ".join(identity["merged_from"])))
            self.resolved_table.setItem(row, 2, QTableWidgetItem(identity["identifiers"]))
        self._size_table_to_contents(self.resolved_table)

        if not candidates:
            self.statusBar().showMessage(
                "No duplicate identities proposed — every record looks distinct.", 4000)

    def _selected_candidate(self):
        row = self.resolution_table.currentRow()
        if row < 0 or row >= len(self.engine.merge_candidates):
            QMessageBox.information(self, "Identity Resolution",
                                    "Select a proposed merge first.")
            return None
        return self.engine.merge_candidates[row]

    def _on_accept_merge(self):
        candidate = self._selected_candidate()
        if candidate is None:
            return
        self.engine.accept_merge(candidate)
        self._sync_after_mutation()
        self._populate_resolution_table()
        self.statusBar().showMessage(
            f"Merged {candidate.name_a} and {candidate.name_b} into one identity.", 5000)

    def _on_reject_merge(self):
        candidate = self._selected_candidate()
        if candidate is None:
            return
        self.engine.reject_merge(candidate)
        self.engine.refresh_proposals()
        self._persist()
        self._populate_resolution_table()
        self.statusBar().showMessage(
            f"Recorded {candidate.name_a} and {candidate.name_b} as different people.", 5000)

    def _on_undo_merge(self):
        row = self.resolved_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Identity Resolution",
                                    "Select a resolved identity first.")
            return
        name_item = self.resolved_table.item(row, 0)
        if name_item is None:
            return
        # Read the text before rebuilding: _sync_after_mutation refills this
        # table, destroying the underlying item and leaving a dangling wrapper.
        name = name_item.text()

        # engine.decisions is self.decisions, the same dict handed over in
        # _rebuild_engine, so the undo lands in what _persist writes.
        self.engine.undo_merge(name)
        self._sync_after_mutation()
        self._populate_resolution_table()
        self.statusBar().showMessage(f"Undid the merge for {name}.", 5000)

    def _on_adjudicate_merge(self):
        candidate = self._selected_candidate()
        if candidate is None:
            return
        if not HAS_AI:
            QMessageBox.warning(self, "AI", "ai_assistant.py is not available.")
            return
        if not self._require_ai_configured():
            return
        entity_a = self.engine.model.store.get(candidate.id_a)
        entity_b = self.engine.model.store.get(candidate.id_b)
        self.resolution_ai_output.setVisible(True)
        self.resolution_ai_output.setPlainText("Asking the model for a second opinion...")

        def call():
            verdict = ai_assistant.adjudicate_merge(
                candidate, entity_a, entity_b, self.engine.ai_context())
            return (f"Verdict: {verdict['verdict'].replace('_', ' ')} "
                    f"(model confidence {verdict['confidence']:.0%})\n\n{verdict['reasoning']}")

        self._run_ai(call, self.resolution_ai_output)

    # =======================================================================
    # Evidence ledger
    # =======================================================================

    def open_evidence_tab(self):
        existing = getattr(self, "_evidence_tab", None)
        if self._tab_is_open(existing):
            self.tabs.setCurrentWidget(existing)
            self._populate_evidence_table()
            return

        outer, layout = self._new_scroll_tab(
            "Evidence Ledger",
            "Every link in the network is a claim with a source, a method and a confidence — "
            "not a bare fact. Corroborated links are supported by two or more independent "
            "sources; single-source links rest on one unverified claim. Select a link to see "
            "exactly which document or record produced it."
        )

        self._section_label(layout, "All links")
        self.evidence_table = self._make_table(
            ["From", "To", "Relation", "Confidence", "Status", "Sources"],
            on_click=self._on_evidence_row_clicked,
            # Status holds "Corroborated" and Sources holds whole file names,
            # neither of which can break mid-word, so both need real width.
            # The Confidence column is already held open by its own header, so
            # its weight is nearly free to give away.
            weights=[15, 14, 12, 10, 21, 28],
        )
        layout.addWidget(self.evidence_table)

        self._section_label(layout, "Evidence for selected link")
        self.evidence_detail = QTextBrowser()
        self.evidence_detail.setMinimumHeight(180)
        self.evidence_detail.setPlainText("Select a link above to see its evidence.")
        layout.addWidget(self.evidence_detail)

        buttons = QHBoxLayout()
        confirm_btn = QPushButton("Mark verified")
        confirm_btn.clicked.connect(lambda: self._set_evidence_verification("confirmed"))
        reject_btn = QPushButton("Mark disproved")
        reject_btn.clicked.connect(lambda: self._set_evidence_verification("rejected"))
        clear_btn = QPushButton("Clear verification")
        clear_btn.clicked.connect(lambda: self._set_evidence_verification("unverified"))
        for btn in (confirm_btn, reject_btn, clear_btn):
            buttons.addWidget(btn)
        buttons.addStretch(1)
        holder = QWidget()
        holder.setLayout(buttons)
        layout.addWidget(holder)

        layout.addStretch(1)
        self._evidence_tab = outer
        self._show_tab(outer, "Evidence")
        self._populate_evidence_table()

    def _populate_evidence_table(self):
        ledger = self.engine.model.ledger if self.engine.model is not None else None
        links = casefile.link_rows(self.graph, ledger)
        # (u, v, row): the row dict carries the "tier" and "common_neighbors"
        # keys the click handler reads, exactly as the edge data used to.
        rows = [(link["u"], link["v"], link) for link in links]
        self._evidence_rows = rows

        table = self.evidence_table
        table.setRowCount(len(rows))
        for row, (u, v, link) in enumerate(rows):
            table.setItem(row, 0, QTableWidgetItem(u))
            table.setItem(row, 1, QTableWidgetItem(v))
            table.setItem(row, 2, QTableWidgetItem(link["relation"]))
            table.setItem(row, 3, QTableWidgetItem(f"{link['confidence']:.2f}"))

            status_item = QTableWidgetItem(link["status"])
            status_item.setForeground(QColor(P.tier_color(link["tier"])))
            table.setItem(row, 4, status_item)

            source_item = QTableWidgetItem(link["sources"])
            source_item.setToolTip(
                "\n".join(ledger.sources_for_pair(u, v)) if ledger is not None else "")
            table.setItem(row, 5, source_item)
        self._mono_columns(table, (3,), align_right=(3,))
        self._size_table_to_contents(table)

    def _on_evidence_row_clicked(self, row, _column):
        rows = getattr(self, "_evidence_rows", [])
        if row < 0 or row >= len(rows):
            return
        u, v, data = rows[row]
        self._selected_evidence_pair = (u, v)

        if data.get("tier") == "hypothesis":
            shared = ", ".join(data.get("common_neighbors", []))
            self.evidence_detail.setPlainText(
                f"{u} — {v}\n\nPREDICTED LINK — no evidence on record.\n\n"
                f"This link does not exist in any source. It is inferred because the two "
                f"share {len(data.get('common_neighbors', []))} associates: {shared}.\n\n"
                f"Treat as a lead to investigate, not as a finding."
            )
            return

        summary = self.engine.evidence_for_pair(u, v)
        if summary is None:
            return

        lines = [
            f"{u} — {v}",
            "",
            f"Combined confidence: {summary['confidence']:.2f} "
            f"({TIER_LABEL.get(summary['tier'], summary['tier'])})",
            f"Independent sources: {len(summary['sources'])}",
            "",
            "CLAIMS ON RECORD:",
        ]
        for assertion in summary["assertions"][:40]:
            locator = f" ({assertion.locator})" if assertion.locator else ""
            verification = ""
            if assertion.verification != "unverified":
                verification = f"  [{assertion.verification}]"
            lines.append(
                f"  • {assertion.predicate} — {assertion.source_ref}{locator}\n"
                f"    method: {assertion.method_label}, confidence {assertion.confidence:.2f}"
                f"{verification}"
            )
        if len(summary["assertions"]) > 40:
            lines.append(f"  ... and {len(summary['assertions']) - 40} more claims")

        lines += [
            "",
            "Confidence combines sources with a noisy-OR: repeated rows within one file "
            "count once, but independent sources reinforce each other.",
        ]
        self.evidence_detail.setPlainText("\n".join(lines))

    def _set_evidence_verification(self, state):
        pair = getattr(self, "_selected_evidence_pair", None)
        if pair is None:
            QMessageBox.information(self, "Evidence", "Select a link first.")
            return
        self.engine.set_verification(pair[0], pair[1], state)
        self.engine.rebuild_graph()
        self.graph = self.engine.graph
        self._network_analysis = self.engine.network_analysis
        self._persist()
        self.refresh_graph_view()
        self._populate_evidence_table()
        self.statusBar().showMessage(f"Marked {pair[0]} — {pair[1]} as {state}.", 4000)

    # =======================================================================
    # Disruption / key players
    # =======================================================================

    def open_disruption_tab(self):
        if self._tab_is_open(self._disruption_tab):
            self.tabs.setCurrentWidget(self._disruption_tab)
            self._populate_disruption()
            return

        outer, layout = self._new_scroll_tab(
            "Network Disruption",
            "Which arrests actually break this network. This is the Key Player Problem "
            "(Borgatti): the best set of people to remove is usually not the top individuals "
            "by centrality, because the second-most-central person often sits on the same "
            "paths as the first. Solved greedily, maximising fragmentation at each step."
        )

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Target set size:"))
        self.kpp_spin = QSpinBox()
        self.kpp_spin.setRange(1, 10)
        self.kpp_spin.setValue(self.engine.key_player_count)
        self.kpp_spin.valueChanged.connect(self._on_kpp_count_changed)
        controls.addWidget(self.kpp_spin)
        controls.addStretch(1)
        holder = QWidget()
        holder.setLayout(controls)
        layout.addWidget(holder)

        self.disruption_summary = QLabel()
        self.disruption_summary.setWordWrap(True)
        self.disruption_summary.setObjectName("Callout")
        layout.addWidget(self.disruption_summary)

        self._section_label(layout, "Removal sequence (KPP-Neg)")
        self._note(layout, "Each row shows what that arrest buys on top of the ones above it.")
        self.disruption_table = self._make_table(
            ["#", "Remove", "Groups after", "Largest group after", "Fragmentation gain"],
            on_click=self._on_disruption_row_clicked,
            weights=[6, 26, 17, 24, 27],
        )
        layout.addWidget(self.disruption_table)

        self._section_label(layout, "Maximum reach (KPP-Pos)")
        self._note(layout,
                   "Who to place under surveillance to observe the most of the network "
                   "through direct contact.")
        self.reach_table = self._make_table(
            ["#", "Watch", "New people reached", "Cumulative coverage"],
            weights=[7, 31, 32, 30],
        )
        layout.addWidget(self.reach_table)

        layout.addStretch(1)
        self._disruption_tab = outer
        self._show_tab(outer, "Disruption")
        self._populate_disruption()

    def _on_kpp_count_changed(self, value):
        self.engine.key_player_count = value
        self.engine.rebuild_graph()
        self.graph = self.engine.graph
        self._populate_disruption()

    def _populate_disruption(self):
        summary = self.engine.disruption or {}
        steps = summary.get("steps", [])
        self.disruption_summary.setText(casefile.disruption_summary(summary))
        if not steps:
            self.disruption_table.setRowCount(0)
            self.reach_table.setRowCount(0)
            return

        table = self.disruption_table
        table.setRowCount(len(steps))
        for row, step in enumerate(steps):
            table.setItem(row, 0, QTableWidgetItem(str(step["rank"])))
            table.setItem(row, 1, QTableWidgetItem(step["node"]))
            table.setItem(row, 2, QTableWidgetItem(str(step["components_after"])))
            table.setItem(row, 3, QTableWidgetItem(str(step["largest_component_after"])))
            table.setItem(row, 4, QTableWidgetItem(f"+{step['gain']:.3f}"))
        self._mono_columns(table, (0, 2, 3, 4), align_right=(2, 3, 4))
        self._size_table_to_contents(table)

        reach = summary.get("reach", [])
        self.reach_table.setRowCount(len(reach))
        for row, step in enumerate(reach):
            self.reach_table.setItem(row, 0, QTableWidgetItem(str(step["rank"])))
            self.reach_table.setItem(row, 1, QTableWidgetItem(step["node"]))
            self.reach_table.setItem(row, 2, QTableWidgetItem(str(step["new_reach"])))
            self.reach_table.setItem(row, 3, QTableWidgetItem(f"{step['coverage']:.0%}"))
        self._mono_columns(self.reach_table, (0, 2, 3), align_right=(2, 3))
        self._size_table_to_contents(self.reach_table)

    def _on_disruption_row_clicked(self, row, _column):
        item = self.disruption_table.item(row, 1)
        if item is not None:
            self.open_person_tab(item.text())

    # =======================================================================
    # Investigative leads
    # =======================================================================

    def open_leads_tab(self):
        if self._tab_is_open(self._leads_tab):
            self.tabs.setCurrentWidget(self._leads_tab)
            self._populate_leads()
            return

        outer, layout = self._new_scroll_tab(
            "Investigative Leads",
            "Connections the data implies but does not record. Scored with Adamic-Adar, "
            "which weights each shared associate by how connected that associate is — "
            "sharing an obscure contact is far more telling than both knowing someone "
            "everyone knows. These are hypotheses to check, never findings."
        )

        self.leads_table = self._make_table(
            ["Person A", "Person B", "Shared associates", "Strength", "Overlap"],
            on_click=self._on_lead_row_clicked,
            weights=[21, 21, 30, 14, 14],
        )
        layout.addWidget(self.leads_table)

        buttons = QHBoxLayout()
        show_btn = QPushButton("Show predicted links on the graph")
        show_btn.clicked.connect(self._on_show_hypotheses)
        confirm_btn = QPushButton("Confirm as a real link")
        confirm_btn.clicked.connect(self._on_confirm_lead)
        buttons.addWidget(show_btn)
        buttons.addWidget(confirm_btn)
        buttons.addStretch(1)
        holder = QWidget()
        holder.setLayout(buttons)
        layout.addWidget(holder)

        self._note(layout,
                   "Confirming a lead records it as an analyst-asserted link, which is "
                   "evidence you created — it is logged in the evidence ledger as such.")

        layout.addStretch(1)
        self._leads_tab = outer
        self._show_tab(outer, "Leads")
        self._populate_leads()

    def _populate_leads(self):
        leads = self.engine.leads
        table = self.leads_table
        table.setRowCount(len(leads))
        for row, lead in enumerate(leads):
            table.setItem(row, 0, QTableWidgetItem(lead["u"]))
            table.setItem(row, 1, QTableWidgetItem(lead["v"]))
            table.setItem(row, 2, QTableWidgetItem(", ".join(lead["common_neighbors"])))
            table.setItem(row, 3, QTableWidgetItem(f"{lead['adamic_adar']:.2f}"))
            table.setItem(row, 4, QTableWidgetItem(f"{lead['jaccard']:.0%}"))
        self._mono_columns(table, (3, 4), align_right=(3, 4))
        self._size_table_to_contents(table)

    def _on_lead_row_clicked(self, row, _column):
        item = self.leads_table.item(row, 0)
        if item is not None:
            self._populate_profile(item.text())

    def _on_show_hypotheses(self):
        self.engine.show_hypotheses = not self.engine.show_hypotheses
        self.engine.rebuild_graph()
        self.graph = self.engine.graph
        self.refresh_graph_view()
        state = "shown" if self.engine.show_hypotheses else "hidden"
        self.statusBar().showMessage(f"Predicted links {state} on the graph.", 4000)

    def _on_confirm_lead(self):
        row = self.leads_table.currentRow()
        if row < 0 or row >= len(self.engine.leads):
            QMessageBox.information(self, "Leads", "Select a lead first.")
            return
        lead = self.engine.leads[row]
        u, v = lead["u"], lead["v"]
        if roster.link_exists(self.manual_links, u, v):
            QMessageBox.information(self, "Leads", "That link already exists.")
            return
        self.manual_links.append((u, v, "confirmed lead"))
        self._sync_after_mutation()
        self.statusBar().showMessage(f"Recorded a confirmed link: {u} — {v}.", 5000)

    # =======================================================================
    # Timeline
    # =======================================================================

    def open_timeline_tab(self):
        if self._tab_is_open(self._timeline_tab):
            self.tabs.setCurrentWidget(self._timeline_tab)
            self._populate_timeline()
            return

        outer, layout = self._new_scroll_tab(
            "Network Timeline",
            "The network as it was known at the end of each year, built cumulatively. "
            "Use the slider to rewind the graph; succession candidates below flag where "
            "one person's brokerage rose as another dropped out of the picture."
        )

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Show network as of:"))
        self.timeline_slider = QSlider(Qt.Horizontal)
        self.timeline_slider.setMinimum(0)
        self.timeline_slider.setMaximum(0)
        self.timeline_slider.setTickPosition(QSlider.TicksBelow)
        self.timeline_slider.valueChanged.connect(self._on_timeline_changed)
        controls.addWidget(self.timeline_slider, 1)
        self.timeline_year_label = QLabel("—")
        self.timeline_year_label.setStyleSheet("font-weight: 700;")
        controls.addWidget(self.timeline_year_label)
        reset_btn = QPushButton("Show all years")
        reset_btn.clicked.connect(self._on_timeline_reset)
        controls.addWidget(reset_btn)
        holder = QWidget()
        holder.setLayout(controls)
        layout.addWidget(holder)

        self._section_label(layout, "Growth by year")
        self.timeline_table = self._make_table(
            ["Year", "People", "Links", "New people", "New links", "Groups"],
            weights=[14, 16, 15, 19, 19, 17],
        )
        layout.addWidget(self.timeline_table)

        self._section_label(layout, "Possible role succession")
        self._note(layout,
                   "Reported only where someone left the picture, another person's brokerage "
                   "rose in the same step, and the two shared contacts. A pattern to verify, "
                   "not a conclusion.")
        self.succession_table = self._make_table(
            ["Year", "Departed", "Successor", "What changed"],
            weights=[10, 22, 22, 46],
        )
        layout.addWidget(self.succession_table)

        layout.addStretch(1)
        self._timeline_tab = outer
        self._show_tab(outer, "Timeline")
        self._populate_timeline()

    def _populate_timeline(self):
        from analytics.temporal import growth_summary

        timeline = self.engine.timeline or []
        years = [slice_["year"] for slice_ in timeline]
        self._timeline_years = years

        self.timeline_slider.blockSignals(True)
        self.timeline_slider.setMaximum(max(0, len(years) - 1))
        self.timeline_slider.setValue(max(0, len(years) - 1))
        self.timeline_slider.blockSignals(False)
        self.timeline_year_label.setText(str(years[-1]) if years else "—")

        rows = growth_summary(timeline)
        table = self.timeline_table
        table.setRowCount(len(rows))
        for row, data in enumerate(rows):
            table.setItem(row, 0, QTableWidgetItem(str(data["year"])))
            table.setItem(row, 1, QTableWidgetItem(str(data["nodes"])))
            table.setItem(row, 2, QTableWidgetItem(str(data["edges"])))
            table.setItem(row, 3, QTableWidgetItem(f"+{data['new_nodes']}"))
            table.setItem(row, 4, QTableWidgetItem(f"+{data['new_edges']}"))
            table.setItem(row, 5, QTableWidgetItem(str(data["components"])))
        # every column here is a figure
        self._mono_columns(table, (0, 1, 2, 3, 4, 5), align_right=(1, 2, 3, 4, 5))
        self._size_table_to_contents(table)

        events = self.engine.succession or []
        self.succession_table.setRowCount(len(events))
        for row, event in enumerate(events):
            self.succession_table.setItem(row, 0, QTableWidgetItem(str(event["year"])))
            self.succession_table.setItem(row, 1, QTableWidgetItem(event["departed"]))
            self.succession_table.setItem(row, 2, QTableWidgetItem(event["successor"]))
            self.succession_table.setItem(row, 3, QTableWidgetItem(event["summary"]))
        self._mono_columns(self.succession_table, (0,))
        self._size_table_to_contents(self.succession_table)

    def _on_timeline_changed(self, index):
        years = getattr(self, "_timeline_years", [])
        if not years or index >= len(years):
            return
        year = years[index]
        self.timeline_year_label.setText(str(year))
        self.graph = self.engine.timeline[index]["graph"]
        self.refresh_graph_view()
        self.statusBar().showMessage(
            f"Graph showing the network as known at the end of {year}. "
            f"Press 'Show all years' to return.", 6000)

    def _on_timeline_reset(self):
        self.engine.rebuild_graph()
        self.graph = self.engine.graph
        self._network_analysis = self.engine.network_analysis
        self.refresh_graph_view()
        years = getattr(self, "_timeline_years", [])
        if years:
            self.timeline_slider.blockSignals(True)
            self.timeline_slider.setValue(len(years) - 1)
            self.timeline_slider.blockSignals(False)
            self.timeline_year_label.setText(str(years[-1]))
        self.statusBar().showMessage("Graph restored to the full network.", 4000)

    # =======================================================================
    # AI querying
    # =======================================================================

    def open_ask_tab(self):
        if self._tab_is_open(self._ask_tab):
            self.tabs.setCurrentWidget(self._ask_tab)
            return

        outer, layout = self._new_scroll_tab(
            "Ask the Case File",
            "Ask questions in plain language. Answers are generated only from the evidence "
            "ledger and cite the FIR or file each claim comes from — the model is given the "
            "case data and instructed to say when something is not in it, rather than "
            "answering from general knowledge."
        )

        ask_row = QHBoxLayout()
        self.ask_input = QLineEdit()
        self.ask_input.setPlaceholderText(
            "e.g. Who connects Anil Sharma to Sarbani Das, and how strong is that evidence?")
        self.ask_input.returnPressed.connect(self._on_ask)
        ask_btn = QPushButton("Ask")
        ask_btn.clicked.connect(self._on_ask)
        ask_row.addWidget(self.ask_input, 1)
        ask_row.addWidget(ask_btn)
        holder = QWidget()
        holder.setLayout(ask_row)
        layout.addWidget(holder)

        brief_row = QHBoxLayout()
        brief_row.addWidget(QLabel("Or generate a briefing on:"))
        self.brief_combo = QComboBox()
        brief_row.addWidget(self.brief_combo, 1)
        brief_btn = QPushButton("Generate briefing")
        brief_btn.clicked.connect(self._on_briefing)
        brief_row.addWidget(brief_btn)
        holder2 = QWidget()
        holder2.setLayout(brief_row)
        layout.addWidget(holder2)

        self.ask_output = QTextBrowser()
        self.ask_output.setMinimumHeight(320)
        self.ask_output.setPlainText(
            "Answers appear here.\n\n"
            "Requires GEMINI_API_KEY to be set in the environment."
        )
        layout.addWidget(self.ask_output)

        layout.addStretch(1)
        self._ask_tab = outer
        self._show_tab(outer, "Ask")
        self._refresh_brief_combo()

    def _refresh_brief_combo(self):
        if not hasattr(self, "brief_combo"):
            return
        current = self.brief_combo.currentText()
        self.brief_combo.clear()
        names = sorted(self.graph.nodes()) if self.graph is not None else []
        self.brief_combo.addItems(names)
        if current in names:
            self.brief_combo.setCurrentText(current)

    def _on_ask(self):
        if not HAS_AI:
            QMessageBox.warning(self, "Ask", "ai_assistant.py is not available.")
            return
        question = self.ask_input.text().strip()
        if not question:
            return
        if not self._require_ai_configured():
            return
        context = self.engine.ai_context()
        self.ask_output.setPlainText("Thinking...")
        self._run_ai(lambda: ai_assistant.answer_question(question, context), self.ask_output)

    def _on_briefing(self):
        if not HAS_AI:
            QMessageBox.warning(self, "Ask", "ai_assistant.py is not available.")
            return
        subject = self.brief_combo.currentText().strip()
        if not subject:
            return
        if not self._require_ai_configured():
            return
        context = self.engine.ai_context()
        self.ask_output.setPlainText(f"Writing a briefing on {subject}...")
        self._run_ai(lambda: ai_assistant.generate_briefing(subject, context), self.ask_output)

    # =======================================================================
    # Overview / dashboard
    # =======================================================================

    def open_overview_tab(self):
        if self._tab_is_open(getattr(self, "_overview_tab", None)):
            self.tabs.setCurrentWidget(self._overview_tab)
            self._populate_overview()
            return

        outer, layout = self._new_scroll_tab(
            "Overview",
            "A snapshot of the case file's current state. Use the buttons to jump straight "
            "to the analysis behind any figure."
        )

        self.overview_stats_row = QHBoxLayout()
        holder = QWidget()
        holder.setLayout(self.overview_stats_row)
        layout.addWidget(holder)

        self._section_label(layout, "Identity resolution")
        self.overview_resolution_label = QLabel()
        self.overview_resolution_label.setWordWrap(True)
        layout.addWidget(self.overview_resolution_label)
        resolution_btn = QPushButton("Open Identity Resolution")
        resolution_btn.clicked.connect(self.open_resolution_tab)
        layout.addWidget(resolution_btn)

        self._section_label(layout, "Top disruption targets")
        self.overview_disruption_label = QLabel()
        self.overview_disruption_label.setWordWrap(True)
        layout.addWidget(self.overview_disruption_label)
        disruption_btn = QPushButton("Open Network Disruption")
        disruption_btn.clicked.connect(self.open_disruption_tab)
        layout.addWidget(disruption_btn)

        self._section_label(layout, "Low-visibility brokers")
        self.overview_brokers_label = QLabel()
        self.overview_brokers_label.setWordWrap(True)
        layout.addWidget(self.overview_brokers_label)

        self._section_label(layout, "Investigative leads")
        self.overview_leads_label = QLabel()
        self.overview_leads_label.setWordWrap(True)
        layout.addWidget(self.overview_leads_label)
        leads_btn = QPushButton("Open Investigative Leads")
        leads_btn.clicked.connect(self.open_leads_tab)
        layout.addWidget(leads_btn)

        report_btn = QPushButton("Generate full case report...")
        report_btn.setObjectName("Primary")
        report_btn.clicked.connect(self.export_case_report)
        layout.addWidget(report_btn)

        layout.addStretch(1)
        self._overview_tab = outer
        self._show_tab(outer, "Overview")
        self._populate_overview()

    def _stat_card(self, value, label):
        card = QWidget()
        card.setObjectName("StatCard")
        inner = QVBoxLayout(card)
        inner.setContentsMargins(14, 10, 14, 10)
        value_label = QLabel(str(value))
        value_label.setObjectName("StatValue")
        value_label.setAlignment(Qt.AlignCenter)
        text_label = QLabel(label)
        text_label.setObjectName("StatLabel")
        text_label.setAlignment(Qt.AlignCenter)
        text_label.setWordWrap(True)
        inner.addWidget(value_label)
        inner.addWidget(text_label)
        return card

    def _populate_overview(self):
        while self.overview_stats_row.count():
            item = self.overview_stats_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        facts = casefile.overview(self.engine)
        for card in facts["cards"]:
            self.overview_stats_row.addWidget(self._stat_card(card["value"], card["label"]))
        self.overview_stats_row.addStretch(1)

        self.overview_resolution_label.setText(facts["resolution"])
        self.overview_disruption_label.setText(facts["disruption"])
        self.overview_brokers_label.setText(facts["brokers"])
        self.overview_leads_label.setText(facts["leads"])

    # =======================================================================
    # Case report export
    # =======================================================================

    def export_case_report(self):
        """Builds a printable dossier and opens it for review before printing.

        Covers case summaries, resolved identities, every link with its
        evidence, and the structural, leads and linkage findings.

        Reuses _print_widget (see fir_network_gui_modern.py), which drives
        Qt's native print dialog. "Microsoft Print to PDF" is a standard
        Windows printer, so no extra PDF dependency is needed."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Case Report")
        dialog.resize(720, 800)
        outer_layout = QVBoxLayout(dialog)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        bar = QWidget()
        bar_layout = QHBoxLayout(bar)
        bar_layout.addStretch()
        print_btn = QPushButton("Print / Save as PDF")
        print_btn.setStyleSheet(
            f"padding: 6px 14px; background-color: {P.ACCENT}; color: {P.ON_ACCENT}; "
            f"border: none; border-radius: 6px; font-weight: 600;")
        bar_layout.addWidget(print_btn)
        bar.setStyleSheet(f"background-color: {P.PANEL_BG}; border-bottom: 1px solid {P.BORDER};")
        outer_layout.addWidget(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        page = self._build_case_report_page()
        scroll.setWidget(page)
        outer_layout.addWidget(scroll)

        print_btn.clicked.connect(lambda: self._print_widget(page))
        dialog.exec_()

    def _report_section(self, page_layout, title_text, body_lines):
        box = QGroupBox(title_text)
        box.setStyleSheet(f"""
            QGroupBox {{
                font-size: 10.5pt; font-weight: 700; color: {PAPER_INK};
                border: 1px solid #d6d9e3; border-radius: 8px;
                margin-top: 10px; padding: 14px 4px 4px 4px;
            }}
            QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px; color: {P.ACCENT}; }}
        """)
        inner = QVBoxLayout(box)
        if not body_lines:
            body_lines = ["Nothing to report."]
        for line in body_lines:
            label = QLabel(line)
            # Always rich text: lines are escaped by core.casefile, and a line
            # with no tag in it would otherwise be shown with its entities
            # ("&amp;") printed literally.
            label.setTextFormat(Qt.RichText)
            label.setWordWrap(True)
            label.setStyleSheet(f"color: {PAPER_INK}; font-size: 9.5pt;")
            inner.addWidget(label)
        page_layout.addWidget(box)

    def _build_case_report_page(self):
        # QFrame so the stylesheet's paper background actually paints.
        # See the note on ProfilePage in fir_network_gui_modern.py.
        page = QFrame()
        page.setObjectName("ReportPage")
        apply_paper_palette(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(36, 28, 36, 36)
        layout.setSpacing(14)

        # Composed in core.casefile, so the web report prints the same lines.
        report = casefile.report(self.engine, self.cases)

        title = QLabel(report["title"])
        title.setStyleSheet(f"font-size: 20pt; font-weight: 700; color: {PAPER_INK};")
        layout.addWidget(title)
        generated = QLabel(report["generated"])
        generated.setStyleSheet(f"color: {PAPER_MUTED}; font-size: 9.5pt;")
        layout.addWidget(generated)

        for section in report["sections"]:
            self._report_section(
                layout, section["title"],
                [casefile.runs_to_html(line) for line in section["lines"]])

        layout.addStretch()
        footer = QLabel(report["footer"])
        footer.setWordWrap(True)
        footer.setStyleSheet(f"color: {PAPER_MUTED}; font-size: 8pt; margin-top: 12px;")
        layout.addWidget(footer)

        return page

    def _run_ai(self, fn, output_widget):
        """Runs a model call on a worker thread and writes the result into
        output_widget. References are held on self because a QThread that goes
        out of scope is destroyed while still running."""
        thread = QThread(self)
        worker = _AiWorker(fn, ())
        worker.moveToThread(thread)
        thread.started.connect(worker.run)

        def finish(text):
            output_widget.setPlainText(text)
            thread.quit()

        def fail(message):
            output_widget.setPlainText(
                f"Could not complete the request.\n\n{message}\n\n"
                f"If this is about the API key, set GEMINI_API_KEY in your environment "
                f"and restart the application."
            )
            thread.quit()

        worker.done.connect(finish)
        worker.failed.connect(fail)
        thread.finished.connect(worker.deleteLater)
        self._ai_thread = thread
        self._ai_worker = worker
        thread.start()

    # ------------------------------------------------------------------
    # Call transcripts
    # ------------------------------------------------------------------

    def open_transcripts_tab(self):
        """Every call recording on file, with its transcript and translation.

        A transcript is a source, like an FIR or a CDR: the record of what
        was said. It is persisted and filed against a case, a person, or
        both. It is not an assertion, and nothing here writes to the ledger
        or the graph. The analyst reads the call and draws the link, which
        keeps a model's reading of noisy audio out of the evidence base.
        """
        existing = getattr(self, "_transcripts_tab", None)
        if self._tab_is_open(existing):
            self.tabs.setCurrentWidget(existing)
            self._populate_transcripts_table()
            return

        outer, layout = self._new_scroll_tab(
            "Call Transcripts",
            "An intercepted call is transcribed in the language it was spoken in — "
            "Hindi stays in Devanagari — and translated into English beside it, so "
            "both the words actually said and the words an English-reading officer "
            "can act on are on file. Speakers are numbered, never named: the model "
            "hears two voices and does not know whose they are. Attribution is the "
            "analyst's, by filing the recording against a case or a person."
        )

        row = QHBoxLayout()
        import_btn = QPushButton("Import recording…")
        import_btn.clicked.connect(self.import_call_recording)
        row.addWidget(import_btn)
        self.transcript_status = QLabel("")
        self.transcript_status.setObjectName("Note")
        row.addWidget(self.transcript_status)
        row.addStretch(1)
        holder = QWidget()
        holder.setLayout(row)
        layout.addWidget(holder)

        self._section_label(layout, "Recordings on file")
        self.transcripts_table = self._make_table(
            ["Recording", "Case", "Person", "Language", "Filed"],
            on_click=self._on_transcript_row_clicked,
            weights=[30, 16, 22, 16, 16],
        )
        layout.addWidget(self.transcripts_table)

        self._section_label(layout, "What the call is about")
        self.transcript_summary = QLabel("Select a recording above.")
        self.transcript_summary.setObjectName("Note")
        self.transcript_summary.setWordWrap(True)
        layout.addWidget(self.transcript_summary)

        panes = QHBoxLayout()
        left = QVBoxLayout()
        self.transcript_original_label = QLabel("Original")
        self.transcript_original_label.setObjectName("SectionLabel")
        self.transcript_original = QTextBrowser()
        self.transcript_original.setMinimumHeight(260)
        left.addWidget(self.transcript_original_label)
        left.addWidget(self.transcript_original)

        right = QVBoxLayout()
        english_label = QLabel("English translation")
        english_label.setObjectName("SectionLabel")
        self.transcript_english = QTextBrowser()
        self.transcript_english.setMinimumHeight(260)
        right.addWidget(english_label)
        right.addWidget(self.transcript_english)

        panes.addLayout(left, 1)
        panes.addLayout(right, 1)
        pane_holder = QWidget()
        pane_holder.setLayout(panes)
        layout.addWidget(pane_holder)

        layout.addStretch(1)
        self._transcripts_tab = outer
        self._show_tab(outer, "Transcripts")
        self._populate_transcripts_table()

    def _populate_transcripts_table(self):
        table = getattr(self, "transcripts_table", None)
        if table is None:
            return
        records = persistence.load_transcripts()
        self._transcript_records = records
        table.setRowCount(len(records))
        for row, rec in enumerate(records):
            values = [
                rec.get("title") or "Untitled recording",
                rec.get("case_no") or "—",
                rec.get("person") or "—",
                rec.get("language") or "Unknown",
                (rec.get("created_at") or "")[:10],
            ]
            for col, value in enumerate(values):
                table.setItem(row, col, QTableWidgetItem(str(value)))
        apply_single_line_cells(table)
        add_cell_tooltips(table)
        if not records and getattr(self, "transcript_summary", None) is not None:
            self.transcript_summary.setText(
                "No recordings on file yet. Import one to transcribe it.")

    def _on_transcript_row_clicked(self, row, _col=0):
        records = getattr(self, "_transcript_records", [])
        if not (0 <= row < len(records)):
            return
        rec = records[row]
        language = rec.get("language") or "Unknown"
        self.transcript_original_label.setText(f"Original — {language}")
        self.transcript_original.setPlainText(
            rec.get("transcript") or "(no transcript on file)")
        self.transcript_english.setPlainText(
            rec.get("translation") or "(no translation on file)")
        self.transcript_summary.setText(rec.get("summary") or "—")

    def import_call_recording(self):
        """Pick an audio file, say what it belongs to, then transcribe it.

        The call runs on a worker thread: a few minutes of audio is a long
        request, and a frozen window during a demo reads as a crash.
        """
        if not HAS_TRANSCRIPTION:
            QMessageBox.information(
                self, "Call Transcripts",
                "call_transcription.py isn't available next to this script.")
            return
        if not self._require_ai_configured():
            return

        path, _ = QFileDialog.getOpenFileName(
            self, "Import Call Recording", "", call_transcription.AUDIO_FILTER)
        if not path:
            return

        # entity_rows yields (name, role, fir_or_source) tuples, not dicts.
        people = sorted({name for name, _role, _source in roster.entity_rows(
            self.cases, self.unlinked_people, self.ingested_records)})
        dialog = CallRecordingDialog(
            os.path.splitext(os.path.basename(path))[0],
            self.engine.available_fir_numbers(), people, self)
        if dialog.exec_() != QDialog.Accepted:
            return
        meta = dialog.get_data()

        if getattr(self, "transcript_status", None) is not None:
            self.transcript_status.setText(
                "Transcribing… a long call can take a couple of minutes.")
        QApplication.setOverrideCursor(Qt.WaitCursor)

        thread = QThread(self)
        worker = _ResultWorker(call_transcription.transcribe_call, (path,))
        worker.moveToThread(thread)
        thread.started.connect(worker.run)

        def finish(result):
            QApplication.restoreOverrideCursor()
            record = dict(result)
            record.update({
                "title": meta["title"],
                "audio": persistence.save_recording(path, meta["title"]),
                "case_no": meta["case_no"],
                "person": meta["person"],
            })
            persistence.add_transcript(record)
            if getattr(self, "transcript_status", None) is not None:
                self.transcript_status.setText(
                    f"Transcribed — {record.get('language') or 'Unknown'}.")
            self._populate_transcripts_table()
            self.statusBar().showMessage(f"Transcribed {meta['title']}.", 5000)
            thread.quit()

        def fail(message):
            QApplication.restoreOverrideCursor()
            if getattr(self, "transcript_status", None) is not None:
                self.transcript_status.setText("")
            QMessageBox.critical(
                self, "Transcription failed",
                f"Could not transcribe that recording.\n\n{message}")
            thread.quit()

        worker.done.connect(finish)
        worker.failed.connect(fail)
        thread.finished.connect(worker.deleteLater)
        self._transcribe_thread = thread
        self._transcribe_worker = worker
        thread.start()

    # ------------------------------------------------------------------
    # OSINT: account enumeration
    # ------------------------------------------------------------------

    def open_osint_tab(self):
        """A console for account enumeration, with the hits collected beside it.

        The console is a log view with a prompt, not a shell: it accepts the
        handful of commands below and nothing else. The split gives each
        half a job: the left side shows the work happening across ~120
        sites, and the right side keeps the few results worth reading once
        the scrolling stops.
        """
        existing = getattr(self, "_osint_tab", None)
        if self._tab_is_open(existing):
            self.tabs.setCurrentWidget(existing)
            return

        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(12, 8, 12, 12)
        outer_layout.setSpacing(6)

        self._about_strip(
            outer_layout,
            "Each site is asked whether an address is already registered with it — the "
            "question its own password-reset form asks. Nothing is logged into and no "
            "third-party service is involved: the requests go from this machine to the "
            "sites themselves. A hit means the address is in use there, which is a lead, "
            "not proof of who was using it."
        )

        split = QSplitter(Qt.Horizontal)

        # ---- left: the console -----------------------------------------
        console_side = QWidget()
        console_layout = QVBoxLayout(console_side)
        console_layout.setContentsMargins(0, 0, 0, 0)
        console_layout.setSpacing(0)

        self.osint_console = QPlainTextEdit()
        self.osint_console.setReadOnly(True)
        self.osint_console.setFont(mono_font())
        self.osint_console.setFrameShape(QFrame.NoFrame)
        self.osint_console.setStyleSheet(
            f"background-color: {P.CANVAS_BG}; color: {P.SUBTEXT}; "
            f"border: 1px solid {P.BORDER}; border-bottom: none; padding: 8px;")
        console_layout.addWidget(self.osint_console, 1)

        prompt_row = QWidget()
        prompt_layout = QHBoxLayout(prompt_row)
        prompt_layout.setContentsMargins(8, 0, 8, 0)
        prompt_layout.setSpacing(6)
        prompt_row.setStyleSheet(
            f"background-color: {P.CANVAS_BG}; border: 1px solid {P.BORDER}; "
            f"border-top: none;")
        caret = QLabel("&gt;")
        caret.setTextFormat(Qt.RichText)
        caret.setFont(mono_font())
        caret.setStyleSheet(f"color: {OSINT_GREEN}; padding: 6px 0;")
        self.osint_input = QLineEdit()
        self.osint_input.setFont(mono_font())
        self.osint_input.setFrame(False)
        self.osint_input.setPlaceholderText("scan someone@example.com    (try: help)")
        self.osint_input.setStyleSheet(
            f"background: transparent; color: {P.TEXT}; padding: 6px 0;")
        self.osint_input.returnPressed.connect(self._osint_submit)
        prompt_layout.addWidget(caret)
        prompt_layout.addWidget(self.osint_input, 1)
        console_layout.addWidget(prompt_row)

        # ---- right: what was found --------------------------------------
        panel = QWidget()
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(10, 0, 0, 0)
        panel_layout.setSpacing(6)

        self.osint_target = QLabel("No target")
        self.osint_target.setObjectName("SectionLabel")
        self.osint_target.setWordWrap(True)
        panel_layout.addWidget(self.osint_target)

        self.osint_count = QLabel("—")
        self.osint_count.setObjectName("Note")
        panel_layout.addWidget(self.osint_count)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        holder = QWidget()
        self.osint_hits_layout = QVBoxLayout(holder)
        self.osint_hits_layout.setContentsMargins(0, 0, 0, 0)
        self.osint_hits_layout.setSpacing(6)
        self.osint_hits_layout.addStretch(1)
        scroll.setWidget(holder)
        panel_layout.addWidget(scroll, 1)

        split.addWidget(console_side)
        split.addWidget(panel)
        split.setStretchFactor(0, 7)
        split.setStretchFactor(1, 3)
        split.setSizes([700, 300])
        outer_layout.addWidget(split, 1)

        self._osint_tab = outer
        self._osint_queue = deque()
        self._osint_found = 0
        self._osint_checked = 0
        self._osint_timer = QTimer(self)
        self._osint_timer.setInterval(55)   # paced so the log stays readable
        self._osint_timer.timeout.connect(self._osint_drain)

        self._show_tab(outer, "OSINT")
        self._osint_write("account enumeration console", OSINT_DIM)
        self._osint_write("type 'help' for commands", OSINT_DIM)
        self.osint_input.setFocus()

    # -- console plumbing -------------------------------------------------

    def _osint_write(self, text, colour=None):
        """One line into the console. Colour is a hex string or None."""
        console = getattr(self, "osint_console", None)
        if console is None:
            return
        safe = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        colour = colour or P.SUBTEXT
        console.appendHtml(f'<span style="color:{colour};">{safe}</span>')
        console.verticalScrollBar().setValue(
            console.verticalScrollBar().maximum())

    def _osint_submit(self):
        raw = self.osint_input.text().strip()
        if not raw:
            return
        self.osint_input.clear()
        self._osint_write(f"> {raw}", P.TEXT)

        command, _, argument = raw.partition(" ")
        command = command.lower()
        argument = argument.strip()

        if command == "help":
            for line in (
                "scan <email>     check ~116 sites for accounts on that address",
                "  --all-sites    also check the adult sites held back by default",
                "clear            empty the console",
                "help             this list",
            ):
                self._osint_write("  " + line, OSINT_DIM)
        elif command == "clear":
            self.osint_console.clear()
        elif command == "scan":
            include_adult = "--all-sites" in argument
            target = argument.replace("--all-sites", "").strip()
            self._osint_start_scan(target, include_adult)
        else:
            self._osint_write(f"unknown command: {command}", OSINT_RED)

    def _osint_start_scan(self, email, include_adult=False):
        if not HAS_OSINT:
            self._osint_write(
                "osint.py is not available (pip install holehe).", OSINT_RED)
            return
        if "@" not in email or "." not in email.split("@")[-1]:
            self._osint_write("usage: scan <email>", OSINT_RED)
            return
        if getattr(self, "_osint_thread", None) is not None:
            self._osint_write("a scan is already running.", OSINT_AMBER)
            return

        # reset the panel for the new target
        self.osint_target.setText(email)
        self.osint_count.setText("scanning…")
        self._osint_clear_hits()
        self._osint_queue.clear()
        self._osint_found = 0
        self._osint_checked = 0

        self._osint_write(f"[*] target {email}", OSINT_DIM)

        thread = QThread(self)
        worker = _OsintWorker(email, include_adult)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.listed.connect(self._osint_on_listed)
        worker.result.connect(self._osint_on_result)
        worker.finished_ok.connect(self._osint_on_finished)
        worker.failed.connect(self._osint_on_failed)
        thread.finished.connect(worker.deleteLater)
        self._osint_thread = thread
        self._osint_worker = worker
        self._osint_timer.start()
        thread.start()

    def _osint_on_listed(self, names):
        self._osint_write(f"[*] {len(names)} modules loaded", OSINT_DIM)

    def _osint_on_result(self, row):
        # Queued rather than rendered: ~120 sites answer within seconds and
        # in bursts, which would blur past unreadably. The timer drains this
        # at a legible pace; the scan itself is not slowed.
        self._osint_queue.append(row)

    def _osint_drain(self):
        if not self._osint_queue:
            if getattr(self, "_osint_thread", None) is None:
                self._osint_timer.stop()
            return
        row = self._osint_queue.popleft()
        self._osint_checked += 1
        name = row.get("name") or "?"
        if row.get("rate_limited"):
            self._osint_write(f"[x] {name}  rate limited", OSINT_AMBER)
        elif row.get("exists"):
            self._osint_found += 1
            self._osint_write(f"[+] {name}  FOUND", OSINT_GREEN)
            self._osint_add_hit(row)
        else:
            self._osint_write(f"[-] {name}", OSINT_DIM)
        self.osint_count.setText(
            f"{self._osint_found} found / {self._osint_checked} checked")

    def _osint_clear_hits(self):
        layout = getattr(self, "osint_hits_layout", None)
        if layout is None:
            return
        while layout.count() > 1:            # keep the trailing stretch
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _osint_add_hit(self, row):
        card = QFrame()
        card.setStyleSheet(
            f"background-color: {P.ELEVATED}; border: 1px solid {P.BORDER}; "
            f"border-radius: 3px;")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 6, 8, 6)
        card_layout.setSpacing(2)

        title = QLabel(row.get("name") or "?")
        title.setStyleSheet(f"color: {P.TEXT}; font-weight: 600; border: none;")
        card_layout.addWidget(title)

        domain = row.get("domain") or ""
        if domain:
            sub = QLabel(domain)
            sub.setFont(mono_font())
            sub.setStyleSheet(f"color: {P.TEXT_FAINT}; border: none;")
            card_layout.addWidget(sub)

        # A masked recovery address or phone is the part of a hit that is
        # actually a lead, so it is shown rather than folded away.
        for label, value in (("recovery", row.get("recovery_email")),
                             ("phone", row.get("recovery_phone"))):
            if value:
                extra = QLabel(f"{label}: {value}")
                extra.setWordWrap(True)
                extra.setStyleSheet(f"color: {OSINT_AMBER}; border: none;")
                card_layout.addWidget(extra)

        self.osint_hits_layout.insertWidget(
            self.osint_hits_layout.count() - 1, card)

    def _osint_on_finished(self, rows):
        # Stop the thread's event loop before dropping the reference: a
        # QThread garbage-collected while still running takes the process
        # with it, and it is not an exception Python can catch.
        thread = self._osint_thread
        self._osint_thread = None
        if thread is not None:
            thread.quit()
        found = sum(1 for r in rows if r.get("exists"))
        self._osint_pending_summary = (len(rows), found)
        QTimer.singleShot(200, self._osint_summarise)

    def _osint_summarise(self):
        if self._osint_queue:                 # let the log catch up first
            QTimer.singleShot(200, self._osint_summarise)
            return
        total, found = getattr(self, "_osint_pending_summary", (0, 0))
        self._osint_write("", None)
        self._osint_write(
            f"[*] {total} sites checked — {found} account(s) found",
            OSINT_GREEN if found else OSINT_DIM)
        self.osint_count.setText(f"{found} found / {total} checked")
        self._osint_timer.stop()

    def _osint_on_failed(self, message):
        thread = self._osint_thread
        self._osint_thread = None
        if thread is not None:
            thread.quit()
        self._osint_timer.stop()
        self._osint_write(f"[!] scan failed: {message}", OSINT_RED)
        self.osint_count.setText("scan failed")
