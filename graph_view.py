"""
Interactive graph canvas: a QGraphicsScene of draggable entity "cards"
(photo area on top at passport ratio, name band along the bottom) joined
by lines.

Qt owns the interaction here: cards are movable/selectable QGraphicsItems,
so hit-testing, dragging and selection are handled by the scene graph
rather than by hand; the view pans via ScrollHandDrag and zooms around the
cursor via its transformation anchor. That replaces the previous
matplotlib implementation, which had to reimplement all of it against
data coordinates: bounding-box hit-testing, drag offsets, pan math,
manual edge-line updates, and a workaround for imshow() resetting the
axes aspect ratio. Same gestures, no matplotlib dependency.

GraphViewMixin is mixed into MainWindow (see fir_network_gui_modern.py)
and reaches the same self.graph / self.photos / self.manual_links state
MainWindow already owns, so ownership of that state is unchanged.
"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QInputDialog, QSlider, QCheckBox,
    QGraphicsScene, QGraphicsView, QGraphicsItem, QGraphicsLineItem,
    QToolButton, QMenu, QWidgetAction, QFrame, QSizePolicy, QAction,
)
from PyQt5.QtCore import Qt, QRectF, QLineF, QPointF
from PyQt5.QtGui import (
    QColor, QPen, QBrush, QPainter, QPixmap, QFont, QFontMetricsF,
    QPainterPath, QPainterPathStroker, QLinearGradient,
)

import icons
import graph_layouts
from canvas_widgets import ToolRail, MiniMap, CanvasOverlay, ZoomBadge
from style import P, PASSPORT_ASPECT
from graph_model import HAS_GRAPH_LIBS
from core import caserefs, navigation

if HAS_GRAPH_LIBS:
    import networkx as nx


# Card geometry, in scene units.
#
# The card is a photo block with an identity band beneath it: photo area on
# top at the passport ratio, then the name and a line of network detail. A
# brief attempt at replacing this with a small horizontal "contact chip" was
# reverted: the block is what gives the canvas visual mass, and a canvas of
# thin chips reads like a diagram rather than a case board.
#
# Its two real weaknesses are fixed rather than designed around. An entity with
# no photo (the normal case) no longer renders as an empty frame: the photo
# area is filled with the person's initials on a type-tinted ground. And the
# card widens to fit the name instead of eliding every real one to "Rakesh ...".
# Card detail geometry. Everything here is a multiple of 4. The whole app is
# on a 4px rhythm, and the canvas is the one surface where a stray 3px gap is
# visible against a hundred repetitions of the same object.
CARD_RADIUS = 4
SPINE_W = 3          # the type-coloured edge; not on the grid, it is a rule
BAND_PAD = 8

# The card grew with the type on it. NODE_MAX_W must stay BELOW NODE_H or a
# long name turns the card landscape, and a canvas of landscape cards is the
# "contact chip" look that was already tried and rejected. The block is what
# gives the canvas its visual mass.
NODE_BASE_W = 120
PHOTO_H = round(NODE_BASE_W / PASSPORT_ASPECT)   # passport ratio at the base width
BAND_H = 48
NODE_H = PHOTO_H + BAND_H
NODE_MIN_W = NODE_BASE_W
NODE_MAX_W = 190

# spring_layout returns coordinates in a roughly [-1, 1] box; these scale it up
# to card-sized scene units. The two axes are spread differently on purpose:
# the panel is much wider than it is tall, so a square layout gets fitted to
# the panel's height and leaves the width empty, shrinking every card.
# Deliberately absolute, not multiples of the card. Expressing them as card
# multiples coupled two independent things, and changing the card geometry then
# silently broke the layout twice: once scattering the network so far that
# fitting it shrank every name to nothing, once piling the cards on top of each
# other. spring_layout returns roughly [-1, 1], and neighbouring nodes land
# about 0.3 apart, so these need to be ~3x the card size to clear it.
# Scaled with the card (104->120 wide, 170->196 tall, about 1.15x) so the
# network keeps the same relative density. The legibility win comes from the
# type being larger *relative to the card*, not from spreading things further
# apart. Growing both by the same factor leaves the fitted zoom unchanged.
LAYOUT_SPREAD_X = 580
LAYOUT_SPREAD_Y = 460

# breathing room around the network when fitting it into the view
FIT_MARGIN = NODE_H * 1.2

# How far a selection's emphasis reaches. Selecting a node lifts it and its
# direct contacts and fades everything else, so a dense graph stays readable
# instead of collapsing into the hairball that killed the old case map.
DIM_OPACITY = 0.22

# Empty canvas kept around the network on every side. Panning is scrolling,
# so if the scene were only as big as the cards there would be nothing to
# scroll, so dragging empty space does nothing until zoomed in far
# enough for the network to overflow the viewport. This gives the canvas room
# to be dragged around freely at any zoom.
SCENE_PAD = 3000

# a press that travels further than this is a drag, not a click
CLICK_SLOP = 3.0


def edge_style(tier):
    """How much visual weight a link carries is how much evidence backs it.

    Corroborated (independent sources agreeing) is solid and bright; a single
    unverified claim is thin and dashed; a prediction is dotted and violet so
    it never reads as evidence. Colours come from the palette so the canvas
    follows the theme. See core/assertions.py for how tiers are assigned.
    """
    return {
        "corroborated":  {"color": P.EDGE_CORROBORATED, "width": 2.2, "dash": Qt.SolidLine},
        "single_source": {"color": P.EDGE_SINGLE, "width": 1.3, "dash": Qt.DashLine},
        "hypothesis":    {"color": P.EDGE_HYPOTHESIS, "width": 1.3, "dash": Qt.DotLine},
    }.get(tier, {"color": P.EDGE_SINGLE, "width": 1.3, "dash": Qt.DashLine})


def initials(name):
    """Two letters for the avatar. A person with no photo on file is the
    normal case, so this is what most cards actually show."""
    parts = [p for p in str(name).replace(".", " ").split() if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


class EdgeItem(QGraphicsLineItem):
    """A line between two cards, redrawn in place whenever either end
    moves (see NodeItem.itemChange) instead of rebuilding the scene.

    Styled by how much evidence backs the link, and clickable so the analyst
    can go straight from a line on the canvas to the claims behind it."""

    def __init__(self, source_item, dest_item, u=None, v=None, data=None, on_click=None):
        super().__init__()
        self.source_item = source_item
        self.dest_item = dest_item
        self.u = u
        self.v = v
        self.data = data or {}
        self._on_click = on_click
        self._press_scene_pos = None

        tier = self.data.get("tier", "single_source")
        style = edge_style(tier)
        color = style["color"]
        if self.data.get("verification") == "confirmed":
            color = P.EDGE_VERIFIED

        self._base_color = QColor(color)
        self._base_width = style["width"]
        self._dash = style["dash"]
        self._emphasis = "normal"
        self._apply_pen()
        self.setZValue(-1)      # under the cards

        tooltip = f"{u} — {v}"
        if tier == "hypothesis":
            tooltip += "\nPredicted link — no evidence on record"
        else:
            tooltip += (f"\n{self.data.get('relation', 'linked')}"
                        f"\nConfidence {self.data.get('confidence', 0):.2f}"
                        f" from {self.data.get('source_count', 0)} source(s)")
        tooltip += "\nClick to see the evidence"
        self.setToolTip(tooltip)
        self.setAcceptedMouseButtons(Qt.LeftButton)

        source_item.edges.append(self)
        dest_item.edges.append(self)
        self.adjust()

    def _apply_pen(self):
        color = QColor(self._base_color)
        width = self._base_width
        if self._emphasis == "dim":
            color.setAlphaF(DIM_OPACITY)
        elif self._emphasis == "focus":
            color = QColor(P.ACCENT)
            width = self._base_width + 1.0
        pen = QPen(color, width)
        pen.setStyle(self._dash)
        pen.setCosmetic(True)   # constant on-screen width at any zoom
        self.setPen(pen)

    def set_emphasis(self, emphasis):
        """'normal', 'focus' (touches the selected node) or 'dim'."""
        if emphasis != self._emphasis:
            self._emphasis = emphasis
            self._apply_pen()
            self.update()

    def adjust(self):
        """Snap the line back to its two endpoints' centers."""
        self.setLine(QLineF(self.source_item.pos(), self.dest_item.pos()))

    def shape(self):
        """A hairline is nearly impossible to click, so the pickable area is a
        fattened stroke around the line rather than the line itself."""
        path = QPainterPath()
        path.moveTo(self.line().p1())
        path.lineTo(self.line().p2())
        stroker = QPainterPathStroker()
        stroker.setWidth(12)
        return stroker.createStroke(path)

    def mousePressEvent(self, event):
        self._press_scene_pos = event.scenePos()
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._press_scene_pos is None:
            return
        travelled = QLineF(self._press_scene_pos, event.scenePos()).length()
        self._press_scene_pos = None
        if travelled < CLICK_SLOP and self._on_click is not None:
            self._on_click(self.u, self.v)


