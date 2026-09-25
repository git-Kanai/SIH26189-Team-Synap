"""
Movement & Meetings: what the tower data says about who was physically where.

An earlier version drew a geographic scatter plot ("Case Map"), removed because
it could not be read. With no basemap, no labels and no scale it was coloured
dots on white, and the detail that mattered, two phones 15 m and 5 minutes
apart, collapsed into a single dot with the connecting line hidden behind it.

The replacement renders a finding at the resolution the finding lives at. A
co-location is two people, one tower, a few minutes apart, so the detail view is
a minute-scale strip showing exactly those two pings, labelled in place, and
never draws more than a handful of points.

Geography stays as text (tower id and coordinates) rather than as a picture. A
cell tower covers an area, so "same tower" means "same neighbourhood", not a dot
on a street.
"""

import zlib
from datetime import timedelta

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView, QSizePolicy,
)
from PyQt5.QtCore import Qt, QRectF, QPointF
from PyQt5.QtGui import QColor, QPen, QBrush, QPainter, QFont

from style import (
    P, apply_table_density, apply_single_line_cells, add_cell_tooltips,
    apply_column_weights,
)

COLOCATION_COLOR = "#c026d3"
DOT_RADIUS = 7
STRIP_HEIGHT = 190

_PALETTE = [
    "#e03131", "#2f9e44", "#1971c2", "#f08c00", "#9c36b5",
    "#0c8599", "#e8590c", "#5c940d", "#c2255c", "#5f3dc4",
]


def entity_color(name):
    """Stable per-person colour. Python's hash() is salted per process, so
    using it here would repaint everyone a different colour on every restart."""
    digest = zlib.crc32((name or "").encode("utf-8"))
    return _PALETTE[digest % len(_PALETTE)]


class EncounterStrip(QWidget):
    """One encounter, drawn at minute resolution.

    Layout is computed separately from painting (see layout_for()) so it can
    be asserted on in tests. This environment's offscreen Qt platform
    renders no text at all, so a screenshot cannot check a labelled chart.
    """

    GUTTER = 150
    RIGHT_PAD = 90
    TOP = 46
    ROW_GAP = 42

    def __init__(self, parent=None):
        super().__init__(parent)
        self._event = None
        self.setMinimumHeight(STRIP_HEIGHT)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_encounter(self, event):
        self._event = event
        self.update()

    def layout_for(self, width):
        """Positions of everything drawn, for a given widget width."""
        event = self._event
        if event is None:
            return None

        track_x0 = self.GUTTER
        track_x1 = max(track_x0 + 40, width - self.RIGHT_PAD)

        start, end = event["time_a"], event["time_b"]
        if end < start:
            start, end = end, start
        # Identical timestamps would give a zero-width axis; a minute floor also
        # stops a 30-second gap from rendering as two touching dots.
        span = max((end - start).total_seconds(), 60.0)
        pad = span * 0.35
        axis_start = start - timedelta(seconds=pad)
        axis_span = span + 2 * pad

        def x_for(when):
            frac = (when - axis_start).total_seconds() / axis_span
            return track_x0 + frac * (track_x1 - track_x0)

        rows = []
        for index, (name, when) in enumerate(
            ((event["a"], event["time_a"]), (event["b"], event["time_b"]))
        ):
            rows.append({
                "name": name,
                "color": entity_color(name),
                "y": self.TOP + index * self.ROW_GAP,
                "x": x_for(when),
                "time_label": when.strftime("%H:%M"),
            })

        return {
            "track_x0": track_x0,
            "track_x1": track_x1,
            "rows": rows,
            "bracket": {
                "x0": min(r["x"] for r in rows),
                "x1": max(r["x"] for r in rows),
                "y": self.TOP + len(rows) * self.ROW_GAP - 6,
                "label": (f"{event['gap_minutes']:.0f} min apart"
                          f"  ·  {event['distance_km'] * 1000:.0f} m apart"),
            },
            "header": (f"Tower {event['tower_id'] or 'unknown'}"
                       f"  ·  {event['time_a'].strftime('%d %b %Y')}"),
        }

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(P.PANEL_BG))

        if self._event is None:
            painter.setPen(QColor(P.SUBTEXT))
            painter.drawText(self.rect(), Qt.AlignCenter,
                             "Select a meeting above to see exactly what happened.")
            painter.end()
            return

        layout = self.layout_for(self.width())

        header_font = QFont(painter.font())
        header_font.setBold(True)
        header_font.setPointSizeF(10.0)
        painter.setFont(header_font)
        painter.setPen(QColor(P.TEXT))
        painter.drawText(14, 26, layout["header"])

        normal_font = QFont(painter.font())
        normal_font.setBold(False)
        normal_font.setPointSizeF(9.0)

        for row in layout["rows"]:
            painter.setFont(normal_font)

            # the person's own track line
            track_pen = QPen(QColor(P.BORDER), 1.0, Qt.DashLine)
            painter.setPen(track_pen)
            painter.drawLine(int(layout["track_x0"]), int(row["y"]),
                             int(layout["track_x1"]), int(row["y"]))

            painter.setPen(QColor(P.TEXT))
            painter.drawText(QRectF(8, row["y"] - 11, self.GUTTER - 18, 22),
                             Qt.AlignRight | Qt.AlignVCenter, row["name"])

            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor(row["color"])))
            painter.drawEllipse(QPointF(row["x"], row["y"]), DOT_RADIUS, DOT_RADIUS)

            painter.setPen(QColor(P.SUBTEXT))
            painter.setBrush(Qt.NoBrush)
            painter.drawText(QRectF(row["x"] + 12, row["y"] - 11, 70, 22),
                             Qt.AlignLeft | Qt.AlignVCenter, row["time_label"])

        bracket = layout["bracket"]
        pen = QPen(QColor(COLOCATION_COLOR), 1.6)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        top = layout["rows"][0]["y"]
        painter.drawLine(int(bracket["x0"]), int(top), int(bracket["x0"]), int(bracket["y"]))
        painter.drawLine(int(bracket["x1"]), int(top), int(bracket["x1"]), int(bracket["y"]))
        painter.drawLine(int(bracket["x0"]), int(bracket["y"]),
                         int(bracket["x1"]), int(bracket["y"]))

        painter.setPen(QColor(COLOCATION_COLOR))
        painter.drawText(QRectF(bracket["x0"] - 60, bracket["y"] + 4,
                                max(140.0, bracket["x1"] - bracket["x0"] + 120), 20),
                         Qt.AlignCenter, bracket["label"])
        painter.end()


