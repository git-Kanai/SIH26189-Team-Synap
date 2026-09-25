"""
Canvas furniture: the vertical tool rail and the minimap overlay.

Neither comes from Qt. A bare `QGraphicsView` presents the network as a
picture; a tool rail down one edge and a minimap in the corner present it as
a workspace with controls on it.

The minimap has a functional job as well. The scene is padded far beyond the
cards (`SCENE_PAD`) so panning always has somewhere to go, which makes it
possible to drag off into empty space and lose the network. Double-click
refits; the minimap keeps the network's extent and the current position in it
visible without needing that.
"""

from PyQt5.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QToolButton, QGraphicsView, QLabel,
    QButtonGroup, QSizePolicy,
)
from PyQt5.QtCore import Qt, QSize, QRectF, QObject, pyqtSignal
from PyQt5.QtGui import QPainter, QColor, QPen, QBrush

import icons
from style import P


class ToolRail(QFrame):
    """A narrow vertical strip of icon-only tools down the canvas edge.

    Icon-only to hold the rail to about 30px of width. Every button carries a
    tooltip, and every tool on it also appears in the ribbon and the command
    palette, so the rail is an accelerator and not the sole route to
    anything.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ToolRail")
        # 38, not 30. The rail's glyphs were 17px in 24px buttons, below a
        # comfortable pointer target and too small to identify at a glance.
        self.setFixedWidth(38)
        column = QVBoxLayout(self)
        column.setContentsMargins(3, 4, 3, 4)
        column.setSpacing(1)
        self._column = column
        self._groups = {}

    def add(self, action, group=None):
        """Add a tool. `group` makes membership mutually exclusive."""
        button = QToolButton(self)
        button.setDefaultAction(action)
        button.setObjectName("RailButton")
        button.setIconSize(QSize(20, 20))
        button.setFixedSize(30, 30)
        button.setCursor(Qt.PointingHandCursor)
        self._column.addWidget(button, 0, Qt.AlignHCenter)
        if group is not None:
            if group not in self._groups:
                holder = QButtonGroup(self)
                holder.setExclusive(True)
                self._groups[group] = holder
            self._groups[group].addButton(button)
        return button

    def separator(self):
        line = QFrame(self)
        line.setObjectName("RailDivider")
        line.setFrameShape(QFrame.HLine)
        line.setFixedHeight(1)
        self._column.addWidget(line)
        self._column.addSpacing(2)
        return line

    def stretch(self):
        self._column.addStretch(1)


class MiniMap(QGraphicsView):
    """A whole-network thumbnail with the current viewport drawn on it.

    It renders the same `QGraphicsScene` as the main canvas rather than a
    copy, so it cannot drift out of sync with what is on screen. Interaction
    is limited to recentring the main view; selecting or dragging items here
    would only duplicate the canvas.
    """

    navigated = pyqtSignal(object)      # scene QPointF to centre the main view on

    def __init__(self, scene, source_view, parent=None):
        super().__init__(scene, parent)
        self.setObjectName("MiniMap")
        self._source = source_view
        self.setRenderHints(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setInteractive(False)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setFixedSize(208, 148)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setToolTip("Whole network. Click or drag to move the view.")
        self._needs_fit = True

    # -- rendering ---------------------------------------------------------

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor(P.CANVAS_BG))

    def drawForeground(self, painter, rect):
        """Dim everything outside the main view's visible rect.

        A bright outline over a dimmed remainder locates the viewport at a
        glance; a bare rectangle outline on a busy thumbnail does not.
        """
        super().drawForeground(painter, rect)
        if self._source is None:
            return
        visible = self._source.mapToScene(self._source.viewport().rect()).boundingRect()
        if visible.isNull():
            return

        shade = QColor(P.CANVAS_BG)
        shade.setAlphaF(0.62)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(shade))
        # four bands around the viewport rect, clipped to what is being painted
        for band in (
            QRectF(rect.left(), rect.top(), rect.width(), max(0.0, visible.top() - rect.top())),
            QRectF(rect.left(), visible.bottom(), rect.width(),
                   max(0.0, rect.bottom() - visible.bottom())),
            QRectF(rect.left(), visible.top(), max(0.0, visible.left() - rect.left()),
                   visible.height()),
            QRectF(visible.right(), visible.top(),
                   max(0.0, rect.right() - visible.right()), visible.height()),
        ):
            if band.isValid():
                painter.drawRect(band)

        pen = QPen(QColor(P.ACCENT), 0)
        pen.setCosmetic(True)
        pen.setWidth(2)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(visible)

    # -- interaction -------------------------------------------------------

    def _navigate(self, event):
        self.navigated.emit(self.mapToScene(event.pos()))

    def mousePressEvent(self, event):
        self._navigate(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            self._navigate(event)

    def wheelEvent(self, event):
        event.ignore()      # the minimap's own zoom would be meaningless

    def refit(self):
        """Re-fit to the network's extent. Call after the scene is rebuilt.

        Deferred the same way the main canvas defers its fit, and for the same
        reason: the graph tab is built before it is ever shown, so a fit
        requested then measures against a viewport with no geometry and leaves
        the minimap at a nonsense zoom, showing two cards at full size
        instead of the whole network.
        """
        bounds = self.scene().itemsBoundingRect()
        if bounds.isNull():
            return
        if not self.isVisible() or self.viewport().width() <= 1:
            self._needs_fit = True
            return
        margin = max(bounds.width(), bounds.height()) * 0.04
        self.fitInView(bounds.adjusted(-margin, -margin, margin, margin),
                       Qt.KeepAspectRatio)
        self._needs_fit = False
        self.viewport().update()

    def showEvent(self, event):
        super().showEvent(event)
        if self._needs_fit:
            self.refit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._needs_fit:
            self.refit()


class CanvasOverlay(QObject):
    """Stacks floating furniture against the bottom-right corner of a view.

    A QObject, not a container widget. A single parent QWidget holding a
    layout renders as a slab of garbage pixels over the canvas: a child
    widget that neither fills its background nor paints anything leaves its
    backing store uninitialised, and WA_TranslucentBackground only makes a
    top-level window transparent, not a child. Each overlay is parented
    straight onto the view and positioned here instead, and a
    `QGraphicsView` has no layout to compete with.
    """

    def __init__(self, host, margin=12, spacing=4):
        super().__init__(host)
        self._host = host
        self._margin = margin
        self._spacing = spacing
        self._widgets = []          # (widget, corner)
        host.installEventFilter(self)

    def add(self, widget, corner="right"):
        """Anchor a widget to the bottom-'right' or bottom-'left' corner."""
        widget.setParent(self._host)
        widget.show()
        self._widgets.append((widget, corner))
        self.reposition()
        return widget

    def eventFilter(self, obj, event):
        if obj is self._host and event.type() in (event.Resize, event.Show):
            self.reposition()
        return False

    def reposition(self):
        """Stack upward from each bottom corner, in the order widgets were added."""
        host = self._host
        bottoms = {"right": host.height() - self._margin,
                   "left": host.height() - self._margin}
        for widget, corner in reversed(self._widgets):
            # Re-measure first. A widget added before the global stylesheet
            # is applied was sized against the wrong font and padding: the
            # evidence legend was laid out at its unstyled width and
            # rendered with its last line cut off. adjustSize() is a no-op
            # on anything with a fixed size, so it is safe for all of them.
            widget.adjustSize()
            x = (self._margin if corner == "left"
                 else host.width() - widget.width() - self._margin)
            widget.move(x, bottoms[corner] - widget.height())
            widget.raise_()
            bottoms[corner] -= widget.height() + self._spacing


class ZoomBadge(QLabel):
    """Current zoom percentage, bottom-right under the minimap."""

    def __init__(self, parent=None):
        super().__init__("100%", parent)
        self.setObjectName("ZoomBadge")
        self.setAlignment(Qt.AlignCenter)
        self.setFixedHeight(21)
        self.setMinimumWidth(60)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def set_scale(self, scale):
        self.setText(f"{round(scale * 100)}%")