class NodeItem(QGraphicsItem):
    """One entity, drawn as a card. Local origin is the card's center, so
    item.pos() is the center point, which is also what edges connect to.

    Movable/selectable, so Qt handles dragging and click hit-testing; the
    only thing worth intercepting is telling a click apart from a drag, so
    that dropping a card somewhere doesn't also count as selecting it.
    """

    # Scene units, so these set how big the text is relative to the card.
    # That decides whether a name is readable once the whole network
    # has been fitted into the panel. At 8.5/6.8 the subtitle was unreadable
    # at any fit wider than about a dozen cards.
    _NAME_FONT_PT = 10.0
    _SUB_FONT_PT = 8.0

    def __init__(self, name, pixmap=None, on_click=None, node_type="person", alias_count=1,
                on_moved=None, subtitle="", tier=None, on_context=None):
        super().__init__()
        self.name = name
        self.pixmap = pixmap
        self.edges = []
        self.node_type = node_type or "person"
        self.alias_count = alias_count
        self.subtitle = subtitle or self.node_type.capitalize()
        self.tier = tier
        self._on_click = on_click
        self._on_moved = on_moved
        self._on_context = on_context
        self._press_scene_pos = None
        self._emphasis = "normal"
        self.pinned = False

        self._width = self._measure_width()

        tip = [name, f"Type: {self.node_type}"]
        if subtitle:
            tip.append(subtitle)
        if alias_count > 1:
            tip.append(f"Resolved from {alias_count} records (see Identity Resolution)")
        self.setToolTip("\n".join(tip))

        self.setFlags(
            QGraphicsItem.ItemIsMovable
            | QGraphicsItem.ItemIsSelectable
            | QGraphicsItem.ItemSendsGeometryChanges
        )
        self.setZValue(1)

    def _measure_width(self):
        """Card width follows the name. The fixed-width card elided almost
        every real name: "Rakesh Adhikary" became "Rakesh ...", which on the
        one view the whole app exists to show is not a detail."""
        name_font = QFont()
        name_font.setPointSizeF(self._NAME_FONT_PT)
        name_font.setBold(True)
        sub_font = QFont()
        sub_font.setPointSizeF(self._SUB_FONT_PT)
        sub_font.setCapitalization(QFont.AllUppercase)
        sub_font.setLetterSpacing(QFont.PercentageSpacing, 112)
        text_w = max(QFontMetricsF(name_font).horizontalAdvance(self.name),
                     QFontMetricsF(sub_font).horizontalAdvance(self.subtitle.upper()))
        # spine + both band paddings + a little slack, so the name is measured
        # against the space it is actually drawn into
        return max(NODE_MIN_W, min(NODE_MAX_W, text_w + SPINE_W + BAND_PAD * 2 + 4))

    def set_emphasis(self, emphasis):
        """'normal', 'focus' (the selection or a direct contact) or 'dim'."""
        if emphasis != self._emphasis:
            self._emphasis = emphasis
            self.setOpacity(DIM_OPACITY if emphasis == "dim" else 1.0)
            self.update()

    def boundingRect(self):
        # Wider than the card on every side: the cast shadow is painted by the
        # item itself, so it has to be inside the bounding rect or Qt clips it
        # and every card gets a hard edge on the bottom.
        return QRectF(-self._width / 2 - 4, -NODE_H / 2 - 3,
                      self._width + 8, NODE_H + 10)

    def paint(self, painter, option, widget=None):
        """The one thing on screen that is drawn rather than styled.

        This is the app's signature object, so it is built rather than
        themed: a cast shadow, a lit top edge, a type spine down the left,
        and a clear typographic hierarchy inside the band. Three rules govern
        it, and they are what keep a canvas of these from reading as a
        component library with a dark theme applied:

        * **The card is neutral.** It used to be filled and tinted with the
          entity's type colour, and since almost every entity is a person,
          the whole canvas came out one shade of blue. The type now appears
          only as a 3px spine, which is legible at a glance and costs the
          card no colour.
        * **The card is the brightest thing in the window.** Chrome sits
          around 0x1f, the canvas at 0x0d, the card at 0x28 with a lighter
          top edge. That gap is the whole hierarchy: the eye lands on the
          data, not on the toolbar.
        * **Only selection is accented.** A selected card gets the accent
          ring and nothing else on screen competes for it.
        """
        painter.setRenderHint(QPainter.Antialiasing, True)
        card = QRectF(-self._width / 2, -NODE_H / 2, self._width, NODE_H)
        photo = QRectF(card.left(), card.top(), self._width, PHOTO_H)
        band = QRectF(card.left(), card.bottom() - BAND_H, self._width, BAND_H)
        selected = self.isSelected()
        type_color = QColor(P.type_color(self.node_type))

        path = QPainterPath()
        path.addRoundedRect(card, CARD_RADIUS, CARD_RADIUS)

        self._paint_shadow(painter, card)

        # A vertical gradient rather than a flat fill: a card lit from above
        # reads as an object sitting on the canvas instead of a rectangle
        # painted on it, and it costs one brush.
        ground = QLinearGradient(card.topLeft(), card.bottomLeft())
        ground.setColorAt(0.0, QColor(P.ELEVATED_HI))
        ground.setColorAt(0.55, QColor(P.ELEVATED))
        ground.setColorAt(1.0, QColor(P.ELEVATED))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(ground))
        painter.drawPath(path)

        painter.save()
        painter.setClipPath(path)
        self._paint_photo(painter, photo)
        painter.fillRect(band, QColor(P.ELEVATED))
        # the type spine: full height, hard left edge, 3px
        painter.fillRect(QRectF(card.left(), card.top(), SPINE_W, card.height()),
                         type_color)
        painter.restore()

        painter.setBrush(Qt.NoBrush)
        border = QPen(QColor(P.ACCENT) if selected else QColor(P.BORDER),
                      1.6 if selected else 1.0)
        border.setCosmetic(True)
        painter.setPen(border)
        painter.drawPath(path)

        # A single hairline of light along the top edge. Subtle to the point
        # of being subliminal, and the difference between "drawn" and "made".
        highlight = QColor(255, 255, 255, 18)
        pen = QPen(highlight, 1.0)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawLine(QPointF(card.left() + CARD_RADIUS, card.top() + 0.5),
                         QPointF(card.right() - CARD_RADIUS, card.top() + 0.5))

        divider = QPen(QColor(P.BORDER_SOFT), 1.0)
        divider.setCosmetic(True)
        painter.setPen(divider)
        painter.drawLine(QPointF(band.left() + SPINE_W, band.top()),
                         QPointF(band.right(), band.top()))

        lod = option.levelOfDetailFromTransform(painter.worldTransform())
        # Only once the card is big enough for it to read. At a fitted 39% a
        # 15px badge is six screen pixels of mush, and the zoomed-out card
        # wants its area for the name instead.
        if lod >= self._LOD_DETAIL:
            self._paint_type_badge(painter, card)
        self._paint_band_text(painter, band, lod)
        if self.alias_count > 1:
            self._paint_merge_badge(painter, card)

    @staticmethod
    def _paint_shadow(painter, card):
        """A soft cast shadow, drawn as a few stacked translucent outlines.

        QGraphicsDropShadowEffect would be one line, but it forces every item
        onto an offscreen pixmap and turns panning a hundred-card network into
        a slideshow. Four rounded rectangles at 5% alpha cost nothing and read
        the same at the sizes this canvas actually uses.
        """
        painter.setPen(Qt.NoPen)
        for step in range(4, 0, -1):
            shade = QColor(0, 0, 0, 16)
            painter.setBrush(QBrush(shade))
            painter.drawRoundedRect(
                card.adjusted(-step * 0.5, step * 0.4, step * 0.5, step * 1.1),
                CARD_RADIUS + step * 0.5, CARD_RADIUS + step * 0.5)

    def _paint_photo(self, painter, photo):
        """The photo, or the person's initials on a neutral ground.

        An entity with no photo on file is the normal case, so this is what
        most cards actually show. Drawing an empty dashed frame there was
        what made the whole canvas look unfinished. The initials are set in
        the card's own greys rather than a type tint, so a network of
        photoless people reads as a set of objects, not a colour field."""
        if self.pixmap is not None:
            painter.drawPixmap(photo, self.pixmap, self._photo_source_rect())
            # A photo is the brightest thing on the card; a scrim along its
            # bottom edge keeps it from fighting the name directly beneath.
            scrim = QLinearGradient(photo.bottomLeft(),
                                    QPointF(photo.left(), photo.bottom() - 18))
            scrim.setColorAt(0.0, QColor(0, 0, 0, 90))
            scrim.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.fillRect(QRectF(photo.left(), photo.bottom() - 18,
                                    photo.width(), 18), QBrush(scrim))
            return

        ground = QLinearGradient(photo.topLeft(), photo.bottomLeft())
        ground.setColorAt(0.0, QColor(P.CHROME_HI))
        ground.setColorAt(1.0, QColor(P.CHROME_LO))
        painter.fillRect(photo, QBrush(ground))

        font = QFont()
        font.setPointSizeF(22.0)
        font.setBold(True)
        font.setLetterSpacing(QFont.PercentageSpacing, 104)
        painter.setFont(font)
        painter.setPen(QColor(P.TEXT_FAINT))
        painter.drawText(photo, Qt.AlignCenter, initials(self.name))

    # Below this on-screen scale the card switches to its zoomed-out form.
    # 0.62 is where the subtitle stops being legible in practice.
    _LOD_DETAIL = 0.62
    # Never let the name render smaller than this on screen, whatever the zoom.
    _MIN_SCREEN_PT = 8.0

    def _paint_band_text(self, painter, band, lod=1.0):
        """Name, then role and degree, in three weights rather than one.

        The band used to centre two lines of near-identical grey. Left
        alignment against the spine gives the card a reading edge, and
        dropping the second line to small-caps at low contrast is what makes
        the name the thing the eye lands on.

        **Below `_LOD_DETAIL` the card drops to a zoomed-out form**: the
        subtitle goes away and the name takes the whole band at a font size
        scaled up to stay readable on screen. This is not a nicety; the
        geometry leaves no alternative. Ten 196px cards fitted into a panel
        around 470px tall land near 35% zoom, where a 10pt name renders at
        3.4pt and is simply gone. Scaling the type against the transform is
        how every real canvas keeps its labels; the alternative is a board of
        unlabelled rectangles.
        """
        left = band.left() + SPINE_W + BAND_PAD
        width = band.width() - SPINE_W - BAND_PAD * 2
        detailed = lod >= self._LOD_DETAIL

        if not detailed:
            self._paint_zoomed_out_name(painter, band, lod)
            return

        name_font = QFont()
        name_font.setPointSizeF(self._NAME_FONT_PT)
        name_font.setBold(True)
        painter.setFont(name_font)
        painter.setPen(QColor(P.TEXT))
        label = QFontMetricsF(name_font).elidedText(self.name, Qt.ElideRight, width)
        painter.drawText(QRectF(left, band.top() + 3, width, 20),
                         Qt.AlignLeft | Qt.AlignVCenter, label)

        sub_font = QFont()
        sub_font.setPointSizeF(self._SUB_FONT_PT)
        sub_font.setCapitalization(QFont.AllUppercase)
        sub_font.setLetterSpacing(QFont.PercentageSpacing, 112)
        painter.setFont(sub_font)
        painter.setPen(QColor(P.SUBTEXT))
        sub = QFontMetricsF(sub_font).elidedText(self.subtitle, Qt.ElideRight, width)
        painter.drawText(QRectF(left, band.top() + 24, width, 18),
                         Qt.AlignLeft | Qt.AlignVCenter, sub)

    def _paint_type_badge(self, painter, card):
        """The entity type as a glyph in the card's top-left.

        The spine already carries the type as colour, but colour alone means
        nothing until the legend is learned, and the same type now has
        the same glyph in the case tree, the entity table and the ontology
        panel, so the canvas agrees with every list in the app.
        """
        size = 19.0
        box = QRectF(card.left() + SPINE_W + 6, card.top() + 6, size, size)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(0, 0, 0, 105)))
        painter.drawRoundedRect(box.adjusted(-3, -3, 3, 3), 3, 3)
        icons.entity_icon(self.node_type, 20).paint(
            painter, box.toRect(), Qt.AlignCenter)

    def _paint_zoomed_out_name(self, painter, band, lod):
        """The whole name, wrapped over two lines, when the canvas is fitted.

        A single line at a readable size fits about nine characters in a 190px
        card, so "Rakesh Adhikary" came out as "Rakes…": legible type saying
        nothing. Wrapping buys twice the characters, and the label block is
        allowed to rise above the band over the bottom of the photo (behind a
        scrim) because two readable lines do not fit in a 42px band and the
        photo's lower edge is the least informative part of the card.
        """
        label_h = min(band.height() + 58, NODE_H * 0.5)
        box = QRectF(band.left(), band.bottom() - label_h, band.width(), label_h)
        inner = box.adjusted(SPINE_W + 5, 3, -5, -3)

        fade = 20.0
        scrim = QLinearGradient(QPointF(box.left(), box.top()),
                                QPointF(box.left(), box.top() + fade))
        scrim.setColorAt(0.0, QColor(0, 0, 0, 0))
        scrim.setColorAt(1.0, QColor(P.ELEVATED))
        painter.fillRect(QRectF(box.left(), box.top(), box.width(), fade), QBrush(scrim))
        painter.fillRect(QRectF(box.left(), box.top() + fade, box.width(),
                                box.height() - fade), QColor(P.ELEVATED))
        painter.fillRect(QRectF(box.left(), box.top(), SPINE_W, box.height()),
                         QColor(P.type_color(self.node_type)))

        # Start from the size that would land on _MIN_SCREEN_PT on screen, then
        # step down until the wrapped text actually fits the box. Measuring
        # rather than deriving a cap: a point size becomes pixels through the
        # display's logical DPI (144 here, so roughly 2px per point), which is
        # easy to get wrong by a factor of two, and did clip every second line
        # when this was computed instead of measured. Three-word names like
        # "Blue Star Traders" also need a third line, which no fixed cap knows.
        font = QFont()
        font.setBold(True)
        size = max(6.0, self._MIN_SCREEN_PT / max(lod, 0.12))
        while size > 6.0:
            font.setPointSizeF(size)
            needed = QFontMetricsF(font).boundingRect(
                inner, Qt.AlignCenter | Qt.TextWordWrap, self.name)
            if needed.height() <= inner.height() and needed.width() <= inner.width():
                break
            size -= 0.75
        font.setPointSizeF(size)

        painter.setFont(font)
        painter.setPen(QColor(P.TEXT))
        painter.drawText(inner, Qt.AlignCenter | Qt.TextWordWrap, self.name)

    def _paint_merge_badge(self, painter, card):
        """Marks a card whose identity was resolved from several records, so a
        merge is visible on the canvas rather than only in the resolution tab.

        An outlined pill rather than the old solid violet disc: this is a
        footnote about provenance, not a priority flag, and it was reading as
        the loudest thing on the card."""
        height = 13.0
        width = 19.0
        box = QRectF(card.right() - width - 5, card.top() + 5, width, height)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(0, 0, 0, 110)))
        painter.drawRoundedRect(box, height / 2, height / 2)
        pen = QPen(QColor(P.TIER_HYPOTHESIS), 1.0)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(box, height / 2, height / 2)

        font = QFont()
        font.setBold(True)
        font.setPointSizeF(6.5)
        painter.setFont(font)
        painter.setPen(QColor(P.TIER_HYPOTHESIS))
        painter.drawText(box, Qt.AlignCenter, f"×{self.alias_count}")

    def _photo_source_rect(self):
        """Centre-crop of the stored photo at the photo area's ratio, so it
        fills the block without distortion."""
        pw, ph = self.pixmap.width(), self.pixmap.height()
        target = self._width / PHOTO_H
        if pw / ph > target:                        # too wide: trim the sides
            w = ph * target
            return QRectF((pw - w) / 2, 0, w, ph)
        h = pw / target                             # too tall: trim top/bottom
        return QRectF(0, (ph - h) / 2, pw, h)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            for edge in self.edges:
                edge.adjust()
            if self._on_moved is not None:
                self._on_moved(self.name, value)
        return super().itemChange(change, value)

    def mousePressEvent(self, event):
        self._press_scene_pos = event.scenePos()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if self._press_scene_pos is None:
            return
        travelled = QLineF(self._press_scene_pos, event.scenePos()).length()
        self._press_scene_pos = None
        if travelled < CLICK_SLOP and self._on_click is not None:
            self._on_click(self.name)

    def mouseDoubleClickEvent(self, event):
        # double-click resets the whole view (NetworkGraphView handles it),
        # so the card must not swallow the event
        event.ignore()

    def contextMenuEvent(self, event):
        """Right-click is where the per-entity work lives.

        A card that only responds to left-click is the clearest sign a canvas
        is a picture rather than a workspace. Every comparable tool puts its
        expansion, selection and pivot actions on the node itself, because
        that is where the analyst's attention already is.
        """
        if self._on_context is None:
            event.ignore()
            return
        # Right-clicking an unselected card selects it first, so the menu's
        # actions and the visible focus always agree about their subject.
        if not self.isSelected():
            for item in self.scene().selectedItems():
                item.setSelected(False)
            self.setSelected(True)
        event.accept()
        self._on_context(self.name, event.screenPos())