class MovementViewMixin:
    """Mixed into MainWindow; see fir_network_gui_modern.py."""

    def open_movement_tab(self):
        if self._tab_is_open(getattr(self, "_movement_tab", None)):
            self.tabs.setCurrentWidget(self._movement_tab)
            self._populate_movement()
            return

        # same scrolling shell as the other intelligence tabs; without it the
        # strip and both tables get squeezed into a few pixels each
        panel, layout = self._new_scroll_tab(
            "Movement & Meetings",
            "Where phone records place people, and who was in the same place at the same "
            "time. A tower covers a neighbourhood, so “same tower” means nearby, "
            "not a precise spot — and only the caller of each record is located, never "
            "the person they rang."
        )

        self.movement_hint = QLabel()
        self.movement_hint.setWordWrap(True)
        self.movement_hint.setStyleSheet(
            f"background: {P.SELECT_BG}; border: 1px solid {P.TIER_SINGLE}; border-radius: 3px; "
            f"padding: 8px 12px; color: {P.TEXT}; margin: 6px 0;")
        self.movement_hint.hide()
        layout.addWidget(self.movement_hint)

        findings = QLabel("Possible undocumented meetings")
        findings.setStyleSheet("font-weight: 700; margin-top: 8px;")
        layout.addWidget(findings)
        explain = QLabel(
            "Two people placed near each other with no call, transaction or shared case "
            "linking them. Select one to see it in detail."
        )
        explain.setStyleSheet(f"color: {P.SUBTEXT};")
        explain.setWordWrap(True)
        layout.addWidget(explain)

        self.colocation_table = QTableWidget()
        self.colocation_table.setColumnCount(6)
        self.colocation_table.setHorizontalHeaderLabels(
            ["Person A", "Person B", "When", "Apart", "Time gap", "Tower"])
        self.colocation_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.colocation_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        apply_table_density(self.colocation_table)
        apply_single_line_cells(self.colocation_table)
        # Names run long, a distance and a gap do not.
        apply_column_weights(self.colocation_table, [22, 22, 21, 11, 11, 13])
        self.colocation_table.setMinimumHeight(140)
        self.colocation_table.setMaximumHeight(220)
        self.colocation_table.cellClicked.connect(self._on_colocation_row_clicked)
        layout.addWidget(self.colocation_table)

        self.encounter_strip = EncounterStrip()
        self.encounter_strip.setStyleSheet(
            f"border: 1px solid {P.BORDER}; border-radius: 3px; background: {P.PANEL_BG};")
        layout.addWidget(self.encounter_strip)

        activity = QLabel("All located phone activity")
        activity.setStyleSheet("font-weight: 700; margin-top: 10px;")
        layout.addWidget(activity)

        self.activity_table = QTableWidget()
        self.activity_table.setColumnCount(4)
        self.activity_table.setHorizontalHeaderLabels(
            ["Person", "When", "Tower", "Source"])
        self.activity_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.activity_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        apply_table_density(self.activity_table)
        apply_single_line_cells(self.activity_table)
        apply_column_weights(self.activity_table, [26, 26, 18, 30])
        self.activity_table.setMinimumHeight(180)
        self.activity_table.setMaximumHeight(260)
        layout.addWidget(self.activity_table)
        layout.addStretch(1)

        self._movement_tab = panel
        self._show_tab(panel, "Movement")
        self._populate_movement()

    def _populate_movement(self):
        pings = self.engine.location_pings if getattr(self, "engine", None) else []
        encounters = self.engine.notable_colocations if getattr(self, "engine", None) else []
        self._movement_encounters = encounters

        if not pings:
            self.movement_hint.setText(
                "No phone location data has been imported yet, so there is nothing to place "
                "on a timeline. Import a CDR source whose file includes tower_id, tower_lat "
                "and tower_lon columns — information/cdr_tower_sample.csv is a worked "
                "example — via File → Import Data Source."
            )
            self.movement_hint.show()
        elif not encounters:
            self.movement_hint.setText(
                f"{len(pings)} located call(s) found, but no undocumented meetings: everyone "
                f"who shared a tower already has a call, transaction or shared case linking "
                f"them, so their being in the same place is already explained."
            )
            self.movement_hint.show()
        else:
            self.movement_hint.hide()

        self.colocation_table.setRowCount(len(encounters))
        for row, event in enumerate(encounters):
            cells = [
                event["a"], event["b"],
                event["time_a"].strftime("%Y-%m-%d %H:%M"),
                f"{event['distance_km'] * 1000:.0f} m",
                f"{event['gap_minutes']:.0f} min",
                str(event["tower_id"] or "unknown"),
            ]
            for column, value in enumerate(cells):
                self.colocation_table.setItem(row, column, QTableWidgetItem(value))
        # timestamp, distance, gap and tower id are all identifiers or figures
        self._mono_columns(self.colocation_table, (2, 3, 4, 5), align_right=(3, 4))
        add_cell_tooltips(self.colocation_table)

        self.activity_table.setRowCount(len(pings))
        for row, ping in enumerate(sorted(pings, key=lambda p: p["time"])):
            cells = [
                ping["entity"],
                ping["time"].strftime("%Y-%m-%d %H:%M"),
                str(ping["tower_id"] or "unknown"),
                ping["source_file"],
            ]
            for column, value in enumerate(cells):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setForeground(QColor(entity_color(ping["entity"])))
                self.activity_table.setItem(row, column, item)
        self._mono_columns(self.activity_table, (1, 2, 3))
        add_cell_tooltips(self.activity_table)

        if encounters:
            self.colocation_table.selectRow(0)
            self.encounter_strip.set_encounter(encounters[0])
        else:
            self.encounter_strip.set_encounter(None)

    def _on_colocation_row_clicked(self, row, _column):
        encounters = getattr(self, "_movement_encounters", [])
        if 0 <= row < len(encounters):
            self.encounter_strip.set_encounter(encounters[row])