class NetworkGraphView(QGraphicsView):
    """Pan/zoom canvas: dragging empty space pans, the wheel zooms around
    the cursor, and double-clicking refits the whole network. Dragging a
    card moves it instead of panning, because the scene gets each press
    first and only unclaimed presses fall through to hand-scrolling."""

    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHints(
            QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform
        )
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        # Panning is dragging, so the bars only ever showed the SCENE_PAD void.
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setBackgroundBrush(QColor(P.CANVAS_BG))
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setMinimumHeight(320)
        self._needs_fit = True
        # set by GraphViewMixin so the zoom badge and minimap can follow
        self.on_zoom_changed = None

    def drawBackground(self, painter, rect):
        """A faint dot grid under the network.

        It does two things a flat fill cannot: it gives panning and zooming a
        sense of motion. Without it, dragging an empty region looks like
        nothing is happening, and it reads as a working canvas rather than a
        blank panel. The grid fades out past a certain zoom so it never
        competes with the cards.
        """
        super().drawBackground(painter, rect)
        spacing = 28
        scale = self.transform().m11()
        if scale < 0.45:
            return
        dot = QColor(P.BORDER)
        dot.setAlphaF(min(0.9, 0.45 + scale * 0.3))
        painter.setPen(QPen(dot, 1.8 / max(scale, 0.1)))
        left = int(rect.left()) - (int(rect.left()) % spacing)
        top = int(rect.top()) - (int(rect.top()) % spacing)
        points = [QPointF(x, y)
                  for x in range(left, int(rect.right()), spacing)
                  for y in range(top, int(rect.bottom()), spacing)]
        if len(points) < 9000:      # guard against a pathological zoom-out
            painter.drawPoints(*points)

    def wheelEvent(self, event):
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        self.zoom_by(factor)

    def zoom_by(self, factor):
        """Single chokepoint for every zoom, so the readout and the minimap
        never disagree with the transform."""
        scale = self.transform().m11() * factor
        # Clamped: past these the cards are either single pixels or one card
        # fills the viewport, and in both cases the wheel feels broken.
        if not (0.04 <= scale <= 6.0):
            return
        self.scale(factor, factor)
        self._announce_zoom()

    def _announce_zoom(self):
        if self.on_zoom_changed is not None:
            self.on_zoom_changed(self.transform().m11())

    def center_on_scene_point(self, point):
        self.centerOn(point)
        self._announce_zoom()

    def mouseDoubleClickEvent(self, event):
        self.fit_to_contents()

    def fit_to_contents(self):
        """Zoom/pan so the whole network is on screen.

        The graph tab is built before it's ever shown, so a fit requested
        then would be measured against a viewport with no real geometry and
        leave the view stuck at a nonsense zoom. In that case the fit is
        deferred to whenever the view first gets a size (showEvent, when the
        user opens the tab) instead."""
        rect = self.scene().itemsBoundingRect()
        if rect.isNull():
            self._needs_fit = False
            return
        if not self.isVisible() or self.viewport().width() <= 1:
            self._needs_fit = True
            return
        self.fitInView(
            rect.adjusted(-FIT_MARGIN, -FIT_MARGIN, FIT_MARGIN, FIT_MARGIN),
            Qt.KeepAspectRatio,
        )
        self._needs_fit = False
        self._announce_zoom()

    def fit_to_selection(self):
        """Zoom to whatever is selected, falling back to a full fit."""
        selected = self.scene().selectedItems()
        if not selected:
            self.fit_to_contents()
            return
        rect = selected[0].sceneBoundingRect()
        for item in selected[1:]:
            rect = rect.united(item.sceneBoundingRect())
        self.fitInView(rect.adjusted(-FIT_MARGIN, -FIT_MARGIN, FIT_MARGIN, FIT_MARGIN),
                       Qt.KeepAspectRatio)
        self._announce_zoom()

    def reset_zoom(self):
        self.resetTransform()
        self._announce_zoom()

    def showEvent(self, event):
        super().showEvent(event)
        if self._needs_fit:
            self.fit_to_contents()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # only claim a pending fit; resizing the window otherwise leaves
        # whatever zoom/pan the user set alone
        if self._needs_fit:
            self.fit_to_contents()
        self._announce_zoom()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        # panning moves the minimap's viewport rectangle, so it has to repaint
        if self.on_zoom_changed is not None:
            self.on_zoom_changed(self.transform().m11())


class GraphViewMixin:
    """Mixed into MainWindow. See fir_network_gui_modern.py."""

    def _add_graph_tab(self):
        """The canvas fills the tab.

        This used to open with a 12pt heading, a line of gesture instructions
        and a four-line legend paragraph before a single node was visible,
        roughly a third of the panel spent explaining itself. The tab bar
        already names the view, the gestures are on the canvas tooltip, and
        the legend is now a compact strip on the control row.
        """
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        strip = QWidget()
        strip.setObjectName("Toolstrip")
        controls = QHBoxLayout(strip)
        controls.setContentsMargins(10, 5, 10, 5)
        controls.setSpacing(8)

        controls.addWidget(QLabel("Confidence"))
        self.confidence_slider = QSlider(Qt.Horizontal)
        self.confidence_slider.setRange(0, 99)
        self.confidence_slider.setValue(0)
        self.confidence_slider.setMaximumWidth(150)
        self.confidence_slider.valueChanged.connect(self._on_confidence_preview)
        # The rebuild runs on release, not on every tick: re-deriving the graph
        # and its analytics on each pixel of a drag would stutter.
        self.confidence_slider.sliderReleased.connect(self._on_confidence_committed)
        controls.addWidget(self.confidence_slider)
        self.confidence_label = QLabel("show all")
        self.confidence_label.setMinimumWidth(74)
        self.confidence_label.setObjectName("Note")
        controls.addWidget(self.confidence_label)

        controls.addWidget(self._strip_divider())

        self.case_filter_button = QToolButton()
        self.case_filter_button.setPopupMode(QToolButton.InstantPopup)
        self._case_filter_menu = QMenu(self.case_filter_button)
        self.case_filter_button.setMenu(self._case_filter_menu)
        self._case_checkboxes = {}   # fir_number -> QCheckBox
        controls.addWidget(self.case_filter_button)

        self.hypothesis_check = QCheckBox("Predicted links")
        self.hypothesis_check.toggled.connect(self._on_hypothesis_toggled)
        controls.addWidget(self.hypothesis_check)

        controls.addStretch(1)
        layout.addWidget(strip)
        self._rebuild_case_filter_menu()

        self._node_items = {}   # name -> NodeItem
        self._edge_items = {}   # (u, v) -> EdgeItem
        # canonical name -> (x, y) in the layout's normalized space, so a
        # dragged card survives refresh_graph_view instead of snapping back.
        # See refresh_graph_view()'s use of graph_layouts.organic(known=...).
        self._node_positions = {}
        self._layout_kind = "organic"
        # Progressive disclosure state. None means "show the whole network";
        # a name means "show only what is within _explore_depth hops of it".
        self._explore_root = None
        self._explore_depth = 1
        self._path_source = None     # first endpoint of a Trace Path
        self._path_nodes = []        # the traced path, highlighted on the canvas

        if not HAS_GRAPH_LIBS:
            msg = QLabel("Graph view requires networkx.\npip install networkx")
            msg.setAlignment(Qt.AlignCenter)
            layout.addWidget(msg, 1)
            self.tabs.addTab(panel, "Network Graph")
            return

        # -- explore banner: only visible while the canvas is showing a subset
        self._explore_bar = self._build_explore_bar()
        self._explore_bar.setVisible(False)
        layout.addWidget(self._explore_bar)

        body = QWidget()
        body_row = QHBoxLayout(body)
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)

        self.graph_scene = QGraphicsScene(self)
        self.graph_view = NetworkGraphView(self.graph_scene, body)
        self.graph_view.setToolTip(
            "Scroll to zoom · drag empty space to pan · drag a card to move it\n"
            "Right-click a card for expansion, selection and path tools\n"
            "Double-click to refit · click a link to open its evidence")
        self.graph_scene.selectionChanged.connect(self._apply_focus_context)

        body_row.addWidget(self._build_tool_rail())
        body_row.addWidget(self.graph_view, 1)
        layout.addWidget(body, 1)

        # -- floating furniture, anchored bottom-right of the canvas
        self._canvas_overlay = CanvasOverlay(self.graph_view)
        self.minimap = MiniMap(self.graph_scene, self.graph_view)
        self.minimap.navigated.connect(self.graph_view.center_on_scene_point)
        self._canvas_overlay.add(self.minimap, corner="right")
        self.zoom_badge = ZoomBadge()
        self._canvas_overlay.add(self.zoom_badge, corner="right")
        # The legend describes what is drawn on the canvas, so it belongs on
        # the canvas. In the toolstrip it was the first thing to be clipped
        # whenever a dock took width, and a clipped legend is worse than none.
        self._canvas_overlay.add(self._legend_strip(), corner="left")
        self.graph_view.on_zoom_changed = self._on_canvas_zoom

        self.refresh_graph_view()
        self.tabs.addTab(panel, "Network Graph")

    def _on_canvas_zoom(self, scale):
        """One callback for both pieces of furniture that track the transform."""
        if getattr(self, "zoom_badge", None) is not None:
            self.zoom_badge.set_scale(scale)
        if getattr(self, "minimap", None) is not None:
            self.minimap.viewport().update()

    # -- tool rail ---------------------------------------------------------

    def _build_tool_rail(self):
        """The vertical strip down the canvas edge.

        Everything on it is also in the ribbon and the command palette; the
        rail is an accelerator for the things you reach for constantly while
        looking at the graph, not the only route to any of them.
        """
        rail = ToolRail()
        self._layout_actions = {}
        for kind in ("organic", "hierarchy", "circular", "grid", "radial"):
            action = QAction(graph_layouts.LAYOUT_LABELS[kind], self, checkable=True)
            action.setIcon(icons.icon(graph_layouts.LAYOUT_GLYPHS[kind]))
            action.setToolTip(f"{graph_layouts.LAYOUT_LABELS[kind]}\n"
                              f"{graph_layouts.LAYOUT_TIPS[kind]}")
            action.triggered.connect(lambda _checked, k=kind: self.apply_layout(k))
            self._layout_actions[kind] = action
            rail.add(action, group="layout")
        self._layout_actions["organic"].setChecked(True)
        rail.separator()

        for label, glyph, slot, tip in (
            ("Fit network", "zoom_fit", lambda: self.graph_view.fit_to_contents(),
             "Fit the whole network in the view"),
            ("Zoom in", "zoom_in", lambda: self.graph_view.zoom_by(1.2), "Zoom in"),
            ("Zoom out", "zoom_out", lambda: self.graph_view.zoom_by(1 / 1.2), "Zoom out"),
            ("Actual size", "zoom_actual", lambda: self.graph_view.reset_zoom(),
             "Reset zoom to 100%"),
        ):
            action = QAction(label, self)
            action.setIcon(icons.icon(glyph))
            action.setToolTip(tip)
            action.triggered.connect(slot)
            rail.add(action)
        rail.separator()

        for label, glyph, slot, tip in (
            ("Select neighbours", "select_neighbours", self.select_neighbours,
             "Add every direct contact of the selection to the selection"),
            ("Invert selection", "select_invert", self.invert_selection,
             "Select everything that is not selected"),
            ("Select all", "select_all", self.select_all_nodes, "Select every entity"),
        ):
            action = QAction(label, self)
            action.setIcon(icons.icon(glyph))
            action.setToolTip(tip)
            action.triggered.connect(slot)
            rail.add(action)
        rail.separator()

        rail.add(self.link_mode_action)
        rail.stretch()
        return rail

    def _build_explore_bar(self):
        """The banner shown while the canvas is deliberately showing a subset.

        A view that silently hides most of the network is a trap. This states
        what is being shown, how far out it reaches, and how to get back, and
        it is the only reason progressive disclosure is safe to offer at all.
        """
        bar = QWidget()
        bar.setObjectName("ExploreBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 3, 10, 3)
        row.setSpacing(8)

        self._explore_label = QLabel()
        self._explore_label.setObjectName("ExploreLabel")
        row.addWidget(self._explore_label)
        row.addStretch(1)

        for text, slot, tip in (
            ("− hop", lambda: self.set_explore_depth(self._explore_depth - 1),
             "Show one hop less"),
            ("+ hop", lambda: self.set_explore_depth(self._explore_depth + 1),
             "Show one hop more"),
            ("Show whole network", self.clear_explore, "Stop exploring and show everything"),
        ):
            button = QToolButton()
            button.setText(text)
            button.setObjectName("ExploreButton")
            button.setToolTip(tip)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(slot)
            row.addWidget(button)
        return bar

    @staticmethod
    def _strip_divider():
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        line.setFixedHeight(16)
        return line

    @staticmethod
    def _legend_strip():
        """The evidence legend, as a panel in the canvas's bottom-left corner.

        It is reference material about what is drawn on the canvas, so the
        canvas is where it belongs, and floating it there fixed a real
        problem as well as a conceptual one. In the toolstrip it was the last
        widget on the row, so it was the first thing clipped whenever a dock
        took width, and it rendered as "… resolv".
        """
        legend = QLabel(
            f"<span style='color:{P.EDGE_CORROBORATED}'>━━</span>&nbsp; corroborated<br>"
            f"<span style='color:{P.EDGE_SINGLE}'>┄┄</span>&nbsp; single source<br>"
            f"<span style='color:{P.EDGE_HYPOTHESIS}'>⋯⋯</span>&nbsp; predicted<br>"
            f"<span style='color:{P.TIER_HYPOTHESIS}'>●</span>&nbsp;&nbsp; resolved identity"
        )
        legend.setObjectName("Legend")
        legend.setToolTip(
            "Line weight is evidence strength, not relationship type.\n"
            "Solid = independent sources agree · dashed = one unverified claim ·\n"
            "dotted = predicted from shared associates, not evidence.\n"
            "A violet badge means that identity was resolved from several records.")
        legend.adjustSize()
        return legend

    def _apply_focus_context(self):
        """Selecting a card lifts it and its direct contacts and fades the rest.

        Focus+context is what keeps a dense graph readable. Without it every
        network past about thirty nodes degrades into the undifferentiated
        hairball that made the old case map unreadable.
        """
        if not getattr(self, "_node_items", None):
            return
        try:
            selected = {name for name, item in self._node_items.items() if item.isSelected()}
        except RuntimeError:
            # An item was deleted underneath us mid-rebuild. Nothing to focus.
            return

        if not selected:
            for item in self._node_items.values():
                item.set_emphasis("normal")
            for edge in self._edge_items.values():
                edge.set_emphasis("normal")
            return

        focus = set(selected)
        for name in selected:
            if self.graph is not None and name in self.graph:
                focus.update(self.graph.neighbors(name))

        for name, item in self._node_items.items():
            item.set_emphasis("focus" if name in focus else "dim")
        for (u, v), edge in self._edge_items.items():
            if u in selected or v in selected:
                edge.set_emphasis("focus")
            elif u in focus and v in focus:
                edge.set_emphasis("normal")
            else:
                edge.set_emphasis("dim")

    def refresh_graph_view(self):
        """Rebuilds the scene from self.graph. Cheap at this scale, and it
        keeps the canvas honest: what's on screen is always exactly what
        the current graph contains.

        Positions the analyst dragged are preserved across rebuilds: known
        nodes are passed to spring_layout as fixed points, so only genuinely
        new nodes get freshly laid out and everything else stays put. A merge
        or a rebuild that drops a node just discards its cached position;
        nothing else is affected."""
        if not HAS_GRAPH_LIBS or self.graph is None:
            return

        # Drop our references BEFORE clearing the scene, and silence the scene
        # while it empties. scene.clear() deletes every item, which makes Qt
        # emit selectionChanged, and _apply_focus_context would then iterate
        # _node_items and call isSelected() on C++ objects that have just been
        # destroyed. That is a hard crash, not an exception. (Same failure mode
        # as rebuilding the Cases popup from inside a checkbox's own signal;
        # see _sync_case_filter_menu.)
        self._node_items = {}
        self._edge_items = {}
        self.graph_scene.blockSignals(True)
        self.graph_scene.clear()
        self.graph_scene.blockSignals(False)

        view_graph = self._visible_subgraph()
        graph_nodes = set(view_graph.nodes())
        known = {n: p for n, p in self._node_positions.items() if n in graph_nodes}
        pos = graph_layouts.compute(
            self._layout_kind,
            view_graph,
            network_analysis=getattr(self, "_network_analysis", None),
            known=known,
            center=self._explore_root,
        )

        for name, (x, y) in pos.items():
            item = self._create_node_item(name)
            # scene y grows downward, so flip the layout's y to keep the
            # same orientation the old canvas had
            item.setPos(x * LAYOUT_SPREAD_X, -y * LAYOUT_SPREAD_Y)
            self.graph_scene.addItem(item)
            self._node_items[name] = item
        self._node_positions = {name: (float(x), float(y)) for name, (x, y) in pos.items()}

        for u, v, data in view_graph.edges(data=True):
            self._add_edge_item(u, v, data)

        self._update_scene_rect()
        self.graph_view.fit_to_contents()
        self._sync_explore_bar()
        if getattr(self, "minimap", None) is not None:
            self.minimap.refit()
        if self._path_nodes:
            self._highlight_path(self._path_nodes)
        self._apply_link_mode_to_items()
        self._sync_case_filter_menu()
        if hasattr(self, "_refresh_brief_combo"):
            self._refresh_brief_combo()
        # Single chokepoint for the permanent status segments: every path that
        # changes what the graph shows (a data change, the confidence slider,
        # the Cases filter) ends up here. Only sets label text, so unlike
        # _sync_case_filter_menu it is safe to run unconditionally.
        if hasattr(self, "_refresh_status_bar"):
            self._refresh_status_bar()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def apply_layout(self, kind):
        """Switch the canvas layout and re-run it from scratch.

        Cached positions are discarded deliberately. They exist so a dragged
        card survives a data change, but asking for a different arrangement is
        exactly the case where the old arrangement must not be honoured:
        keeping it would produce the previous layout with a new name.

        The re-entrancy guard and the blocked signals are not defensive
        padding; without them this method calls itself forever. The rail's
        layout buttons live in an exclusive QButtonGroup, and checking one
        makes the group uncheck its neighbour, which Qt routes back through
        each button's default QAction as a `triggered`, straight into this
        method again, which checks the first one back. It ping-pongs until the
        stack dies, and because the bounce runs through Qt's C++ signal
        machinery it takes the interpreter with it rather than raising
        anything catchable. Same family as the two segfaults in this file: a
        Qt object's own signal re-entering the handler that provoked it.
        """
        if getattr(self, "_layout_switching", False):
            return
        self._layout_switching = True
        try:
            self._layout_kind = kind
            self._node_positions = {}
            for name, action in getattr(self, "_layout_actions", {}).items():
                was_blocked = action.blockSignals(True)
                action.setChecked(name == kind)
                action.blockSignals(was_blocked)
            self.refresh_graph_view()
        finally:
            self._layout_switching = False
        if hasattr(self, "log_activity"):
            self.log_activity("Layout", graph_layouts.LAYOUT_LABELS.get(kind, kind))

    # ------------------------------------------------------------------
    # Progressive disclosure
    # ------------------------------------------------------------------

    def _visible_subgraph(self):
        """The part of the graph the canvas should draw: the whole projection,
        or the ego network around the explore root. See
        `core.navigation.ego_subgraph`."""
        return navigation.ego_subgraph(
            self.graph, self._explore_root, self._explore_depth)

    def explore_from(self, name):
        """Show only `name` and its immediate neighbourhood."""
        if self.graph is None or name not in self.graph:
            return
        self._explore_root = name
        self._explore_depth = 1
        self._node_positions = {}
        self.refresh_graph_view()
        if hasattr(self, "log_activity"):
            self.log_activity("Explore", f"{name} · 1 hop")

    def set_explore_depth(self, depth):
        if not self._explore_root:
            return
        depth = max(1, min(6, int(depth)))
        if depth == self._explore_depth:
            return
        self._explore_depth = depth
        self._node_positions = {}
        self.refresh_graph_view()

    def clear_explore(self):
        if not self._explore_root:
            return
        self._explore_root = None
        self._node_positions = {}
        self.refresh_graph_view()

    def _sync_explore_bar(self):
        bar = getattr(self, "_explore_bar", None)
        if bar is None:
            return
        if not self._explore_root:
            bar.setVisible(False)
            return
        shown = len(self._node_items)
        total = self.graph.number_of_nodes() if self.graph is not None else 0
        hops = "1 hop" if self._explore_depth == 1 else f"{self._explore_depth} hops"
        self._explore_label.setText(
            f"Exploring from <b>{self._explore_root}</b> · {hops} · "
            f"showing {shown} of {total} entities"
        )
        bar.setVisible(True)

    # ------------------------------------------------------------------
    # Selection algebra
    # ------------------------------------------------------------------

    def _set_selection(self, names):
        """Replace the selection. Signals are blocked for the bulk change and
        focus+context is applied once at the end, because doing it per item
        makes a fifty-node select-all visibly redraw fifty times."""
        names = set(names)
        self.graph_scene.blockSignals(True)
        try:
            for name, item in self._node_items.items():
                item.setSelected(name in names)
        finally:
            self.graph_scene.blockSignals(False)
        self._apply_focus_context()

    def _selected_names(self):
        return {name for name, item in self._node_items.items() if item.isSelected()}

    def select_all_nodes(self):
        self._set_selection(self._node_items.keys())

    def select_no_nodes(self):
        self._set_selection(())

    def invert_selection(self):
        selected = self._selected_names()
        self._set_selection(set(self._node_items) - selected)

    def select_neighbours(self):
        """Grow the selection by one hop. The workhorse of graph selection."""
        selected = self._selected_names()
        if not selected or self.graph is None:
            return
        grown = set(selected)
        for name in selected:
            if name in self.graph:
                grown.update(self.graph.neighbors(name))
        self._set_selection(grown & set(self._node_items))

    def select_component(self):
        """Select everything reachable from the selection: the whole cluster."""
        selected = self._selected_names()
        if not selected or self.graph is None:
            return
        reach = set()
        for name in selected:
            if name in self.graph:
                reach |= nx.node_connected_component(self.graph, name)
        self._set_selection(reach & set(self._node_items))

    def select_by_role(self, role):
        analysis = getattr(self, "_network_analysis", {}) or {}
        self._set_selection(
            name for name in self._node_items
            if (analysis.get(name) or {}).get("role") == role
        )

    # ------------------------------------------------------------------
    # Path tracing
    # ------------------------------------------------------------------

    def set_path_source(self, name):
        self._path_source = name
        if hasattr(self, "statusBar"):
            self.statusBar().showMessage(
                f"Path source set to {name} — right-click another entity and choose "
                f"“Trace path from {name}”", 6000)

    def trace_path_to(self, target):
        """Trace from the stored path source to `target` and report it.

        The route and its weakest link are computed in `core.navigation`; this
        method only decides what the status bar says about them. The weakest
        link is the reason the feature exists. See that module.
        """
        source = self._path_source
        if not source or self.graph is None or source == target:
            return

        traced = navigation.trace_path(self.graph, source, target)
        if traced is None:
            self._path_nodes = []
            if hasattr(self, "statusBar"):
                self.statusBar().showMessage(
                    f"No path between {source} and {target} in the current projection "
                    f"— they may be in separate components, or the confidence "
                    f"filter may have removed the link.", 8000)
            return

        path, hops = traced["path"], traced["hops"]
        self._path_nodes = path
        self._highlight_path(path)

        if traced["weakest"] is not None and hasattr(self, "statusBar"):
            weakest = traced["weakest"]
            self.statusBar().showMessage(
                f"{source} → {target}: {len(hops)} hop"
                f"{'' if len(hops) == 1 else 's'} · weakest link "
                f"{weakest[0]} — {weakest[1]} at {traced['confidence']:.2f} "
                f"({traced['tier']})", 15000)
        if hasattr(self, "log_activity"):
            self.log_activity("Trace path", f"{source} → {target}: "
                                            f"{len(hops)} hops")

    def _highlight_path(self, path):
        """Emphasise the path and fade everything else.

        This reuses the focus+context emphasis states rather than inventing a
        third visual language. The canvas already means "this is what you are
        looking at" by lifting some cards and fading the rest.
        """
        on_path = set(path)
        hops = set(zip(path, path[1:])) | set(zip(path[1:], path))
        for name, item in self._node_items.items():
            item.set_emphasis("focus" if name in on_path else "dim")
        for pair, edge in self._edge_items.items():
            edge.set_emphasis("focus" if pair in hops else "dim")

    def clear_path(self):
        self._path_nodes = []
        self._path_source = None
        self._apply_focus_context()

    # ------------------------------------------------------------------
    # Node context menu: the per-entity work surface
    # ------------------------------------------------------------------

    def _on_node_context(self, name, screen_pos):
        menu = QMenu(self)
        analysis = (getattr(self, "_network_analysis", {}) or {}).get(name, {})

        header = menu.addAction(name)
        header.setEnabled(False)
        menu.addSeparator()

        menu.addAction(icons.icon("case_open"), "Open full profile",
                       lambda: self.open_person_tab(name))
        menu.addAction(icons.icon("expand_node"), "Explore from here",
                       lambda: self.explore_from(name))
        if self._explore_root:
            menu.addAction(icons.icon("zoom_fit"), "Show whole network", self.clear_explore)

        # -- selection
        select = menu.addMenu("Select")
        select.setIcon(icons.icon("select_neighbours"))
        select.addAction("Direct contacts",
                         lambda: self._set_selection(
                             set(self.graph.neighbors(name)) | {name}
                             if self.graph is not None and name in self.graph else {name}))
        select.addAction("Whole cluster", lambda: (
            self._set_selection({name}), self.select_component()))
        role = analysis.get("role")
        if role:
            select.addAction(f"Everyone classified “{role}”",
                             lambda: self.select_by_role(role))

        # -- path
        menu.addSeparator()
        if self._path_source and self._path_source != name:
            menu.addAction(icons.icon("path_between"),
                           f"Trace path from {self._path_source}",
                           lambda: self.trace_path_to(name))
        menu.addAction(icons.icon("path_between"), "Set as path source",
                       lambda: self.set_path_source(name))
        if self._path_nodes:
            menu.addAction("Clear traced path", self.clear_path)

        # -- pivots into the analyses that already know about this entity
        menu.addSeparator()
        pivots = menu.addMenu("Show in")
        pivots.setIcon(icons.icon("ledger"))
        for label, glyph, opener in (
            ("Evidence ledger", "ledger", getattr(self, "open_evidence_tab", None)),
            ("Identity resolution", "merge", getattr(self, "open_resolution_tab", None)),
            ("Disruption analysis", "target", getattr(self, "open_disruption_tab", None)),
            ("Predicted links", "leads", getattr(self, "open_leads_tab", None)),
            ("Movement", "movement", getattr(self, "open_movement_tab", None)),
        ):
            if opener is not None:
                pivots.addAction(icons.icon(glyph), label, opener)

        if hasattr(self, "set_person_photo"):
            menu.addSeparator()
            menu.addAction("Set photo…", lambda: self.set_person_photo(name))

        menu.exec_(screen_pos)

    def _sync_case_filter_menu(self):
        """Rebuilds the Cases popup only when the set of FIRs has actually
        changed (a case was added).

        This must NOT run unconditionally on every refresh: toggling a single
        checkbox calls refresh_graph_view() via _apply_case_filter(), and a
        full rebuild destroys every QCheckBox in the popup, including the one
        whose toggled signal is still on the call stack. Deleting a widget
        while it is mid-signal crashes Qt outright rather than raising a
        catchable error; this was found via a segfault, not an exception."""
        if not hasattr(self, "_case_filter_menu"):
            return
        if set(self._case_checkboxes.keys()) != set(self.engine.available_fir_numbers()):
            self._rebuild_case_filter_menu()

    def _rebuild_case_filter_menu(self):
        """Repopulates the Cases popup from self.engine.available_fir_numbers().

        Rebuilt on every refresh rather than only when a case is added, since
        that keeps it trivially correct; the alternative is tracking exactly
        which callers might have changed the FIR list, which buys nothing at
        this data scale. Checked state always reflects self.engine.case_filter,
        never a leftover UI state, so a rebuild can never silently change what
        the canvas is showing."""
        self._case_filter_menu.clear()
        self._case_checkboxes = {}

        container = QWidget()
        vbox = QVBoxLayout(container)
        vbox.setContentsMargins(10, 6, 10, 6)
        vbox.setSpacing(4)

        firs = self.engine.available_fir_numbers()
        case_filter = self.engine.case_filter

        self._all_cases_checkbox = QCheckBox("All Cases")
        self._all_cases_checkbox.setChecked(case_filter is None)
        self._all_cases_checkbox.toggled.connect(self._on_case_filter_all_toggled)
        vbox.addWidget(self._all_cases_checkbox)

        if firs:
            rule = QFrame()
            rule.setFrameShape(QFrame.HLine)
            vbox.addWidget(rule)

        for fir in firs:
            checked = case_filter is None or fir in case_filter
            box = QCheckBox(f"FIR {fir}")
            box.setChecked(checked)
            box.toggled.connect(self._on_case_checkbox_toggled)
            vbox.addWidget(box)
            self._case_checkboxes[fir] = box

        action = QWidgetAction(self._case_filter_menu)
        action.setDefaultWidget(container)
        self._case_filter_menu.addAction(action)
        self._update_case_filter_label()

    def _on_case_filter_all_toggled(self, checked):
        for box in self._case_checkboxes.values():
            box.blockSignals(True)
            box.setChecked(checked)
            box.blockSignals(False)
        self.engine.case_filter = None if checked else set()
        self._apply_case_filter()

    def _on_case_checkbox_toggled(self, _checked=None):
        checked_firs = {fir for fir, box in self._case_checkboxes.items() if box.isChecked()}
        total = len(self._case_checkboxes)

        self._all_cases_checkbox.blockSignals(True)
        if total and len(checked_firs) == total:
            self._all_cases_checkbox.setChecked(True)
            self.engine.case_filter = None
        else:
            self._all_cases_checkbox.setChecked(False)
            self.engine.case_filter = checked_firs
        self._all_cases_checkbox.blockSignals(False)
        self._apply_case_filter()

    def _apply_case_filter(self):
        self.engine.rebuild_graph()
        self.graph = self.engine.graph
        self._network_analysis = self.engine.network_analysis
        self._update_case_filter_label()
        self.refresh_graph_view()

        case_filter = self.engine.case_filter
        timeout = 4000 if case_filter is None else 5000
        self.statusBar().showMessage(
            caserefs.describe_case_filter(case_filter), timeout)

    def _update_case_filter_label(self):
        self.case_filter_button.setText(caserefs.case_filter_label(
            self.engine.case_filter, len(self._case_checkboxes)))

    def _on_confidence_preview(self, value):
        self.confidence_label.setText("show all" if value == 0 else f"≥ {value / 100:.2f}")

    def _on_confidence_committed(self):
        """Filters the canvas by how well-evidenced each link is. This changes
        what is shown, not what is known; the ledger is untouched."""
        self.engine.min_confidence = self.confidence_slider.value() / 100.0
        self.engine.rebuild_graph()
        self.graph = self.engine.graph
        self._network_analysis = self.engine.network_analysis
        self.refresh_graph_view()
        self.statusBar().showMessage(
            f"Showing links with combined confidence "
            f"{self.confidence_label.text()}.", 4000)

    def _on_hypothesis_toggled(self, checked):
        self.engine.show_hypotheses = checked
        self.engine.rebuild_graph()
        self.graph = self.engine.graph
        self.refresh_graph_view()

    def _on_edge_clicked(self, u, v):
        """Clicking a line opens the evidence behind it."""
        if not hasattr(self, "open_evidence_tab"):
            return
        self.open_evidence_tab()
        rows = getattr(self, "_evidence_rows", [])
        for index, (a, b, _data) in enumerate(rows):
            if {a, b} == {u, v}:
                self.evidence_table.selectRow(index)
                self._on_evidence_row_clicked(index, 0)
                break

    def _update_scene_rect(self):
        """Sizes the scene to the cards plus a wide empty margin, so the
        canvas can always be dragged around (see SCENE_PAD)."""
        content = self.graph_scene.itemsBoundingRect()
        if content.isNull():
            return
        pad = max(SCENE_PAD, content.width(), content.height())
        self.graph_scene.setSceneRect(content.adjusted(-pad, -pad, pad, pad))

    def _create_node_item(self, name):
        pixmap = None
        photo_path = self._photo_abspath(name)
        if photo_path:
            loaded = QPixmap(photo_path)
            if not loaded.isNull():
                pixmap = loaded

        node_type = "person"
        if self.graph is not None and name in self.graph.nodes:
            node_type = self.graph.nodes[name].get("node_type", "person")
        alias_count = len(self.engine.merged_names(name)) if getattr(self, "engine", None) else 1

        return NodeItem(name, pixmap=pixmap, on_click=self._on_node_clicked,
                        node_type=node_type, alias_count=max(1, alias_count),
                        on_moved=self._on_node_moved,
                        subtitle=self._node_subtitle(name, node_type),
                        on_context=self._on_node_context)

    def _node_subtitle(self, name, node_type):
        """The second line on a card. Says what the person is in this
        investigation (their classified role and how many contacts they have)
        rather than repeating the entity type, which the accent bar and avatar
        colour already carry."""
        role = (self._network_analysis or {}).get(name, {}).get("role")
        degree = self.graph.degree(name) if (self.graph is not None and name in self.graph) else 0
        links = f"{degree} link{'s' if degree != 1 else ''}"
        if role:
            return f"{role} · {links}"
        if node_type and node_type != "person":
            return f"{node_type.capitalize()} · {links}"
        return links

    def _on_node_moved(self, name, scene_pos):
        """Records a dragged card's position in spring_layout's normalized
        space, so the next refresh_graph_view() can pin it via `fixed=`."""
        self._node_positions[name] = (scene_pos.x() / LAYOUT_SPREAD_X,
                                      -scene_pos.y() / LAYOUT_SPREAD_Y)

    def _add_edge_item(self, u, v, data=None):
        source, dest = self._node_items.get(u), self._node_items.get(v)
        if source is None or dest is None:
            return
        edge = EdgeItem(source, dest, u=u, v=v, data=data,
                        on_click=self._on_edge_clicked)
        self.graph_scene.addItem(edge)
        self._edge_items[(u, v)] = edge

    def _on_node_clicked(self, name):
        if self.link_mode_active:
            self._handle_link_click(name)
        else:
            self._populate_profile(name)

    def toggle_link_mode(self, checked):
        self.link_mode_active = checked
        self._link_source = None
        self.link_mode_action.setText("Link Mode: ON" if checked else "Link Mode")
        self._apply_link_mode_to_items()
        if checked:
            self.statusBar().showMessage(
                "Link mode ON — click two blocks in the graph to connect them.", 5000
            )
        else:
            self.statusBar().showMessage("Link mode off.", 3000)

    def _apply_link_mode_to_items(self):
        """While linking, cards stay put: a click there is picking an
        endpoint, not dragging a block out of position."""
        for item in self._node_items.values():
            item.setFlag(QGraphicsItem.ItemIsMovable, not self.link_mode_active)

    def _handle_link_click(self, node):
        if self._link_source is None:
            self._link_source = node
            self.statusBar().showMessage(f"Linking from {node} — click another block.", 5000)
            return
        if node == self._link_source:
            self._link_source = None
            self.statusBar().showMessage("Link cancelled.", 3000)
            return

        u, v = self._link_source, node
        self._link_source = None

        relation, ok = QInputDialog.getText(
            self, "Link Entities", f"Relation between {u} and {v}:", text="associate"
        )
        if not ok:
            return
        relation = relation.strip() or "associate"

        self.manual_links.append((u, v, relation))
        # Goes through the full rebuild so the link enters the evidence ledger
        # as an analyst-asserted claim rather than being patched onto the graph.
        self._sync_after_mutation()
        self.statusBar().showMessage(f"Linked {u} ↔ {v}  ({relation}).", 4000)
