"""Island map editor: textured terrain, placed objects, habitats, homes and the separate areas of each island file.

Tools: select / move / copy objects, place objects, make habitats, paint ground blocks (brushes, boxes, bucket fill),
ground height, blueprints (paste copies and saved builds), pick. The height bar above the map hides everything above
a height (look inside) or shows one layer at a time, where painting puts blocks at exactly that height (caves,
floating islands). Residents' home pins can be dragged onto another habitat. The 3D button (or the 3 key) shows the
island in 3D (gui/view3d.py), where the same tools work: blocks go on the face clicked and come off the block
clicked, objects are dragged along their own height, and the previews the 2D overlay draws are shown as boxes.
Both views hand the tools a gui.mesh3d.Hit: the 2D map knows the column under the pointer, the 3D view also the
height, the face and the object there.
Edits go into the island's own undo journal and the app's shared history; Save writes the island file
(after the usual automatic backup of the whole save folder).
"""
import math
import os
import sys
from collections import Counter, OrderedDict

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, QEasingCurve, Signal, QPoint
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap,
                           QPolygonF, QCursor)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QGraphicsItem, QGraphicsScene,
                               QGraphicsView, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QListView, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSlider,
                               QSpinBox,
                               QStackedWidget, QToolButton, QToolTip, QVBoxLayout, QWidget)

import pokopia_blueprint as pbp
import pokopia_extras as px
import pokopia_island as pi
import pokopia_items as pit
import pokopia_save as ps
from gui import mesh3d as m3
from gui import theme as T
from gui import widgets as W
from gui.pages.base import Page

DETAIL_ZOOM = 3.0     # textured tiles from this many screen pixels per block
HIRES_ZOOM = 9.0      # 16-pixel textures from here, 8-pixel below
ICON_ZOOM = 5.0       # objects drawn one by one from here
LABEL_ZOOM = 9.0      # habitat names from here
ARROW_ZOOM = 10.0     # facing arrows on objects from here
EDGE_ZOOM = 6.0       # outlines between full and empty cells in the one-layer view from here
MIN_ZOOM, MAX_ZOOM = 0.2, 64.0
TOOLS = [('select', 'Select and move', 'V'), ('place', 'Place objects', 'P'), ('paint', 'Paint ground', 'B'),
         ('habitat', 'Make a habitat', 'T'), ('height', 'Ground height', 'H'), ('stamp', 'Blueprints', 'S'),
         ('pick', 'Pick', 'I')]
HEIGHT_MODES = [('raise', 'Raise', 'Each click or stroke adds one layer of ground'),
                ('lower', 'Lower', 'Each click or stroke takes one layer away'),
                ('flatten', 'Flatten', 'Raise or lower everything you brush to one height')]
SHAPES = [('square', 'Brush', 'Paint where you click or drag'), ('box', 'Box', 'Drag a rectangle'),
          ('fill', 'Fill', 'Fill the whole connected patch')]
VIEW_MODES = [('all', 'All heights', 'Show everything (L: one layer)'),
              ('below', 'Look inside', 'Hide everything above the height on the right'),
              ('layer', 'One layer', 'One height at a time; painting puts blocks there (L)')]
ROT_NAMES = ['0°', '90°', '180°', '270°']
PLACE_AS = {649: 1158, 1651: 2971, 2645: 1352}     # item -> the variation the game itself places, when it is not the first
ZONE_GLYPH = {'island': 'map', 'center': 'home', 'dream': 'star', 'plot': 'pin'}


def pil_to_qimage(im):
    if im.mode != 'RGBA':
        im = im.convert('RGBA')
    return QImage(im.tobytes('raw', 'RGBA'), im.width, im.height, im.width * 4, QImage.Format_RGBA8888).copy()


def tool_icon(kind, color, size=22):
    """Hand-drawn tool icons, so they do not depend on an icon font."""
    r = 2.0
    pm = QPixmap(int(size * r), int(size * r))
    pm.setDevicePixelRatio(r)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    pen = QPen(c, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    s = size
    if kind == 'select':
        path = QPainterPath()
        path.moveTo(s * .28, s * .16)
        path.lineTo(s * .28, s * .80)
        path.lineTo(s * .44, s * .64)
        path.lineTo(s * .56, s * .88)
        path.lineTo(s * .66, s * .83)
        path.lineTo(s * .54, s * .60)
        path.lineTo(s * .76, s * .60)
        path.closeSubpath()
        p.setBrush(c)
        p.drawPath(path)
    elif kind == 'place':
        top = QPolygonF([QPointF(s * .5, s * .14), QPointF(s * .84, s * .32), QPointF(s * .5, s * .5), QPointF(s * .16, s * .32)])
        p.setBrush(QColor(c.red(), c.green(), c.blue(), 90))
        p.drawPolygon(top)
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(s * .16, s * .32), QPointF(s * .16, s * .68))
        p.drawLine(QPointF(s * .84, s * .32), QPointF(s * .84, s * .52))
        p.drawLine(QPointF(s * .5, s * .5), QPointF(s * .5, s * .86))
        p.drawLine(QPointF(s * .16, s * .68), QPointF(s * .5, s * .86))
        p.drawLine(QPointF(s * .68, s * .74), QPointF(s * .94, s * .74))
        p.drawLine(QPointF(s * .81, s * .61), QPointF(s * .81, s * .87))
    elif kind == 'paint':
        p.setBrush(c)
        p.save()
        p.translate(s * .62, s * .38)
        p.rotate(45)
        p.drawRoundedRect(QRectF(-s * .09, -s * .34, s * .18, s * .36), 2, 2)
        p.restore()
        path = QPainterPath()
        path.moveTo(s * .38, s * .58)
        path.cubicTo(s * .18, s * .62, s * .26, s * .84, s * .12, s * .88)
        path.cubicTo(s * .38, s * .92, s * .52, s * .78, s * .46, s * .66)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == 'habitat':
        p.setBrush(QColor(c.red(), c.green(), c.blue(), 60))
        p.drawRoundedRect(QRectF(s * .12, s * .5, s * .76, s * .36), 3, 3)
        p.setBrush(Qt.NoBrush)
        for x0 in (.26, .44, .62):
            p.drawLine(QPointF(s * x0, s * .62), QPointF(s * (x0 - .06), s * .18))
            p.drawLine(QPointF(s * x0, s * .62), QPointF(s * (x0 + .1), s * .26))
    elif kind in ('raise', 'height'):
        p.setBrush(QColor(c.red(), c.green(), c.blue(), 70))
        mount = QPolygonF([QPointF(s * .1, s * .86), QPointF(s * .4, s * .42), QPointF(s * .56, s * .62),
                           QPointF(s * .68, s * .5), QPointF(s * .92, s * .86)])
        p.drawPolygon(mount)
        p.drawLine(QPointF(s * .78, s * .12), QPointF(s * .78, s * .38))
        p.drawLine(QPointF(s * .68, s * .22), QPointF(s * .78, s * .12))
        p.drawLine(QPointF(s * .88, s * .22), QPointF(s * .78, s * .12))
    elif kind == 'level':
        p.drawLine(QPointF(s * .1, s * .62), QPointF(s * .9, s * .62))
        p.setBrush(QColor(c.red(), c.green(), c.blue(), 70))
        p.drawRect(QRectF(s * .1, s * .62, s * .8, s * .22))
        p.drawLine(QPointF(s * .3, s * .2), QPointF(s * .3, s * .48))
        p.drawLine(QPointF(s * .22, s * .4), QPointF(s * .3, s * .48))
        p.drawLine(QPointF(s * .38, s * .4), QPointF(s * .3, s * .48))
        p.drawLine(QPointF(s * .7, s * .48), QPointF(s * .7, s * .2))
        p.drawLine(QPointF(s * .62, s * .28), QPointF(s * .7, s * .2))
        p.drawLine(QPointF(s * .78, s * .28), QPointF(s * .7, s * .2))
    elif kind == 'pick':
        p.save()
        p.translate(s * .5, s * .5)
        p.rotate(45)
        p.setBrush(QColor(c.red(), c.green(), c.blue(), 80))
        p.drawRoundedRect(QRectF(-s * .07, -s * .1, s * .14, s * .5), 2, 2)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(-s * .13, -s * .42, s * .26, s * .3), 4, 4)
        p.restore()
    elif kind == 'stamp':
        # a blueprint: a sheet with a folded corner and a house drawn on it
        sheet = QPainterPath()
        sheet.moveTo(s * .14, s * .1)
        sheet.lineTo(s * .66, s * .1)
        sheet.lineTo(s * .86, s * .3)
        sheet.lineTo(s * .86, s * .9)
        sheet.lineTo(s * .14, s * .9)
        sheet.closeSubpath()
        p.setBrush(QColor(c.red(), c.green(), c.blue(), 55))
        p.drawPath(sheet)
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(QPolygonF([QPointF(s * .66, s * .1), QPointF(s * .66, s * .3), QPointF(s * .86, s * .3)]))
        p.setPen(QPen(c, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(s * .28, s * .56), QPointF(s * .5, s * .38), QPointF(s * .72, s * .56)]))
        p.drawPolyline(QPolygonF([QPointF(s * .34, s * .51), QPointF(s * .34, s * .76), QPointF(s * .66, s * .76),
                                  QPointF(s * .66, s * .51)]))
        p.drawLine(QPointF(s * .5, s * .76), QPointF(s * .5, s * .63))
    p.end()
    return pm


def dim_icon(kind, color, size=16):
    """2D: a flat map with a grid; 3D: a cube."""
    r = 2.0
    pm = QPixmap(int(size * r), int(size * r))
    pm.setDevicePixelRatio(r)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    p.setPen(QPen(c, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    s = size
    if kind == '2d':
        p.drawRoundedRect(QRectF(s * .12, s * .12, s * .76, s * .76), 2, 2)
        p.drawLine(QPointF(s * .5, s * .12), QPointF(s * .5, s * .88))
        p.drawLine(QPointF(s * .12, s * .5), QPointF(s * .88, s * .5))
    else:
        top = QPolygonF([QPointF(s * .5, s * .08), QPointF(s * .9, s * .28), QPointF(s * .5, s * .48),
                         QPointF(s * .1, s * .28)])
        p.drawPolygon(top)
        p.drawLine(QPointF(s * .1, s * .28), QPointF(s * .1, s * .72))
        p.drawLine(QPointF(s * .9, s * .28), QPointF(s * .9, s * .72))
        p.drawLine(QPointF(s * .5, s * .48), QPointF(s * .5, s * .92))
        p.drawLine(QPointF(s * .1, s * .72), QPointF(s * .5, s * .92))
        p.drawLine(QPointF(s * .9, s * .72), QPointF(s * .5, s * .92))
    p.end()
    return pm


def shape_icon(kind, color, size=18):
    """Brush shape icons for the paint and height panels."""
    r = 2.0
    pm = QPixmap(int(size * r), int(size * r))
    pm.setDevicePixelRatio(r)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    s = size
    p.setPen(QPen(c, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(QColor(c.red(), c.green(), c.blue(), 110))
    if kind == 'square':
        p.drawRect(QRectF(s * .18, s * .18, s * .64, s * .64))
    elif kind == 'box':
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(c, 1.4, Qt.DashLine))
        p.drawRect(QRectF(s * .14, s * .22, s * .72, s * .56))
        p.setPen(QPen(c, 1.5))
        p.setBrush(c)
        p.drawEllipse(QPointF(s * .14, s * .22), s * .07, s * .07)
        p.drawEllipse(QPointF(s * .86, s * .78), s * .07, s * .07)
    elif kind == 'fill':
        # a tipped bucket with a drop
        p.save()
        p.translate(s * .44, s * .5)
        p.rotate(-30)
        p.drawPolygon(QPolygonF([QPointF(-s * .26, -s * .2), QPointF(s * .26, -s * .2), QPointF(s * .2, s * .28),
                                 QPointF(-s * .2, s * .28)]))
        p.restore()
        p.setBrush(c)
        path = QPainterPath()
        path.moveTo(s * .82, s * .52)
        path.cubicTo(s * .74, s * .66, s * .72, s * .76, s * .82, s * .8)
        path.cubicTo(s * .92, s * .76, s * .9, s * .66, s * .82, s * .52)
        p.drawPath(path)
    p.end()
    return pm


def paint_qcolor(v):
    c = pi.PAINT_COLORS.get(v)
    return QColor(c[1]) if c else None


def _rgb(name):
    c = QColor(name)
    return c.red(), c.green(), c.blue()


def swatch_icon(v, size=14):
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(1, 1, size - 2, size - 2)
    if v in pi.PAINT_COLORS:
        p.setBrush(paint_qcolor(v))
        p.setPen(QPen(QColor(0, 0, 0, 90), 1))
        p.drawEllipse(r)
    else:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(T.P['muted']), 1.2))
        p.drawEllipse(r)
        p.drawLine(r.topRight() + QPointF(-2.5, 2.5), r.bottomLeft() + QPointF(2.5, -2.5))
    p.end()
    return QIcon(pm)


def draw_arrow(p, rect, d, size=None, fill=QColor(255, 255, 255, 235), edge=QColor(10, 14, 20, 200)):
    """A small triangle inside an object's footprint, pointing the way it faces."""
    fx, fz = pi.FRONT[d & 3]
    c = rect.center()
    ext = rect.width() / 2 if fx else rect.height() / 2
    side = rect.height() if fx else rect.width()
    L = size or max(0.22, min(0.55, min(ext, side / 2) * 0.62))
    tip = QPointF(c.x() + fx * (ext - 0.06), c.y() + fz * (ext - 0.06))
    base = QPointF(tip.x() - fx * L, tip.y() - fz * L)
    half = L * 0.62
    poly = QPolygonF([tip, QPointF(base.x() - fz * half, base.y() + fx * half),
                      QPointF(base.x() + fz * half, base.y() - fx * half)])
    pen = QPen(edge, 1.0)
    pen.setCosmetic(True)
    p.setPen(pen)
    p.setBrush(fill)
    p.drawPolygon(poly)


# ------------------------------------------------------------------------------------------------ scene items
class TerrainItem(QGraphicsItem):
    """Base image when zoomed out, textured chunk tiles when zoomed in; object footprints at mid zoom."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setFlag(QGraphicsItem.ItemUsesExtendedStyleOption)
        self.tiles = {8: OrderedDict(), 16: OrderedDict()}
        self.limit = {8: 260, 16: 72}
        self.pending = False
        self.exporting = False

    def boundingRect(self):
        v = self.page.view_data
        return QRectF(0, 0, v.isl.width, v.isl.height) if v else QRectF()

    def drop_tiles(self, keys=None):
        for cache in self.tiles.values():
            if keys is None:
                cache.clear()
            else:
                for k in keys:
                    cache.pop(k, None)

    def tile(self, tex, key, build):
        cache = self.tiles[tex]
        pm = cache.get(key)
        if pm is not None:
            cache.move_to_end(key)
            return pm
        if not build:
            return None
        from gui.maprender import render_tile
        pm = QPixmap.fromImage(pil_to_qimage(render_tile(self.page.view_data.isl, key[0], key[1], tex)))
        cache[key] = pm
        while len(cache) > self.limit[tex]:
            cache.popitem(last=False)
        return pm

    def paint(self, p, opt, widget=None):
        v = self.page.view_data
        if not v:
            return
        s = p.worldTransform().m11()
        r = opt.exposedRect
        isl = v.isl
        o = self.page.opts
        if s < DETAIL_ZOOM or not o['textures']:
            p.setRenderHint(QPainter.SmoothPixmapTransform, s < 1.6)
            p.drawPixmap(r, v.base_pm, r)
        else:
            tex = 16 if s >= HIRES_ZOOM else 8
            p.setRenderHint(QPainter.SmoothPixmapTransform, s * 1.0 / tex < 1.0)
            budget = 999 if self.exporting else 10
            missing = False
            tx0, tz0 = max(0, int(r.left()) // 32), max(0, int(r.top()) // 32)
            tx1, tz1 = min(isl.width // 32 - 1, int(r.right()) // 32), min(isl.height // 32 - 1, int(r.bottom()) // 32)
            cache = self.tiles[tex]
            for tz in range(tz0, tz1 + 1):
                for tx in range(tx0, tx1 + 1):
                    key = (tx, tz)
                    if key not in v.tiles_with_data:
                        continue
                    pm = cache.get(key)
                    if pm is None and budget > 0:
                        pm = self.tile(tex, key, True)
                        budget -= 1
                    elif pm is not None:
                        cache.move_to_end(key)
                    tr = QRectF(tx * 32, tz * 32, 32, 32)
                    if pm is None:
                        missing = True
                        p.drawPixmap(tr, v.base_pm, tr)
                    else:
                        e = 0.75 / s
                        p.drawPixmap(tr.adjusted(0, 0, e, e), pm, QRectF(0, 0, pm.width(), pm.height()))
            if missing and not self.pending:
                self.pending = True
                QTimer.singleShot(15, self._more)
        layer = self.page.view_mode == 'layer' and getattr(v, 'layer_pm', None) is not None
        if layer:
            # one-layer view: empty cells at the chosen height are veiled, the deeper the darker
            p.setRenderHint(QPainter.SmoothPixmapTransform, s < 1.0)
            p.drawPixmap(r, v.layer_pm, r)
        if o['objects'] and s < ICON_ZOOM:
            p.setRenderHint(QPainter.SmoothPixmapTransform, s < 1.6)
            p.setOpacity(0.92)
            p.drawPixmap(r, v.objects_pm, r)
            p.setOpacity(1.0)
        if o['contours'] and s >= 1.0:
            p.setOpacity(0.55)
            p.drawPixmap(r, v.contour_pm(), r)
            p.setOpacity(1.0)
        if self.page.tool == 'height' and self.page.show_heights:
            p.setRenderHint(QPainter.SmoothPixmapTransform, s < 1.6)
            p.setOpacity(0.7)
            p.drawPixmap(r, v.heights_pm(), r)
            p.setOpacity(1.0)
        if layer and s >= EDGE_ZOOM:
            self.layer_edges(p, isl, r, self.page.view_y)

    def layer_edges(self, p, isl, r, y):
        """Crisp outline where cells holding something at height y meet empty ones."""
        W, H = isl.width, isl.height
        x0, z0 = max(0, int(r.left())), max(0, int(r.top()))
        x1, z1 = min(W, int(r.right()) + 2), min(H, int(r.bottom()) + 2)
        if (x1 - x0) * (z1 - z0) > 90000:
            return
        top = isl.top_h
        path = QPainterPath()
        for z in range(z0, z1):
            row = z * W
            for x in range(x0, x1):
                t = top[row + x]
                if t == pi.NO_DATA:
                    continue
                full = t >= y
                if x + 1 < W and top[row + x + 1] != pi.NO_DATA and (top[row + x + 1] >= y) != full:
                    path.moveTo(x + 1, z)
                    path.lineTo(x + 1, z + 1)
                if z + 1 < H and top[row + W + x] != pi.NO_DATA and (top[row + W + x] >= y) != full:
                    path.moveTo(x, z + 1)
                    path.lineTo(x + 1, z + 1)
        pen = QPen(QColor(255, 255, 255, 225), 1.8)
        pen.setCosmetic(True)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    def _more(self):
        self.pending = False
        self.update()


class ObjectsItem(QGraphicsItem):
    """Placed objects drawn one by one (icons, connected fences, roof tiles) when zoomed in."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setFlag(QGraphicsItem.ItemUsesExtendedStyleOption)
        self.setZValue(2)
        self._fence_ver = None
        self.fences = {}

    def boundingRect(self):
        v = self.page.view_data
        return QRectF(0, 0, v.isl.width, v.isl.height) if v else QRectF()

    def fence_map(self, isl):
        if self._fence_ver != (id(isl), isl.objects_version):
            from gui.maprender import object_style
            self.fences = {}
            self.styles = {}
            for o in isl.objects:
                st = object_style(o)
                self.styles[o.handle] = st
                if st == 'fence':
                    for dy in (-1, 0, 1):
                        self.fences[(o.x, o.z, o.y + dy)] = o.item
            self._fence_ver = (id(isl), isl.objects_version)
        return self.fences

    def paint(self, p, opt, widget=None):
        page = self.page
        v = page.view_data
        s = p.worldTransform().m11()
        if not v or s < ICON_ZOOM or not page.opts['objects']:
            return
        isl = v.isl
        from gui.maprender import object_rgb
        r = opt.exposedRect
        fences = self.fence_map(isl)
        styles = self.styles
        assets = page.app.assets
        icons = page.opts['icons']
        arrows = page.opts['arrows'] and s >= ARROW_ZOOM
        layer_y = page.view_y if page.view_mode == 'layer' else None
        X0, Z0 = isl.x0, isl.z0
        objs = sorted((o for o in isl.objects_in(r.left() + X0 - 1, r.top() + Z0 - 1, r.right() + X0 + 1, r.bottom() + Z0 + 1)
                       if o.y <= isl.cut), key=lambda o: (o.y + o.h, o.w * o.dp))
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        thin = QPen(QColor(0, 0, 0, 90), 0)
        thin.setCosmetic(True)
        shadow = QColor(0, 0, 0, 55)
        cutpen = QPen(QColor(255, 255, 255, 170), 1.4, Qt.DashLine)
        cutpen.setCosmetic(True)
        for o in objs:
            x0, z0, x1, z1 = o.box
            rect = QRectF(x0 - X0, z0 - Z0, x1 - x0 + 1, z1 - z0 + 1)
            if isl.crosses_cut(o):
                p.setPen(cutpen)
                p.setBrush(Qt.NoBrush)
                p.drawRect(rect.adjusted(0.05, 0.05, -0.05, -0.05))
                continue
            st = styles.get(o.handle, 'item')
            # one-layer view: objects that do not reach the chosen height are dimmed
            p.setOpacity(1.0 if layer_y is None or o.covers_y(layer_y) else 0.38)
            self.draw_object(p, o, rect, st, s, QColor(*object_rgb(o)), fences, assets, icons, thin, shadow, X0, Z0)
            if arrows and st not in ('fence', 'plant', 'flat') and min(rect.width(), rect.height()) * s >= 9 \
                    and self.faces(o):
                draw_arrow(p, rect, o.dir)
            paint = o.extra & 0xFF
            if paint and o.item and s >= ICON_ZOOM * 2 and pi.dyeable(o.item):
                # painted: a dot in the corner (patterns show as a ring)
                pc = paint_qcolor(paint)
                d = min(0.34, rect.width() * 0.3)
                p.setPen(QPen(QColor(255, 255, 255, 220), 0))
                p.setBrush(pc if pc else Qt.NoBrush)
                p.drawEllipse(QRectF(rect.right() - d - 0.06, rect.top() + 0.06, d, d))
        p.setOpacity(1.0)

    _faces = {}

    @classmethod
    def faces(cls, o):
        """Arrows only on things whose facing matters (furniture, lights, doors, buildings), not on grass, stones
        and other scatter, which the game turns at random. Selected and hovered objects always show one."""
        v = cls._faces.get(o.item)
        if v is None:
            v = cls._faces[o.item] = bool(o.item) and pit.category(o.item) in ('furniture', 'lighting', 'kits',
                                                                               'building')
        return v

    def draw_object(self, p, o, rect, st, s, col, fences, assets, icons, thin, shadow, X0, Z0):
        """One object in its style: fence posts joined to their neighbours, roof tiles, flat paths, icons."""
        if st == 'fence':
            cx, cz = o.x - X0 + 0.5, o.z - Z0 + 0.5
            pen = QPen(col.darker(130), 0.32, Qt.SolidLine, Qt.RoundCap)
            p.setPen(pen)
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if fences.get((o.x + dx, o.z + dz, o.y)) == o.item:
                    p.drawLine(QPointF(cx, cz), QPointF(cx + dx * 0.5, cz + dz * 0.5))
            pen = QPen(col.lighter(115), 0.18, Qt.SolidLine, Qt.RoundCap)
            p.setPen(pen)
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if fences.get((o.x + dx, o.z + dz, o.y)) == o.item:
                    p.drawLine(QPointF(cx, cz), QPointF(cx + dx * 0.5, cz + dz * 0.5))
            p.setPen(Qt.NoPen)
            p.setBrush(col.darker(140))
            p.drawRoundedRect(QRectF(cx - 0.2, cz - 0.2, 0.4, 0.4), 0.08, 0.08)
            return
        if st in ('roof', 'struct'):
            p.setPen(thin)
            p.setBrush(col if st == 'roof' else QColor(176, 166, 150, 230))
            p.drawRect(rect)
            if st == 'roof' and s >= 10:
                p.setPen(QPen(col.darker(125), 0))
                for k in range(1, int(rect.height() * 3)):
                    yy = rect.top() + k / 3
                    p.drawLine(QPointF(rect.left(), yy), QPointF(rect.right(), yy))
            return
        if st == 'flat':
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col.red(), col.green(), col.blue(), 215))
            p.drawRect(rect.adjusted(0.04, 0.04, -0.04, -0.04))
            if icons and o.item and min(rect.width(), rect.height()) * s >= 18:
                pm = assets.item(o.item, max(16, min(96, int(min(rect.width(), rect.height()) * s))))
                p.setOpacity(0.85)
                p.drawPixmap(rect.adjusted(0.08, 0.08, -0.08, -0.08), pm, QRectF(0, 0, pm.width(), pm.height()))
                p.setOpacity(1.0)
            return
        # items, plants and big objects
        side = min(rect.width(), rect.height())
        if st == 'big':
            p.setPen(QPen(QColor(255, 255, 255, 120), 0))
            p.setBrush(QColor(col.red(), col.green(), col.blue(), 120))
            p.drawRoundedRect(rect.adjusted(0.1, 0.1, -0.1, -0.1), 0.4, 0.4)
            side = min(max(rect.width(), rect.height()) * 0.8, side * 1.6)
        scale = 0.82 if st == 'plant' else 1.04
        size = side * scale
        if not icons or not o.item or size * s < 7:
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(rect.adjusted(0.12, 0.12, -0.12, -0.12), 0.2, 0.2)
            return
        c = rect.center()
        p.setPen(Qt.NoPen)
        p.setBrush(shadow)
        p.drawEllipse(QPointF(c.x() + size * 0.06, c.y() + size * 0.30), size * 0.38, size * 0.16)
        pm = assets.item(o.item, max(16, min(128, int(size * s))))
        p.drawPixmap(QRectF(c.x() - size / 2, c.y() - size / 2, size, size), pm, QRectF(0, 0, pm.width(), pm.height()))


class HabitatsItem(QGraphicsItem):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setZValue(3)
        self.setFlag(QGraphicsItem.ItemUsesExtendedStyleOption)

    def boundingRect(self):
        v = self.page.view_data
        return QRectF(0, 0, v.isl.width, v.isl.height) if v else QRectF()

    def paint(self, p, opt, widget=None):
        page = self.page
        v = page.view_data
        if not v or not page.opts['habitats']:
            return
        isl = v.isl
        s = p.worldTransform().m11()
        p.setRenderHint(QPainter.Antialiasing)
        acc = QColor(T.P['gold'])
        for h in isl.habitats:
            rect = QRectF(h.min[0] - isl.x0, h.min[2] - isl.z0, h.max[0] - h.min[0] + 1, h.max[2] - h.min[2] + 1)
            sel = page.sel_habitat is h
            pen = QPen(QColor(255, 255, 255, 230) if sel else acc, 2.4 if sel else 1.5, Qt.DashLine)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(QColor(acc.red(), acc.green(), acc.blue(), 60 if sel else 26))
            rad = min(0.6, rect.width() / 3)
            p.drawRoundedRect(rect, rad, rad)
        show = [h for h in (page.sel_habitat, page.hover_habitat) if h is not None and h in isl.habitats]
        if not show:
            return
        # labels in screen space
        tr = p.worldTransform()
        p.save()
        p.resetTransform()
        f = T.font(8.5, QFont.DemiBold)
        p.setFont(f)
        fm = QFontMetrics(f)
        for h in dict.fromkeys(show):
            pt = tr.map(QPointF((h.min[0] + h.max[0] + 1) / 2 - isl.x0, h.min[2] - isl.z0))
            text = h.name
            w = fm.horizontalAdvance(text) + 14
            lr = QRectF(pt.x() - w / 2, pt.y() - 22, w, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(20, 16, 4, 205))
            p.drawRoundedRect(lr, 9, 9)
            p.setPen(QColor(T.P['gold']).lighter(130))
            p.drawText(lr, Qt.AlignCenter, text)
        p.restore()


class GridItem(QGraphicsItem):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setZValue(1.5)
        self.setFlag(QGraphicsItem.ItemUsesExtendedStyleOption)

    def boundingRect(self):
        v = self.page.view_data
        return QRectF(0, 0, v.isl.width, v.isl.height) if v else QRectF()

    def paint(self, p, opt, widget=None):
        v = self.page.view_data
        if not v or not self.page.opts['grid']:
            return
        pen = QPen(QColor(255, 255, 255, 50), 0)
        pen.setCosmetic(True)
        p.setPen(pen)
        isl = v.isl
        s = p.worldTransform().m11()
        step = 1 if s >= 14 else 32
        r = opt.exposedRect.intersected(self.boundingRect())
        x0, x1 = int(r.left()) // step * step, int(r.right()) + 1
        z0, z1 = int(r.top()) // step * step, int(r.bottom()) + 1
        for x in range(x0, x1 + 1, step):
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
        for z in range(z0, z1 + 1, step):
            p.drawLine(QPointF(r.left(), z), QPointF(r.right(), z))


class OverlayItem(QGraphicsItem):
    """Selection, hover, placement ghost, brush outline and box selection."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setZValue(8)

    def boundingRect(self):
        v = self.page.view_data
        return QRectF(-64, -64, v.isl.width + 128, v.isl.height + 128) if v else QRectF()

    def update(self, *args):
        """Redraw; the 3D view, when it is on, shows the same previews (every change of them comes through here)."""
        super().update(*args)
        self.page.overlay_changed()

    def mapped(self, pt):
        """Scene point to device pixels (for labels drawn after resetTransform)."""
        return self._tr.map(pt)

    def paint(self, p, opt, widget=None):
        page = self.page
        v = page.view_data
        if not v:
            return
        isl = v.isl
        X0, Z0 = isl.x0, isl.z0
        p.setRenderHint(QPainter.Antialiasing)
        acc = QColor(T.P['accent'])
        self._tr = p.worldTransform()
        s = self._tr.m11()
        # the area of a box selection (copies take the blocks inside it too)
        if page.sel_box and page.tool == 'select' and not (page.drag and page.drag.get('kind') == 'box'):
            bx0, bz0, bx1, bz1 = page.sel_box
            pen = QPen(acc, 1.4, Qt.DashLine)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(QColor(acc.red(), acc.green(), acc.blue(), 22))
            p.drawRect(QRectF(bx0 - X0, bz0 - Z0, bx1 - bx0 + 1, bz1 - bz0 + 1))
        # selection
        for hnd in page.selection:
            o = isl.by_handle.get(hnd)
            if not o:
                continue
            x0, z0, x1, z1 = o.box
            if page.drag and page.drag.get('kind') == 'move':
                dx, dz = page.drag['dx'], page.drag['dz']
                x0, x1, z0, z1 = x0 + dx, x1 + dx, z0 + dz, z1 + dz
            rect = QRectF(x0 - X0, z0 - Z0, x1 - x0 + 1, z1 - z0 + 1)
            bad = page.drag and page.drag.get('kind') == 'move' and page.drag.get('bad')
            c = QColor(T.P['danger']) if bad else acc
            pen = QPen(c, 2.2)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(QColor(c.red(), c.green(), c.blue(), 55))
            p.drawRoundedRect(rect, 0.15, 0.15)
            if page.opts['arrows'] and s >= 3 and min(rect.width(), rect.height()) * s >= 7:
                draw_arrow(p, rect, o.dir, fill=QColor(255, 255, 255, 245), edge=c.darker(160))
        # hover
        if page.hover_obj is not None and page.tool in ('select', 'pick') and not page.drag:
            o = isl.by_handle.get(page.hover_obj)
            if o and o.handle not in page.selection:
                x0, z0, x1, z1 = o.box
                pen = QPen(QColor(255, 255, 255, 200), 1.4)
                pen.setCosmetic(True)
                p.setPen(pen)
                p.setBrush(QColor(255, 255, 255, 28))
                rect = QRectF(x0 - X0, z0 - Z0, x1 - x0 + 1, z1 - z0 + 1)
                p.drawRoundedRect(rect, 0.15, 0.15)
                if page.opts['arrows'] and min(rect.width(), rect.height()) * s >= 7:
                    draw_arrow(p, rect, o.dir)
        # placement ghost
        g = page.ghost
        if g and page.tool == 'place':
            var, x, y, z, d, ok = g
            item, w, h, dp = pi.part_size(var)
            x0, z0, x1, z1 = pi.box_of(x, z, d, w, dp)
            rect = QRectF(x0 - X0, z0 - Z0, x1 - x0 + 1, z1 - z0 + 1)
            c = acc if ok else QColor(T.P['danger'])
            pen = QPen(c, 2)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(QColor(c.red(), c.green(), c.blue(), 70))
            p.drawRect(rect)
            if item:
                pm = page.app.assets.item(item, 64)
                side = min(rect.width(), rect.height()) * 0.95
                cc = rect.center()
                p.setOpacity(0.85 if ok else 0.45)
                p.drawPixmap(QRectF(cc.x() - side / 2, cc.y() - side / 2, side, side), pm, QRectF(0, 0, pm.width(), pm.height()))
                p.setOpacity(1.0)
            # facing arrow
            fx, fz = pi.local_to_world(x, z, d, 0, 0)
            ax, az = pi.local_to_world(x, z, d, 0, 1)
            pen = QPen(QColor(255, 255, 255, 200), 1.6)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.drawLine(QPointF(fx - X0 + 0.5, fz - Z0 + 0.5), QPointF(fx - X0 + 0.5 - (ax - fx) * 0.45, fz - Z0 + 0.5 - (az - fz) * 0.45))
        # brush
        b = page.brush_at
        shape = page.shape()
        if b and page.tool in ('paint', 'height'):
            col = acc if page.tool == 'paint' else QColor(T.P['sky'] if page.height_mode != 'flatten' else T.P['gold'])
            if page.tool == 'paint' and page.view_mode == 'layer' and page.erasing():
                col = QColor(T.P['danger'])
            pen = QPen(QColor(255, 255, 255, 230), 1.5)
            pen.setCosmetic(True)
            rect_drag = page.drag and page.drag.get('kind') == 'rect'
            if rect_drag:
                (ax, az), (cx, cz) = page.drag['a'], page.drag['b']
                rx0, rx1 = sorted((ax, cx))
                rz0, rz1 = sorted((az, cz))
                if page.drag.get('erase'):
                    col = QColor(T.P['danger'])
                p.setPen(pen)
                p.setBrush(QColor(col.red(), col.green(), col.blue(), 80))
                rect = QRectF(rx0 - X0, rz0 - Z0, rx1 - rx0 + 1, rz1 - rz0 + 1)
                p.drawRect(rect)
                p.save()
                p.resetTransform()
                _draw_tag(p, self.mapped(rect.bottomRight()), f'{rx1 - rx0 + 1} × {rz1 - rz0 + 1}')
                p.restore()
            elif shape == 'fill' and page.tool == 'paint':
                fp = page.fill_preview
                if fp and fp.get('img') is not None:
                    p.setRenderHint(QPainter.SmoothPixmapTransform, False)
                    fx0, fz0 = fp['origin']
                    p.setOpacity(0.55)
                    p.drawImage(QRectF(fx0 - X0, fz0 - Z0, fp['img'].width(), fp['img'].height()), fp['img'])
                    p.setOpacity(1.0)
                p.setPen(pen)
                p.setBrush(QColor(col.red(), col.green(), col.blue(), 120))
                p.drawRect(QRectF(b[0] - X0, b[1] - Z0, 1, 1))
                if fp:
                    p.save()
                    p.resetTransform()
                    n = len(fp['cells'])
                    if not fp['complete']:
                        _draw_tag(p, self.mapped(QPointF(b[0] - X0 + 0.5, b[1] - Z0 + 0.5)),
                                  f'Too big: over {n - 1:,} blocks', T.P['danger'])
                    else:
                        _draw_tag(p, self.mapped(QPointF(b[0] - X0 + 0.5, b[1] - Z0 + 0.5)),
                                  f'{"Remove" if page.erasing() else "Fill"} {n:,} block{"s" if n != 1 else ""}')
                    p.restore()
            else:
                cells = page.brush_cells(*b)
                path = QPainterPath()
                for wx, wz in cells:
                    path.addRect(QRectF(wx - X0, wz - Z0, 1, 1))
                p.setPen(pen)
                p.setBrush(QColor(col.red(), col.green(), col.blue(), 70))
                p.drawPath(path.simplified())
            if page.tool == 'height' and not rect_drag:
                self.height_labels(p, isl, b)
            elif page.tool == 'paint' and page.view_mode == 'layer' and not rect_drag and shape != 'fill':
                st = isl.layer_state(b[0], page.view_y, b[1])
                if st:
                    p.save()
                    p.resetTransform()
                    what = ('empty' if st[0] == 'empty' else 'object' if st[0] == 'object' else pi.block_name(st[1]))
                    _draw_tag(p, self.mapped(QPointF(b[0] - X0 + 0.5, b[1] - Z0 + 0.5)),
                              f'Y {page.view_y}: {what}')
                    p.restore()
        if page.tool == 'habitat' and page.stamp_ghost:
            ok, parts = page.stamp_ghost
            c = acc if ok else QColor(T.P['danger'])
            wpen = QPen(QColor(120, 200, 255), 1.4)
            wpen.setCosmetic(True)
            for x, z, bid in getattr(page, 'stamp_liquids', []):
                p.setPen(wpen)
                p.setBrush(QColor(60, 150, 230, 150) if bid != 386 else QColor(255, 120, 30, 150))
                p.drawRect(QRectF(x - X0, z - Z0, 1, 1))
            pen = QPen(c, 1.6)
            pen.setCosmetic(True)
            for var, x, y, z, d in parts:
                item, w, h, dp = pi.part_size(var)
                bx0, bz0, bx1, bz1 = pi.box_of(x, z, d, w, dp)
                rect = QRectF(bx0 - X0, bz0 - Z0, bx1 - bx0 + 1, bz1 - bz0 + 1)
                p.setPen(pen)
                p.setBrush(QColor(c.red(), c.green(), c.blue(), 60))
                p.drawRect(rect)
                if item:
                    pm = page.app.assets.item(item, 48)
                    side = min(rect.width(), rect.height()) * 0.92
                    cc = rect.center()
                    p.setOpacity(0.9 if ok else 0.5)
                    p.drawPixmap(QRectF(cc.x() - side / 2, cc.y() - side / 2, side, side), pm, QRectF(0, 0, pm.width(), pm.height()))
                    p.setOpacity(1.0)
        # blueprint / paste ghost
        pl = page.paste_plan
        if page.tool == 'stamp' and pl is not None and page.brush_at:
            ok = pl.problem is None
            c = acc if ok else QColor(T.P['danger'])
            img = page.paste_image()
            p.setRenderHint(QPainter.SmoothPixmapTransform, False)
            if img is not None:
                p.setOpacity(0.8 if ok else 0.5)
                p.drawImage(QRectF(pl.x0 - X0, pl.z0 - Z0, pl.w, pl.d), img)
                p.setOpacity(1.0)
            pen = QPen(c, 1.8, Qt.DashLine)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(QColor(c.red(), c.green(), c.blue(), 30))
            p.drawRect(QRectF(pl.x0 - X0, pl.z0 - Z0, pl.w, pl.d))
            opn = QPen(c, 1.2)
            opn.setCosmetic(True)
            icons = s * 1.0 >= 4 and len(pl.objects) <= 400
            for var, x, y, z, d, _, _ in pl.objects:
                item, w, h, dp = pi.part_size(var)
                bx0, bz0, bx1, bz1 = pi.box_of(x, z, d, w, dp)
                rect = QRectF(bx0 - X0, bz0 - Z0, bx1 - bx0 + 1, bz1 - bz0 + 1)
                p.setPen(opn)
                p.setBrush(QColor(c.red(), c.green(), c.blue(), 50))
                p.drawRect(rect)
                if icons and item:
                    pm = page.app.assets.item(item, 48)
                    side = min(rect.width(), rect.height()) * 0.92
                    cc = rect.center()
                    p.setOpacity(0.9 if ok else 0.5)
                    p.drawPixmap(QRectF(cc.x() - side / 2, cc.y() - side / 2, side, side), pm,
                                 QRectF(0, 0, pm.width(), pm.height()))
                    p.setOpacity(1.0)
                if page.opts['arrows'] and s >= ARROW_ZOOM and min(rect.width(), rect.height()) * s >= 9:
                    draw_arrow(p, rect, d)
            if ok and pl.clear:
                xpen = QPen(QColor(T.P['danger']), 1.6)
                xpen.setCosmetic(True)
                p.setPen(xpen)
                for h in pl.clear:
                    o = isl.by_handle.get(h)
                    if o:
                        cx, cz = o.x - X0, o.z - Z0
                        p.drawLine(QPointF(cx + 0.2, cz + 0.2), QPointF(cx + 0.8, cz + 0.8))
                        p.drawLine(QPointF(cx + 0.8, cz + 0.2), QPointF(cx + 0.2, cz + 0.8))
            p.save()
            p.resetTransform()
            lift = f' (+{page.paste_lift})' if page.paste_lift > 0 else f' ({page.paste_lift})' if page.paste_lift else ''
            text = f'Y {pl.y0}{lift}' + (f'  ·  {pl.problem}' if pl.problem else
                                         f'  ·  clears {len(pl.clear)} plant{"s" if len(pl.clear) != 1 else ""} '
                                         f'or stone{"s" if len(pl.clear) != 1 else ""}' if pl.clear else '')
            _draw_tag(p, self.mapped(QPointF(page.brush_at[0] - X0 + 0.5, page.brush_at[1] - Z0 + 0.5)), text,
                      '#ffffff' if ok else T.P['danger'])
            p.restore()
        # dragging a resident's home pin onto a habitat
        hd = page.home_drag
        if hd:
            tgt, why = hd.get('target'), hd.get('why')
            col = QColor(T.P['danger']) if why else QColor(T.P['gold']) if hd.get('swap') is not None else QColor(T.P['accent'])
            if tgt is not None:
                rect = QRectF(tgt.min[0] - X0, tgt.min[2] - Z0, tgt.max[0] - tgt.min[0] + 1, tgt.max[2] - tgt.min[2] + 1)
                pen = QPen(col, 2.4)
                pen.setCosmetic(True)
                p.setPen(pen)
                p.setBrush(QColor(col.red(), col.green(), col.blue(), 70))
                p.drawRoundedRect(rect, 0.5, 0.5)
            a, bpt = hd['from'], hd['pos']
            pen = QPen(QColor(255, 255, 255, 200), 1.6, Qt.DashLine)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.drawLine(a, bpt)
            p.save()
            p.resetTransform()
            pt = self.mapped(bpt)
            pm = page.app.assets.villager(hd['index'], 36, circle=True)
            p.setOpacity(0.9)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#ffffff'))
            p.drawEllipse(pt, 20, 20)
            p.drawPixmap(QRectF(pt.x() - 18, pt.y() - 18, 36, 36), pm, QRectF(0, 0, pm.width(), pm.height()))
            p.setOpacity(1.0)
            _draw_tag(p, pt + QPointF(6, 0), hd.get('text', ''), T.P['danger'] if why else '#ffffff')
            p.restore()
        # box selection (its corners are world points)
        if page.drag and page.drag.get('kind') == 'box':
            (ax, az), (bx, bz) = page.drag['a'], page.drag['b']
            rect = QRectF(QPointF(ax - X0, az - Z0), QPointF(bx - X0, bz - Z0)).normalized()
            pen = QPen(acc, 1.2, Qt.DashLine)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(QColor(acc.red(), acc.green(), acc.blue(), 40))
            p.drawRect(rect)


def _height_label_text(page, col):
    y = col[2]
    m = page.height_mode
    if m == 'flatten':
        return f'Y {y} → {page.flatten_y}' if y != page.flatten_y else f'Y {y} ✓'
    return f'Y {y} → {y + 1 if m == "raise" else y - 1}'


def _draw_tag(p, pt, text, color='#ffffff'):
    f = T.font(9, QFont.Bold)
    p.setFont(f)
    w = QFontMetrics(f).horizontalAdvance(text) + 16
    r = QRectF(pt.x() + 16, pt.y() - 30, w, 22)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(10, 16, 24, 225))
    p.drawRoundedRect(r, 11, 11)
    p.setPen(QColor(color))
    p.drawText(r, Qt.AlignCenter, text)


def _overlay_height_labels(self, p, isl, b):
    """Ground height of each block around the cursor, plus a tag saying what a click will do."""
    page = self.page
    tr = p.worldTransform()
    s = tr.m11()
    X0, Z0 = isl.x0, isl.z0
    p.save()
    p.resetTransform()
    if s >= 16:
        f = T.font(max(7, min(11, s * 0.28)), QFont.DemiBold)
        p.setFont(f)
        for dz in range(-6, 7):
            for dx in range(-6, 7):
                col = isl.column(b[0] + dx, b[1] + dz)
                if not col:
                    continue
                c = tr.map(QPointF(b[0] + dx - X0 + 0.5, b[1] + dz - Z0 + 0.5))
                r = QRectF(c.x() - 20, c.y() - 10, 40, 20)
                p.setPen(QColor(0, 0, 0, 170))
                p.drawText(r.translated(1, 1), Qt.AlignCenter, str(col[2]))
                p.setPen(QColor('#ffffff'))
                p.drawText(r, Qt.AlignCenter, str(col[2]))
    col = isl.column(*b)
    if col:
        _draw_tag(p, tr.map(QPointF(b[0] - X0 + 0.5, b[1] - Z0 + 0.5)), _height_label_text(page, col),
                  T.P['gold'] if page.height_mode == 'flatten' else '#ffffff')
    p.restore()


OverlayItem.height_labels = _overlay_height_labels


class ZoneLabel(QGraphicsItem):
    """Name tag for one area of the island file, readable at any zoom; click to fly there."""

    def __init__(self, page, zone, pos):
        super().__init__()
        self.page, self.zone = page, zone
        self.setPos(pos)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setZValue(7)
        self.hover = False
        f = T.font(9, QFont.DemiBold)
        self.f = f
        self.w = QFontMetrics(f).horizontalAdvance(zone.title) + 40
        self.setToolTip(zone.note)

    def boundingRect(self):
        return QRectF(-self.w / 2, -34, self.w, 28)

    def compact(self):
        x0, z0, x1, z1 = self.zone.box
        return self.zone.kind != 'island' and (x1 - x0) * self.page.view.zoom() < self.w * 1.1

    def paint(self, p, opt, widget=None):
        if not self.page.opts['areas']:
            return
        p.setRenderHint(QPainter.Antialiasing)
        if self.compact() and not self.hover:
            glyph = T.G.get(ZONE_GLYPH.get(self.zone.kind, 'pin'), '')
            p.setPen(QPen(QColor(255, 255, 255, 60), 1))
            p.setBrush(QColor(10, 16, 24, 225))
            p.drawEllipse(QPointF(0, -20), 13, 13)
            p.drawPixmap(QRectF(-8, -28, 16, 16), T.glyph_pixmap(glyph, 16, T.P['accent']), QRectF(0, 0, 32, 32))
            return
        r = self.boundingRect()
        p.setPen(QPen(QColor(T.P['accent']) if self.hover else QColor(255, 255, 255, 60), 1))
        p.setBrush(QColor(10, 16, 24, 225))
        p.drawRoundedRect(r, 14, 14)
        glyph = T.G.get(ZONE_GLYPH.get(self.zone.kind, 'pin'), '')
        p.drawPixmap(QRectF(r.left() + 9, r.top() + 6, 16, 16), T.glyph_pixmap(glyph, 16, T.P['accent']),
                     QRectF(0, 0, 32, 32))
        p.setFont(self.f)
        p.setPen(QColor('#ffffff'))
        p.drawText(r.adjusted(30, 0, -10, 0), Qt.AlignVCenter | Qt.AlignLeft, self.zone.title)

    def hoverEnterEvent(self, e):
        self.hover = True
        self.setZValue(7.5)
        self.update()

    def hoverLeaveEvent(self, e):
        self.hover = False
        self.setZValue(7)
        self.update()

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        self.page.fly_zone(self.zone)


class HomeMarker(QGraphicsItem):
    """A resident portrait pin that keeps its screen size at every zoom."""
    R = 15

    def __init__(self, page, index, name, pos):
        super().__init__()
        self.page, self.index, self.name = page, index, name
        self.setPos(pos)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setZValue(5)
        self.hover = False
        self.press = None
        self.setToolTip(f'{name}\'s home  ·  Click: open  ·  Drag: move to another habitat')

    def boundingRect(self):
        return QRectF(-90, -self.R * 2 - 16, 180, self.R * 2 + 44)

    def paint(self, p, opt, widget=None):
        z = self.page.view.zoom()
        if self.page.tool not in ('select', 'pick') and not self.hover and z > ICON_ZOOM:
            p.setOpacity(0.55)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        hl = self.index == self.page.highlight or self.hover
        if not hl and z < 3.5:
            # zoomed out: a small portrait dot, so neighbouring homes stay readable
            r = 7 if z < 1.5 else 9
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#ffffff'))
            p.drawEllipse(QPointF(0, -r), r + 1.6, r + 1.6)
            pm = self.page.app.assets.villager(self.index, 2 * r, circle=True)
            p.drawPixmap(QRectF(-r, -2 * r, 2 * r, 2 * r), pm, QRectF(0, 0, pm.width(), pm.height()))
            return
        R = self.R + (4 if hl else 0)
        cy = -R - 9
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawEllipse(QPointF(0, 1), 5, 2.5)
        tail = QPainterPath()
        tail.moveTo(-6, cy + R - 3)
        tail.lineTo(0, 0)
        tail.lineTo(6, cy + R - 3)
        tail.closeSubpath()
        ring = QColor(T.P['gold']) if hl else QColor('#ffffff')
        p.setBrush(ring)
        p.drawPath(tail)
        p.drawEllipse(QPointF(0, cy), R + 2.5, R + 2.5)
        pm = self.page.app.assets.villager(self.index, 2 * R, circle=True)
        p.drawPixmap(QRectF(-R, cy - R, 2 * R, 2 * R), pm, QRectF(0, 0, pm.width(), pm.height()))
        if hl or z >= 22:
            f = T.font(8.5, QFont.Bold)
            p.setFont(f)
            w = QFontMetrics(f).horizontalAdvance(self.name) + 14
            lr = QRectF(-w / 2, 6, w, 18)
            p.setBrush(QColor(12, 18, 26, 215))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(lr, 9, 9)
            p.setPen(QColor('#ffffff'))
            p.drawText(lr, Qt.AlignCenter, self.name)

    def hoverEnterEvent(self, e):
        self.hover = True
        self.setZValue(6)
        self.update()

    def hoverLeaveEvent(self, e):
        self.hover = False
        self.setZValue(5)
        self.update()

    def mousePressEvent(self, e):
        if self.page.tool not in ('select', 'pick') or e.button() != Qt.LeftButton:
            e.ignore()
            return
        self.press = e.screenPos()
        e.accept()

    def mouseMoveEvent(self, e):
        if self.press is None:
            return
        if self.page.home_drag is None:
            if (e.screenPos() - self.press).manhattanLength() < 8:
                return
            self.page.start_home_drag(self.index, self.pos())
        self.page.drag_home(e.scenePos())

    def mouseReleaseEvent(self, e):
        self.press = None
        if self.page.home_drag is not None:
            self.page.drop_home(e.scenePos())
        else:
            self.page.open_resident(self.index)


# ------------------------------------------------------------------------------------------------ the view
class MapView(QGraphicsView):
    zoomed = Signal(float)

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setStyleSheet('QGraphicsView { background: transparent; border: none; }')
        self.anim = None
        self.pan = None
        self.space = False

    def zoom(self):
        return self.transform().m11()

    def set_zoom(self, z, anchor=None):
        z = max(MIN_ZOOM, min(MAX_ZOOM, z))
        f = z / self.zoom()
        if anchor is not None:
            old = self.transformationAnchor()
            self.setTransformationAnchor(QGraphicsView.NoAnchor)
            before = self.mapToScene(anchor)
            self.scale(f, f)
            after = self.mapToScene(anchor)
            d = after - before
            self.translate(d.x(), d.y())
            self.setTransformationAnchor(old)
        else:
            self.scale(f, f)
        self.zoomed.emit(self.zoom())

    def wheelEvent(self, e):
        d = e.angleDelta()
        if e.modifiers() & Qt.AltModifier and self.page.view_mode != 'all':
            # Alt turns the wheel into the height of the layer (Qt reports it on the x axis with Alt held)
            n = d.y() or d.x()
            if n:
                self.page.step_layer(1 if n > 0 else -1)
            return
        steps = d.y() / 120
        self.set_zoom(self.zoom() * (1.2 ** steps), e.position().toPoint())

    def scene_pt(self, e):
        return self.mapToScene(e.position().toPoint())

    def hit(self, e):
        """The page's tools get a Hit: the column under the pointer (the 2D map knows no height)."""
        return self.page.hit2d(self.scene_pt(e))

    def mousePressEvent(self, e):
        self.setFocus()
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and self.space):
            self.pan = e.position()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            return
        item = self.itemAt(e.position().toPoint())
        if isinstance(item, (ZoneLabel, HomeMarker)) and e.button() == Qt.LeftButton:
            if not (isinstance(item, HomeMarker) and self.page.tool not in ('select', 'pick')):
                return super().mousePressEvent(e)
        if not self.page.press(self.hit(e), e):
            # nothing handled it: pan with the left button
            if e.button() in (Qt.LeftButton, Qt.RightButton):
                self.pan = e.position()
                self.viewport().setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self.pan is not None:
            d = e.position() - self.pan
            self.pan = e.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            self.page.minimap.update()
            return
        super().mouseMoveEvent(e)
        self.page.move(self.hit(e), e)

    def mouseReleaseEvent(self, e):
        if self.pan is not None:
            self.pan = None
            self.viewport().setCursor(self.page.cursor_for_tool())
            return
        super().mouseReleaseEvent(e)
        self.page.release(self.hit(e), e)

    def mouseDoubleClickEvent(self, e):
        if self.page.tool == 'select':
            self.fly_to(self.scene_pt(e), self.zoom() * 2)

    def leaveEvent(self, e):
        self.page.brush_at = None
        self.page.ghost = None
        self.page.overlay.update()
        super().leaveEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self.space = True
            self.viewport().setCursor(Qt.OpenHandCursor)
            return
        if not self.page.key(e):
            k = e.key()
            if k in (Qt.Key_Plus, Qt.Key_Equal):
                self.set_zoom(self.zoom() * 1.4)
            elif k == Qt.Key_Minus:
                self.set_zoom(self.zoom() / 1.4)
            elif k == Qt.Key_0:
                self.page.fit(True)
            else:
                super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self.space = False
            self.viewport().setCursor(self.page.cursor_for_tool())
            return
        super().keyReleaseEvent(e)

    def fly_to(self, scene_pt, zoom, ms=420):
        if self.anim:
            self.anim.stop()
        c0 = self.mapToScene(self.viewport().rect().center())
        z0 = self.zoom()
        z1 = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        self.anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=ms, easingCurve=QEasingCurve.InOutCubic)

        def step(t):
            t = float(t)
            z = z0 * (z1 / z0) ** t
            self.resetTransform()
            self.scale(z, z)
            self.centerOn(QPointF(c0.x() + (scene_pt.x() - c0.x()) * t, c0.y() + (scene_pt.y() - c0.y()) * t))
            self.zoomed.emit(z)
        self.anim.valueChanged.connect(step)
        self.anim.start()

    def drawBackground(self, p, rect):
        bg = T.c('mapbg')
        p.fillRect(rect, bg)
        s = self.zoom()
        if s >= 0.5:
            # faint dots on the chunk grid so empty space still shows scale
            col = QColor(255, 255, 255, 16) if T.NAME == 'dark' else QColor(0, 0, 0, 22)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            step = 32
            r = 1.2 / s
            x0, z0 = int(rect.left()) // step * step, int(rect.top()) // step * step
            for x in range(x0, int(rect.right()) + step, step):
                for z in range(z0, int(rect.bottom()) + step, step):
                    p.drawEllipse(QPointF(x, z), r, r)

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        if hasattr(self.page, 'minimap'):
            self.page.minimap.update()


class HeightBar(QFrame):
    """Floating bar above the map: all heights / look inside / one layer, and the height (Y) they use."""

    def __init__(self, page):
        super().__init__(page.view)
        self.page = page
        self.setObjectName('HeightBar')
        self.setStyleSheet(f'QFrame#HeightBar {{ background: rgba(10,16,24,0.88); border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; }}'
                           f'QToolButton {{ border: none; border-radius: 9px; padding: 5px 10px; background: transparent; color: #e9eff5; font-weight: 600; }}'
                           f'QToolButton:hover {{ background: rgba(255,255,255,0.08); }}'
                           f'QToolButton:checked {{ background: {T.P["accent"]}; color: {T.P["onaccent"]}; }}'
                           f'QToolButton:disabled {{ color: rgba(233,239,245,0.3); }}'
                           f'QToolButton#YButton {{ background: rgba(255,255,255,0.07); color: #ffffff; border: 1px solid rgba(255,255,255,0.14); font-weight: 700; }}'
                           f'QToolButton#YButton:hover {{ border-color: {T.P["accent"]}; }}'
                           f'QToolButton#YButton:disabled {{ color: rgba(233,239,245,0.3); border-color: rgba(255,255,255,0.06); }}'
                           f'QLabel {{ color: rgba(233,239,245,0.55); }}')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 5, 6, 5)
        lay.setSpacing(3)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.mode_btns = {}
        for key, text, tip in VIEW_MODES:
            b = QToolButton()
            b.setText(text)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key: page.set_view(k))
            self.group.addButton(b)
            self.mode_btns[key] = b
            lay.addWidget(b)
        sep = QFrame()
        sep.setFixedSize(1, 20)
        sep.setStyleSheet('background: rgba(255,255,255,0.14);')
        lay.addSpacing(4)
        lay.addWidget(sep)
        lay.addSpacing(4)
        self.down = QToolButton()
        self.down.setText('▼')
        self.down.setToolTip('One layer down (Page Down, or Alt + mouse wheel)')
        self.down.setAutoRepeat(True)
        self.down.clicked.connect(lambda: page.step_layer(-1))
        self.spin = YButton(page)
        self.up = QToolButton()
        self.up.setText('▲')
        self.up.setToolTip('One layer up (Page Up, or Alt + mouse wheel)')
        self.up.setAutoRepeat(True)
        self.up.clicked.connect(lambda: page.step_layer(1))
        self.roof = QToolButton()
        self.roof.setIcon(T.glyph_icon(T.G['pin'], '#e9eff5', 16))
        self.roof.setToolTip('Pick a roof or ceiling: hide everything above it')
        self.roof.clicked.connect(page.start_pick_cut)
        for w in (self.down, self.spin, self.up, self.roof):
            lay.addWidget(w)
        self._quiet = False
        self.sync()

    def sync(self):
        page = self.page
        self.mode_btns[page.view_mode].setChecked(True)
        on = page.view_mode != 'all'
        for w in (self.down, self.spin, self.up):
            w.setEnabled(on)
        self.spin.setText(f'Y {page.view_y}' if page.view_y else 'Y –')
        self.adjustSize()


class YButton(QToolButton):
    """The height on the height bar: scroll over it to change it, click to type one."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setObjectName('YButton')
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(66)
        self.setToolTip('Height to look at  ·  Scroll or click to change')
        self.clicked.connect(self.ask)

    def wheelEvent(self, e):
        n = e.angleDelta().y()
        if n and self.isEnabled():
            self.page.step_layer(1 if n > 0 else -1)

    def ask(self):
        y, ok = QInputDialog.getInt(self, 'Height', 'Look at height Y (1-126):', self.page.view_y or 40, 1, 126)
        if ok:
            self.page.set_view(y=y)


class ToolBox(QFrame):
    """The floating tool bar; widens to show each tool's name and key while the mouse is over it."""

    def __init__(self, page):
        super().__init__(page.view)
        self.page = page
        self.anim = None

    def set_expanded(self, on):
        for b in self.page.tool_btns.values():
            b.setText(b.property('label') if on else b.property('key'))
            b.setMinimumWidth(b.fontMetrics().horizontalAdvance(b.property('label')) + 60 if on else 0)
        self.adjustSize()
        self.raise_()

    def enterEvent(self, e):
        self.set_expanded(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.set_expanded(False)
        super().leaveEvent(e)


class ScaleBar(QWidget):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.resize(180, 30)

    def paintEvent(self, e):
        z = self.view.zoom()
        target = 110 / z
        nice = min((1, 2, 5, 10, 20, 50, 100, 200, 500), key=lambda n: abs(n - target))
        w = nice * z
        if self.width() != int(w + 80):
            self.resize(int(w + 80), 30)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(10, 16, 24, 190))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(0, 0, w + 74, 26), 8, 8)
        p.setPen(QPen(QColor('#ffffff'), 2))
        p.drawLine(QPointF(10, 17), QPointF(10 + w, 17))
        p.drawLine(QPointF(10, 12), QPointF(10, 21))
        p.drawLine(QPointF(10 + w, 12), QPointF(10 + w, 21))
        p.setFont(T.font(8, QFont.Bold))
        p.drawText(QRectF(16 + w, 4, 64, 18), Qt.AlignVCenter | Qt.AlignLeft, f'{nice} block{"s" if nice > 1 else ""}')


class Minimap(QWidget):
    """Overview of the current area with the visible part outlined; click or drag to move there."""
    SIZE = 188

    def __init__(self, page):
        super().__init__(page.view)
        self.page = page
        self.setCursor(Qt.PointingHandCursor)
        self.resize(self.SIZE, self.SIZE)
        self.box = None

    def area(self):
        v = self.page.view_data
        if not v:
            return None
        isl = v.isl
        c = self.page.view.mapToScene(self.page.view.viewport().rect().center())
        z = isl.zone_at(int(c.x()) + isl.x0, int(c.y()) + isl.z0) or isl.zones[0]
        x0, z0, x1, z1 = z.box
        return QRectF(x0 - isl.x0 - 8, z0 - isl.z0 - 8, x1 - x0 + 17, z1 - z0 + 17)

    def geom(self):
        src = self.area()
        if src is None:
            return None, None, 1
        S = self.SIZE - 12
        f = min(S / src.width(), S / src.height())
        w, h = src.width() * f, src.height() * f
        tgt = QRectF((self.SIZE - w) / 2, (self.SIZE - h) / 2, w, h)
        return src, tgt, f

    def paintEvent(self, e):
        v = self.page.view_data
        if not v or not self.page.opts['minimap']:
            return
        src, tgt, f = self.geom()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(QColor(8, 13, 19, 225))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.SIZE - 1, self.SIZE - 1), 12, 12)
        p.drawPixmap(tgt, v.base_pm, src)
        p.setOpacity(0.8)
        p.drawPixmap(tgt, v.objects_pm, src)
        p.setOpacity(1)
        vr = self.page.view.mapToScene(self.page.view.viewport().rect()).boundingRect()
        rr = QRectF(tgt.left() + (vr.left() - src.left()) * f, tgt.top() + (vr.top() - src.top()) * f,
                    vr.width() * f, vr.height() * f).intersected(tgt.adjusted(-2, -2, 2, 2))
        p.setPen(QPen(QColor('#ffffff'), 1.5))
        p.setBrush(QColor(255, 255, 255, 30))
        p.drawRect(rr)

    def go(self, pos):
        src, tgt, f = self.geom()
        if src is None:
            return
        x = src.left() + (pos.x() - tgt.left()) / f
        z = src.top() + (pos.y() - tgt.top()) / f
        self.page.view.centerOn(QPointF(x, z))

    def mousePressEvent(self, e):
        self.go(e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self.go(e.position())


class IconGrid(QListWidget):
    """Icon palette (blocks or objects)."""

    def __init__(self, size=40):
        super().__init__()
        self.setViewMode(QListView.IconMode)
        self.setIconSize(QSize(size, size))
        self.setGridSize(QSize(size + 14, size + 14))
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        self.setMinimumHeight(220)
        self.setStyleSheet(f'QListWidget {{ background: {T.P["tile"]}; border: 1px solid {T.P["line"]}; border-radius: 10px; padding: 4px; }}'
                           f'QListWidget::item {{ border-radius: 8px; }}'
                           f'QListWidget::item:hover {{ background: {T.P["tilehi"]}; }}'
                           f'QListWidget::item:selected {{ background: {T.P["sel"]}; border: 1px solid {T.P["accent"]}; }}')


class PanelStack(QWidget):
    """Tool panels on top of each other, one showing. Unlike QStackedWidget, hidden panels take no room, so the
    card is only as tall and wide as the panel in use."""

    def __init__(self):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)
        self.pages, self.cur = [], None

    def addWidget(self, w):
        self.pages.append(w)
        self.lay.addWidget(w)
        w.setVisible(self.cur is None)
        if self.cur is None:
            self.cur = w

    def setCurrentWidget(self, w):
        if w is self.cur:
            return
        for p in self.pages:
            p.setVisible(p is w)
        self.cur = w
        self.updateGeometry()

    def currentWidget(self):
        return self.cur

    def count(self):
        return len(self.pages)

    def widget(self, i):
        return self.pages[i]


class PaintPicker(QWidget):
    """'Own colour' plus the 18 paint colours as swatches (same look as the Bag page's picker)."""
    changed = Signal(int)
    SIZE, GAP = 18, 4

    def __init__(self):
        super().__init__()
        self.value, self.hover, self.mixed = 0, None, False
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.per_row = 10
        self.setFixedHeight(2 * self.SIZE + self.GAP + 4)
        self.setMinimumWidth(self.per_row * (self.SIZE + self.GAP) + 4)

    def options(self):
        return [0] + list(pi.PAINT_COLORS)

    def rect_of(self, k):
        step = self.SIZE + self.GAP
        return QRectF(2 + (k % self.per_row) * step, 2 + (k // self.per_row) * step, self.SIZE, self.SIZE)

    def at(self, pos):
        for k, v in enumerate(self.options()):
            if self.rect_of(k).adjusted(-2, -2, 2, 2).contains(QPointF(pos)):
                return v
        return None

    def set_value(self, v, mixed=False):
        self.value, self.mixed = v, mixed
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for k, v in enumerate(self.options()):
            r = self.rect_of(k)
            on = v == self.value and not self.mixed
            if v:
                p.setBrush(paint_qcolor(v))
                p.setPen(QPen(T.c('line2'), 1))
                p.drawEllipse(r.adjusted(1, 1, -1, -1))
            else:
                p.setBrush(T.c('tile'))
                p.setPen(QPen(T.c('muted'), 1.2))
                p.drawEllipse(r.adjusted(1, 1, -1, -1))
                p.drawLine(r.topRight() + QPointF(-4, 4), r.bottomLeft() + QPointF(4, -4))
            if on or v == self.hover:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(T.c('selline') if on else T.c('line2'), 2))
                p.drawEllipse(r.adjusted(-1.5, -1.5, 1.5, 1.5))

    def mouseMoveEvent(self, e):
        v = self.at(e.position().toPoint())
        if v != self.hover:
            self.hover = v
            self.update()
            if v is not None:
                QToolTip.showText(e.globalPosition().toPoint(),
                                  'Own colour (no paint)' if not v else pi.PAINT_COLORS[v][0].capitalize(), self)

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        v = self.at(e.position().toPoint())
        if v is not None and e.button() == Qt.LeftButton:
            self.set_value(v)
            self.changed.emit(v)


# ------------------------------------------------------------------------------------------------ the page
class MapPage(Page):
    title, nav, glyph = 'Island Map', 'Island Map', T.G['map']
    subtitle = 'Edit objects, ground, paths, habitats and homes'

    def build(self):
        self.area, self.pending, self.highlight, self.view_data = None, None, None, None
        self.loading = set()
        self.opts = dict(textures=True, contours=False, objects=True, icons=True, arrows=True, homes=True,
                         habitats=True, grid=False, areas=True, minimap=True)
        self.tool = 'select'
        self.selection = []
        self.sel_box = None                 # world rectangle of the last box selection (copies take its blocks too)
        self.view_mode, self.view_y = 'all', None
        self.brush_shapes = {'paint': 'square', 'height': 'square'}
        self.fill_same_height, self.fill_preview = False, None
        self.last_brush = None              # (area, last cell brushed, its height in 3D), for Shift+click lines
        self.clip = None                    # blueprint copied with Ctrl+C
        self.paste_bp, self.paste_rot, self.paste_lift, self.paste_level = None, 0, 0, True
        self.paste_plan, self._paste_img = None, None
        self.home_drag = None
        self.paint_part = 0
        self.sel_habitat = None
        self.hover_habitat = None
        self.hover_obj = None
        self.ghost = None
        self.brush_at = None
        self.brush = 1
        self.height_brush = 1
        self.height_mode, self.flatten_y, self.show_heights = 'raise', 40, True
        self.recipes, self.recipe_sources, self.recipe = {}, set(), None
        self.stamp_rot, self.stamp_ghost, self.pick_cut, self.stamp_liquids = 0, None, False, []
        self.drag = None
        self.place_var, self.place_dir = None, 0
        self.paint_block = 3
        # paint colour of the blocks the paint tool puts (0 = their own colour), and Repaint only: keep the blocks,
        # change their colour
        self.block_color, self.repaint = 0, False
        # 3D: what the paint tool does there ('put' blocks on the face clicked, 'erase' the block clicked, 'paint'
        # the ground like the 2D map), the layer the brush works on, the block under the pointer, the last hit
        self.op3d, self.brush_y, self.hover_cell, self.last_hit, self._p3d = 'put', None, None, None, False
        self.view3d, self.mode3d, self.zone3d = None, False, None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        mapc = QFrame()
        mapc.setObjectName('Card')
        ml = QVBoxLayout(mapc)
        ml.setContentsMargins(1, 1, 1, 1)
        ml.setSpacing(0)
        self.scene = QGraphicsScene()
        self.view = MapView(self)
        self.view.setScene(self.scene)
        self.view.zoomed.connect(self.zoom_changed)
        self.views = QStackedWidget()
        self.views.addWidget(self.view)
        ml.addWidget(self.build_where_bar())
        ml.addWidget(self.views, 1)
        self.scalebar = ScaleBar(self.view)
        self.minimap = Minimap(self)
        # tool bar
        self.toolbox = ToolBox(self)
        self.toolbox.setStyleSheet(f'QFrame#Tools {{ background: rgba(10,16,24,0.88); border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; }}'
                                   f'QToolButton {{ border: none; border-radius: 10px; padding: 6px; background: transparent; color: #e9eff5; text-align: left; font-weight: 600; }}'
                                   f'QToolButton:checked {{ color: {T.P["onaccent"]}; }}'
                                   f'QToolButton:hover {{ background: rgba(255,255,255,0.08); }}'
                                   f'QToolButton:checked {{ background: {T.P["accent"]}; }}')
        self.toolbox.setObjectName('Tools')
        tb = QVBoxLayout(self.toolbox)
        tb.setContentsMargins(6, 6, 6, 6)
        tb.setSpacing(4)
        self.tool_group = QButtonGroup(self)
        self.tool_btns = {}
        for key, name, sc in TOOLS:
            b = QToolButton()
            ic = QIcon()
            ic.addPixmap(tool_icon(key, '#e9eff5'), QIcon.Normal, QIcon.Off)
            ic.addPixmap(tool_icon(key, T.P['onaccent']), QIcon.Normal, QIcon.On)
            b.setIcon(ic)
            b.setIconSize(QSize(22, 22))
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(f'{name}  ({sc})')
            b.setProperty('label', f'  {name}   {sc}')
            b.setProperty('key', sc)
            b.setText(sc)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setSizePolicy(b.sizePolicy().horizontalPolicy(), b.sizePolicy().verticalPolicy())
            b.clicked.connect(lambda _=False, k=key: self.set_tool(k))
            self.tool_group.addButton(b)
            self.tool_btns[key] = b
            tb.addWidget(b)
        self.tool_btns['select'].setChecked(True)
        # zoom buttons
        self.zoombox = QFrame(self.view)
        zb = QVBoxLayout(self.zoombox)
        zb.setContentsMargins(0, 0, 0, 0)
        zb.setSpacing(4)
        for glyph, tip, fn in ((T.G['add'], 'Zoom in (+)', lambda: self.view.set_zoom(self.view.zoom() * 1.5)),
                               (T.G['remove'], 'Zoom out (−)', lambda: self.view.set_zoom(self.view.zoom() / 1.5)),
                               (T.G['fit'], 'Fit the island (0)', lambda: self.fit(True)),
                               (T.G['globe'], 'Show the whole file, with every area', lambda: self.fit(False))):
            b = W.button('', glyph, fn, tip=tip)
            b.setFixedSize(36, 36)
            zb.addWidget(b)
        self.height_bar = HeightBar(self)
        self.view_timer = QTimer(self, singleShot=True, interval=70, timeout=self.apply_view)
        self.fill_timer = QTimer(self, singleShot=True, interval=60, timeout=self.update_fill_preview)
        self.overlay_msg = W.label('', 'h3')
        self.overlay_msg.setParent(self.view)
        self.overlay_msg.setAlignment(Qt.AlignCenter)
        self.overlay_msg.setStyleSheet(f'background: {T.P["card"]}; border: 1px solid {T.P["line2"]}; border-radius: 12px; padding: 14px 22px;')
        self.overlay_msg.hide()
        self.hint = QLabel(self.view)
        self.hint.setStyleSheet('background: rgba(10,16,24,0.86); color: #e9eff5; border-radius: 10px; padding: 6px 12px;')
        self.hint.setAttribute(Qt.WA_TransparentForMouseEvents)
        info = QFrame()
        info.setStyleSheet(f'border-top: 1px solid {T.P["line"]};')
        il = QHBoxLayout(info)
        il.setContentsMargins(14, 7, 14, 7)
        self.i_pos = W.label('Hover the map', 'small')
        self.i_obj = W.label('', 'small')
        self.i_zoom = W.label('', 'small')
        il.addWidget(self.i_pos)
        il.addWidget(self.i_obj, 1)
        il.addWidget(self.i_zoom)
        ml.addWidget(info)
        lay.addWidget(mapc, 1)
        # side panel
        side = QScrollArea()
        side.setWidgetResizable(True)
        side.setFrameShape(QFrame.NoFrame)
        side.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side.setFixedWidth(330)
        inner = QWidget()
        inner.setObjectName('PageInner')
        sl = QVBoxLayout(inner)
        sl.setContentsMargins(0, 0, 8, 0)
        sl.setSpacing(12)
        side.setWidget(inner)
        # tool panel (first: it is what you work with)
        self.tool_card = W.Card('Select', None, T.G['edit'], padding=12)
        self.tool_stack = PanelStack()
        self.tool_card.body.addWidget(self.tool_stack)
        self.build_select_panel()
        self.build_place_panel()
        self.build_block_panel()
        self.build_height_panel()
        self.build_habitat_panel()
        self.build_stamp_panel()
        sl.addWidget(self.tool_card)
        self.build_3d_card()
        sl.addWidget(self.card3d)
        lc = W.Card('Layers', None, T.G['layers'], padding=12)
        self.layer_rows = {}
        for key, text, note in (('textures', 'Block textures', 'When zoomed in'), ('objects', 'Placed objects', ''),
                                ('icons', 'Object icons', 'When zoomed in close'),
                                ('arrows', 'Facing arrows', 'Which way each object faces, up close'),
                                ('habitats', 'Habitats', ''),
                                ('homes', 'Resident homes', ''), ('areas', 'Area names', ''),
                                ('contours', 'Height lines', 'Every 4 blocks'), ('grid', 'Grid', 'Chunks, or blocks up close'),
                                ('minimap', 'Mini map', '')):
            row = W.ToggleRow(text, note)
            row.toggle.set_quiet(self.opts[key])
            row.toggle.toggled.connect(lambda on, k=key: self.set_opt(k, on))
            lc.body.addWidget(row)
            self.layer_rows[key] = row
        sl.addWidget(lc)
        rc = W.Card('Residents here', None, T.G['people'], padding=12)
        self.res_list = QListWidget()
        self.res_list.setIconSize(QSize(28, 28))
        self.res_list.setStyleSheet('QListWidget::item { padding: 4px 6px; border-radius: 8px; }'
                                    f'QListWidget::item:hover {{ background: {T.P["tilehi"]}; }}'
                                    f'QListWidget::item:selected {{ background: {T.P["sel"]}; color: {T.P["text"]}; }}')
        self.res_list.setMinimumHeight(170)
        self.res_list.itemClicked.connect(lambda it: self.fly_home(it.data(Qt.UserRole)))
        rc.body.addWidget(self.res_list)
        sl.addWidget(rc)
        sc = W.Card('This island', None, T.G['info'], padding=12)
        self.stats = W.label('', 'muted', wrap=True)
        sc.body.addWidget(self.stats)
        self.top_box = QGridLayout()
        self.top_box.setHorizontalSpacing(8)
        self.top_box.setVerticalSpacing(4)
        sc.body.addLayout(self.top_box)
        sc.body.addWidget(W.label('LAYOUT', 'caps'))
        sc.body.addLayout(W.hbox(
            W.button('Save layout…', T.G['save'], self.save_layout, small=True,
                     tip='Save the whole island as a file'),
            W.button('Load layout…', T.G['open'], self.load_layout, small=True,
                     tip='Replace this island with a saved layout (undoable)')))
        self.export_btn = W.button('Export PNG…', T.G['export'], self.export, tip='Save the map as a picture')
        sc.body.addWidget(self.export_btn)
        sl.addWidget(sc)
        sl.addStretch(1)
        lay.addWidget(side)
        self.terrain = self.objects_item = self.habitats_item = self.grid_item = self.overlay = None
        self.markers, self.zone_labels = [], []
        self.update_tool_panels()
        self._fit_stack()
        self.update_hint()
        from gui.tour3d import Callout, Tour3D
        self.tour = Tour3D(self)
        self.hint3d = Callout(self, 'Try the 3D view', 'Look around your island and build in 3D',
                              on_click=lambda: self.toggle_3d(True), on_close=self.dismiss_hint3d)

    # ---------- 3D help: the first-time callout and the tour (gui/tour3d.py) ----------
    def maybe_hint3d(self):
        """The first time an island shows on the map: point at the 3D switch."""
        if self.app.settings.get('hint_3d_seen') or self.mode3d or not self.view_data or not self.isVisible():
            return
        self.hint3d.show_at(self.dim_btns['3d'])

    def dismiss_hint3d(self):
        self.hint3d.hide()
        if not self.app.settings.get('hint_3d_seen'):
            self.app.settings['hint_3d_seen'] = True
            self.app.write_settings()

    def open_tour(self):
        """The Tutorial button: into 3D, then the tour from the start."""
        if not self.view_data:
            return self.app.toast('Open an island first.', 'info')
        self.app.settings['tour3d_offered'] = True
        self.app.write_settings()
        if not self.mode3d:
            self.toggle_3d(True)
        if self.mode3d:
            QTimer.singleShot(250, self.tour.start)

    def offer_tour(self):
        if self.mode3d and not self.tour.running():
            self.tour.offer()

    # ---------- 3D view ----------
    def build_3d_card(self):
        c = self.card3d = W.Card('3D view', None, T.G['world'], padding=12)
        c.body.addWidget(W.bullets(['Right + left drag: turn the camera', 'Right-drag: move  ·  Wheel: zoom',
                                    'Double-click: look at a spot', 'W A S D, Q E: fly  ·  Shift: faster',
                                    'Home: whole area']))
        row = QHBoxLayout()
        row.addWidget(W.label('Time of day'))
        self.hour_label = W.label('', 'muted')
        row.addStretch(1)
        row.addWidget(self.hour_label)
        c.body.addLayout(row)
        self.hour_slider = QSlider(Qt.Horizontal)
        self.hour_slider.setRange(6 * 4, 19 * 4)
        self.hour_slider.setValue(int(10.5 * 4))
        self.hour_slider.valueChanged.connect(self.set_hour3d)
        c.body.addWidget(self.hour_slider)
        self.rows3d = {}
        from gui.modelbuild import GameModels
        self.game_models = GameModels(self.app.settings, self)
        self.game_models.changed.connect(self.models_state3d)
        self.game_models.ready.connect(lambda: self.view3d and self.view3d.models_changed())
        for key, text, note in (('models_on', 'Game models', ''),
                                ('shadows', 'Sun shadows', ''), ('animate', 'Moving water', ''),
                                ('turntable', 'Turn slowly', 'For screenshots and showing off')):
            r = W.ToggleRow(text, note)
            r.toggle.set_quiet(key != 'turntable')
            if key == 'models_on':
                r.toggle.setChecked(self.app.settings.get('game_models', True))
            r.toggle.toggled.connect(lambda on, k=key: self.set_opt3d(k, on))
            c.body.addWidget(r)
            self.rows3d[key] = r
            if key == 'models_on':
                self.models_bar = QProgressBar()
                self.models_bar.setTextVisible(False)
                self.models_bar.setRange(0, 1000)
                self.models_bar.hide()
                c.body.addWidget(self.models_bar)
                self.models_btn = W.button('Game files…', T.G['folder'],
                                           lambda: self.game_models.choose(self),
                                           tip='Pick your game files folder and rebuild the models')
                c.body.addWidget(self.models_btn)
        self.models_state3d()
        bl = QHBoxLayout()
        bl.addWidget(W.button('Whole area', T.G['fit'], lambda: self.view3d and self.view3d.fit(),
                              tip='Show the whole area (Home)'))
        bl.addWidget(W.button('Screenshot…', T.G['photo'], self.export, tip='Save the 3D view as a PNG image'))
        c.body.addLayout(bl)
        c.hide()
        self.set_hour3d(self.hour_slider.value())

    def set_hour3d(self, v):
        h = v / 4
        self.hour_label.setText(f'{int(h):02}:{int(round((h % 1) * 60)):02}')
        if self.view3d:
            self.view3d.set_hour(h)

    def models_state3d(self):
        """The Game models row: what the models are doing, in its note."""
        gm, r = self.game_models, self.rows3d.get('models_on')
        if not r:
            return
        if not r.toggle.isChecked():
            note = 'Off: placed objects show as icons and boxes'
        elif gm.state in ('building', 'loading', 'missing', 'error'):
            note = gm.text
        else:
            note = 'Objects as game models; a few may be wrong'
        r.set_note(note)
        self.models_btn.setEnabled(not gm.busy())
        self.show_models_progress()

    def _shine_models(self):
        self._shine = (self._shine + 0.025) % 1.4
        a = T.P['gold']
        c = self._shine - 0.2                  # the bright band's middle, sweeping from left to right
        stops = [(0.0, a), (max(0.0, c - 0.15), a), (min(1.0, max(0.0, c)), '#fff3c4'), (min(1.0, c + 0.15), a),
                 (1.0, a)]
        grad = ', '.join(f'stop:{min(1.0, max(0.0, f)):.3f} {col}' for f, col in sorted(stops))
        css = (f'QProgressBar {{ background: rgba(255,190,60,0.18); border: none; border-radius: 3px; '
               f'max-height: 6px; min-height: 6px; }}'
               f'QProgressBar::chunk {{ border-radius: 3px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, '
               f'{grad}); }}')
        for bar in (self.models_bar, getattr(self, 'models_pill_bar', None)):
            if bar is not None and bar.isVisible():
                bar.setStyleSheet(css)

    def show_models_progress(self):
        """While the models build or load: a bar under Game models, and a pill with a bar on the 3D view."""
        gm = self.game_models
        on = gm.busy() and self.rows3d['models_on'].toggle.isChecked()
        for bar in (self.models_bar, getattr(self, 'models_pill_bar', None)):
            if bar is None:
                continue
            if gm.state == 'loading':
                bar.setRange(0, 0)                 # no count while loading: a moving bar
            else:
                bar.setRange(0, 1000)
                bar.setValue(int(gm.fraction * 1000))
        self.models_bar.setVisible(on)
        # amber with a light sweeping across it while the models build, so it is plain that work goes on
        if not hasattr(self, 'models_shine'):
            self.models_shine = QTimer(self, interval=50, timeout=self._shine_models)
            self._shine = 0.0
        if on and not self.models_shine.isActive():
            self.models_shine.start()
        elif not on:
            self.models_shine.stop()
        self._shine_models()
        pill = getattr(self, 'models_pill', None)
        if pill is not None:
            self.models_pill_text.setText(f'Building game models  ·  {int(gm.fraction * 100)}%'
                                          if gm.state == 'building' else 'Loading game models…')
            pill.setVisible(on and self.mode3d)
            if on:
                pill.adjustSize()
                pill.move((self.view3d.width() - pill.width()) // 2, self.view3d.height() - pill.height() - 64)
                pill.raise_()

    def set_opt3d(self, key, on):
        if key == 'models_on':
            self.app.settings['game_models'] = on
            if self.view3d:
                self.view3d.set_models(on)
            if on and self.mode3d:
                self.game_models.start(self, ask=True)
            self.models_state3d()
        elif self.view3d:
            setattr(self.view3d, key, on)
            if key == 'shadows':
                self.view3d._shadow_dirty = True
            self.view3d.update()

    def toggle_3d(self, on=None):
        """Switch between the 2D map and the 3D view."""
        on = (not self.mode3d) if on is None else on
        v = self.view_data
        if on and not v:
            return self.app.toast('Open an island first.', 'info')
        if on:
            if self.view3d is None:
                try:
                    from gui.view3d import View3D
                    self.view3d = View3D()
                except Exception as ex:      # no 3D graphics on this computer: the 2D map still works
                    self.view3d = None
                    return self.app.toast(f'The 3D view could not start: {ex}', 'err')
                self.view3d.on_key = self.key3d
                self.view3d.editor = self
                self.view3d.set_hour(self.hour_slider.value() / 4)
                for key, r in self.rows3d.items():
                    setattr(self.view3d, key, r.toggle.isChecked())
                self.views.addWidget(self.view3d)
                # back to the map and the whole area, at the top right like the map's zoom buttons
                self.zoombox3d = QFrame(self.view3d)
                zb = QVBoxLayout(self.zoombox3d)
                zb.setContentsMargins(0, 0, 0, 0)
                zb.setSpacing(4)
                b = W.button('', T.G['fit'], lambda: self.view3d.fit(), tip='Show the whole area (Home)')
                b.setFixedSize(36, 36)
                zb.addWidget(b)
                # models building: a pill with a bar near the bottom of the view
                self.models_pill = QFrame(self.view3d)
                self.models_pill.setObjectName('ModelsPill')
                self.models_pill.setStyleSheet('QFrame#ModelsPill { background: rgba(10,16,24,0.88); '
                                               'border: 1px solid rgba(255,255,255,0.10); border-radius: 12px; }'
                                               'QLabel { color: #e9eff5; font-weight: 600; }')
                pl = QVBoxLayout(self.models_pill)
                pl.setContentsMargins(14, 8, 14, 10)
                pl.setSpacing(6)
                self.models_pill_text = QLabel()
                pl.addWidget(self.models_pill_text)
                self.models_pill_bar = QProgressBar()
                self.models_pill_bar.setTextVisible(False)
                self.models_pill_bar.setFixedWidth(260)
                pl.addWidget(self.models_pill_bar)
                self.models_pill.hide()
            isl = v.isl
            zone = self.zone3d if self.zone3d in isl.zones else isl.zones[0]
            self.view3d.show_objects = self.opts['objects']
            self.view3d.set_island(isl, zone)
            if self.view3d.models_on:
                # build or load the game models in the background; ask for the game files once, the first time
                first = not self.app.settings.get('game_models_asked')
                self.app.settings['game_models_asked'] = True
                QTimer.singleShot(200, lambda: self.game_models.start(self, ask=first))
            self.view3d.set_cut(isl.cut)
            self.labels3d()
            self.views.setCurrentWidget(self.view3d)
            self.view3d.setFocus()
        else:
            # the 2D map looks where the 3D camera looked (showing the 3D view can reset the map's scrolling)
            t = self.view3d.cam.goal_values()[0] if self.view3d and v and self.view3d.isl is v.isl else None
            self.views.setCurrentWidget(self.view)
            if t:
                ox, oz = self.view3d.origin
                self.view.centerOn(QPointF(t[0] + ox - v.isl.x0, t[2] + oz - v.isl.z0))
            self.view.setFocus()
            if self.view3d:
                self.view3d.set_previews([])
        self.mode3d = on
        self.dim_btns['3d' if on else '2d'].setChecked(True)
        # what the pointer was over belongs to the other view
        self.drag, self.brush_at, self.brush_y, self.ghost, self.last_hit = None, None, None, None, None
        self.hover_obj = self.hover_cell = None
        self.fill_preview = None
        # the tool bar, the height bar (look inside, one layer) and the hint float over whichever view is showing
        host = self.view3d if on else self.view
        for w in (self.toolbox, self.height_bar, self.hint):
            if w.parent() is not host:
                w.setParent(host)
                w.show()
        self.card3d.setVisible(on)
        self.show_2d_only(not on)
        if on:
            self.dismiss_hint3d()
            if not self.app.settings.get('tour3d_offered'):
                self.app.settings['tour3d_offered'] = True
                self.app.write_settings()
                QTimer.singleShot(700, self.offer_tour)
        else:
            self.tour.stop()
        self.update_tool_panels()
        self.set_cursor()
        self.place_floating()
        self.update_hint()
        self.show_models_progress()
        if on:
            self.update3d()

    TWO_D_LAYERS = ('textures', 'icons', 'arrows', 'areas', 'contours', 'grid', 'minimap')

    def show_2d_only(self, on):
        """Controls that only do something on the 2D map: hidden while the 3D view shows."""
        for k in self.TWO_D_LAYERS:
            self.layer_rows[k].setVisible(on)
        for w in (self.export_btn, self.heights_check, self.height_legend, self.i_zoom):
            w.setVisible(on)

    def labels3d(self):
        """Resident homes and habitat names for the 3D view."""
        v, c = self.view_data, self.c
        if not self.view3d or not v:
            return
        items = []
        if c and self.opts['homes']:
            for i, name, x, y, z in px.homes_on(c, self.area):
                items.append(('home', name, (x, y + 1.2, z), self.app.assets.villager(i, 64, circle=True)))
        if self.opts['habitats']:
            for h in v.isl.habitats:
                (x0, y0, z0), (x1, y1, z1) = h.min, h.max
                items.append(('habitat', h.name, ((x0 + x1) / 2, y1 + 1.5, (z0 + z1) / 2), None))
        self.view3d.set_labels(items)

    def keyPressEvent(self, e):
        """Keys the focused control left unused (the brush slider, a shape button, a chip, the tool panel) still
        reach the map: tool letters, Esc, [ ] and the rest work after clicking a tool option. Text fields and
        lists use their own keys first. Focus then goes back to the map, so the next keys (W A S D in 3D, arrows)
        work there too."""
        if self.view_data:
            target = self.view3d if self.mode3d and self.view3d else self.view
            if self.mode3d and target and e.key() in (Qt.Key_W, Qt.Key_A, Qt.Key_S, Qt.Key_D, Qt.Key_Q, Qt.Key_E) \
                    and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
                target.setFocus()                    # the key's release goes there too: the camera stops
                QApplication.sendEvent(target, e)
                return
            if (self.key3d if self.mode3d and self.view3d else self.key)(e):
                if target and target.isVisible():
                    target.setFocus()
                return
        super().keyPressEvent(e)

    def key3d(self, e):
        """Keys pressed in the 3D view that it does not use itself (W A S D Q E move the camera there)."""
        k = e.key()
        if k == Qt.Key_3 and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            self.toggle_3d(False)
            return True
        if self.key(e):
            return True
        if k in (Qt.Key_PageUp, Qt.Key_PageDown):
            self.step_layer(1 if k == Qt.Key_PageUp else -1)
            return True
        return False

    # ---------- the 3D view's editing hooks (gui/view3d.py calls these) ----------
    def press3d(self, hit, e):
        return self.press(hit, e)

    def move3d(self, hit, e):
        self.move(hit, e)

    def release3d(self, hit, e):
        self.release(hit, e)

    def plane3d(self):
        """Height of the flat plane the current drag keeps to in 3D (None: whatever the pointer is on)."""
        return self.drag.get('plane') if self.drag else None

    def pick_mode(self):
        """(objects, liquids): what the pointer stops at in 3D. The building tools look through objects and water
        to the blocks behind (the seabed can be built on); Select and Pick stop at both."""
        if self.tool in ('select', 'pick') or self.pick_cut:
            return self.opts['objects'], True
        return False, False

    def focus_on_double(self):
        """A double-click in 3D looks at the spot with Select and Pick; with the other tools it is two clicks."""
        return self.tool in ('select', 'pick')

    def overlay_changed(self):
        """The previews changed (the 2D overlay was told to redraw): show them in 3D too, once per event loop turn."""
        if self.mode3d and self.view3d and not self._p3d:
            self._p3d = True
            QTimer.singleShot(0, self.update3d)

    def update3d(self):
        self._p3d = False
        if self.mode3d and self.view3d and self.view_data:
            self.view3d.set_previews(*self.previews3d())

    def previews3d(self):
        """What the 2D overlay shows, as boxes for the 3D view: ([(x, y, z, w, h, d, fill, edge)], tag or None).
        Selected objects, the one under the pointer, the box selection, what a click would place, build, remove,
        paint, raise, fill or paste, each where it would go."""
        v = self.view_data
        if not v:
            return [], None
        isl = v.isl
        out, tag = [], None
        acc, bad, gold, sky = _rgb(T.P['accent']), _rgb(T.P['danger']), _rgb(T.P['gold']), _rgb(T.P['sky'])
        white = (255, 255, 255)

        def add(x0, y0, z0, x1, y1, z1, c, fill, edge, grow=0.0):
            e = tuple(min(255, int(a + (255 - a) * 0.55)) for a in c)      # edges lighter than the fill
            out.append((x0 - grow, y0 - grow, z0 - grow, x1 - x0 + 2 * grow, y1 - y0 + 2 * grow, z1 - z0 + 2 * grow,
                        c + (fill,), e + (edge,)))

        def front(x0, z0, x1, z1, y, d, c):
            """A small plate on the ground on the side an object faces."""
            fx, fz = pi.FRONT[d & 3]
            if fx:
                xa, m = (x1 + 1.08 if fx > 0 else x0 - 0.43), (z1 - z0 + 1) * 0.3
                add(xa, y, z0 + m, xa + 0.35, y + 0.1, z1 + 1 - m, c, 220, 255)
            else:
                za, m = (z1 + 1.08 if fz > 0 else z0 - 0.43), (x1 - x0 + 1) * 0.3
                add(x0 + m, y, za, x1 + 1 - m, y + 0.1, za + 0.35, c, 220, 255)

        d, tool, b = self.drag, self.tool, self.brush_at
        kind = d.get('kind') if d else None
        # the selection, where a move would take it
        moves = {}
        if kind == 'move' and d.get('moved'):
            moves = {h: (x, y, z, r) for h, x, y, z, r in self.moves_for(d['dx'], d['dz'], follow=True)}
        sc = bad if kind == 'move' and d.get('bad') else acc
        for h in self.selection[:3000]:
            o = isl.by_handle.get(h)
            if o is None:
                continue
            if h in moves:
                x, y, z, r = moves[h]
                x0, z0, x1, z1 = pi.box_of(x, z, r, o.w, o.dp)
            else:
                (x0, z0, x1, z1), y, r = o.box, o.y, o.dir
            add(x0, y, z0, x1 + 1, y + o.h, z1 + 1, sc, 75, 250, 0.04)
            if len(self.selection) <= 60 and ObjectsItem.faces(o):
                front(x0, z0, x1, z1, y, r, sc)
        if kind == 'move' and d.get('bad'):
            tag = (f'Not here: {d["bad"]}', T.P['danger'])
        # under the pointer (Select, Pick)
        if tool in ('select', 'pick') and not d:
            o = isl.by_handle.get(self.hover_obj) if self.hover_obj is not None else None
            if o is not None and o.handle not in self.selection:
                x0, z0, x1, z1 = o.box
                add(x0, o.y, z0, x1 + 1, o.y + o.h, z1 + 1, white, 40, 235, 0.04)
                tag = (o.name, '#ffffff')
            elif self.hover_cell is not None:
                x, y, z = self.hover_cell
                add(x, y, z, x + 1, y + 1, z + 1, white, 0, 190, 0.02)
        if self.pick_cut and self.last_hit is not None and self.last_hit.y is not None:
            hh = self.last_hit
            top = hh.obj.y if hh.obj else hh.y
            tag = (f'Hide everything from Y {top} up', '#ffffff')
        # the box selection and its area
        if self.sel_box and tool == 'select' and kind != 'box':
            x0, z0, x1, z1 = self.sel_box
            lo, hi = self.area_heights(x0, z0, x1, z1)
            add(x0, lo, z0, x1 + 1, hi, z1 + 1, acc, 24, 220, 0.02)
        if kind == 'box':
            (ax, az), (bx, bz) = d['a'], d['b']
            y = d.get('plane')
            y = 40 if y is None else y
            x0, x1 = math.floor(min(ax, bx)), math.floor(max(ax, bx)) + 1
            z0, z1 = math.floor(min(az, bz)), math.floor(max(az, bz)) + 1
            add(x0, y - 0.5, z0, x1, y + 2.5, z1, acc, 45, 240)
            tag = (f'{x1 - x0} × {z1 - z0}', '#ffffff')
        # an object to place
        if tool == 'place' and self.ghost:
            var, x, y, z, r, ok = self.ghost
            item, w, h, dp = pi.part_size(var)
            x0, z0, x1, z1 = pi.box_of(x, z, r, w, dp)
            c = acc if ok else bad
            add(x0, y, z0, x1 + 1, y + h, z1 + 1, c, 95, 250)
            front(x0, z0, x1, z1, y, r, c)
            if ok:
                tag = (f'{ps.item_name(item) if item else "Object"}  ·  Y {y}', '#ffffff')
            else:
                tag = (isl.blocked(var, x, y, z, r) or 'Cannot place here', T.P['danger'])
        # brushes: blocks to put or remove, ground to paint or raise
        if tool in ('paint', 'height') and b:
            tag = self._brush_previews(isl, add, b, d, kind, acc, bad, gold, sky)
        # a habitat
        if tool == 'habitat' and self.stamp_ghost:
            ok, parts = self.stamp_ghost
            c = acc if ok else bad
            for x, z, bid in self.stamp_liquids:
                col = isl.column(x, z)
                if col:
                    add(x, col[2], z, x + 1, col[2] + 1, z + 1, (60, 150, 230) if bid != 386 else (255, 120, 30),
                        140, 220, 0.02)
            for var, x, y, z, r in parts:
                item, w, h, dp = pi.part_size(var)
                x0, z0, x1, z1 = pi.box_of(x, z, r, w, dp)
                add(x0, y, z0, x1 + 1, y + h, z1 + 1, c, 85, 245)
            if self.recipe:
                tag = (self.recipe['name'], '#ffffff') if ok else \
                    ('Not enough free, dry ground here', T.P['danger'])
        # a blueprint or a copy to paste
        pl = self.paste_plan
        if tool == 'stamp' and pl is not None and b:
            tag = self._paste_previews(isl, pl, add, acc, bad)
        return out, tag

    def _brush_previews(self, isl, add, b, d, kind, acc, bad, gold, sky):
        """Brush, box or bucket fill of the paint and height tools in 3D. Returns the tag."""
        tag = None
        tool = self.tool
        repaint = self.repainting()
        layer = tool == 'paint' and (self.op3d != 'paint' or repaint)
        erase = self.erasing()
        y = d['y'] if d and d.get('y') is not None else self.brush_y
        c = (bad if erase else acc) if tool == 'paint' else gold if self.height_mode == 'flatten' else sky
        if repaint:
            from gui.maprender import paint_rgb
            col = d.get('color') if d else self.block_color
            c = paint_rgb(col) or acc
        sh = self.shape()
        cells = None
        if kind == 'rect':
            (ax, az), (cx, cz) = d['a'], d['b']
            rx0, rx1 = sorted((ax, cx))
            rz0, rz1 = sorted((az, cz))
            n = (rx1 - rx0 + 1) * (rz1 - rz0 + 1)
            tag = (f'{rx1 - rx0 + 1} × {rz1 - rz0 + 1}', '#ffffff' if n <= pi.FILL_LIMIT else T.P['danger'])
            if layer and y is not None:
                add(rx0, y, rz0, rx1 + 1, y + 1, rz1 + 1, c, 85, 245, 0.03 if erase else 0.0)
            elif n <= 4000:
                cells = [(x, z) for z in range(rz0, rz1 + 1) for x in range(rx0, rx1 + 1)]
            else:
                col = isl.column(ax, az)
                gy = col[2] + 1 if col else 40
                add(rx0, gy - 0.04, rz0, rx1 + 1, gy + 0.08, rz1 + 1, c, 120, 245)
        elif sh == 'fill' and tool == 'paint':
            fp = self.fill_preview
            if fp and fp.get('key') == self.fill_key() and b in fp['set']:
                # the fill's boxes are made once per preview, not on every move of the mouse
                if fp.get('boxes3d') is None:
                    keep = []
                    big = not fp['complete']
                    self._cell_boxes(isl, fp['cells'][:4000 if big else 30000], layer, y, erase, bad if big else c,
                                     lambda *a: keep.append(a), many=len(fp['cells']) > 400, only=repaint)
                    fp['boxes3d'] = keep
                for a in fp['boxes3d']:
                    add(*a)
                n = len(fp['cells'])
                tag = (f'Too big: over {n - 1:,} blocks', T.P['danger']) if not fp['complete'] else \
                    (f'{"Remove" if erase else "Fill"} {n:,} block{"s" if n != 1 else ""}', '#ffffff')
            else:
                cells = [b]
        else:
            cells = self.brush_cells(*b)
        if cells:
            self._cell_boxes(isl, cells, layer, y, erase, c, add, only=repaint)
        if kind is None and tag is None:
            if repaint and layer and y is not None:
                st = isl.layer_state(b[0], y, b[1])
                n = self.block_color
                tag = (f'Repaint {pi.block_name(st[1])}: {pi.PAINT_COLORS[n][0] if n in pi.PAINT_COLORS else "own colour"}'
                       if st and st[0] == 'block' and pi.takes_paint(st[1]) else 'Nothing to repaint here', '#ffffff')
            elif tool == 'height':
                col = isl.column(*b)
                if col:
                    tag = (_height_label_text(self, col), T.P['gold'] if self.height_mode == 'flatten' else '#ffffff')
            elif layer and y is not None:
                st = isl.layer_state(b[0], y, b[1])
                if erase:
                    tag = (f'Remove: {pi.block_name(st[1])} at Y {y}' if st and st[0] in ('block', 'liquid')
                           else f'Y {y}: nothing to remove', '#ffffff')
                elif y > isl.cut or not 1 <= y <= 127:
                    tag = ('Too high', T.P['danger'])
                else:
                    tag = (f'{self.block_label()} at Y {y}', '#ffffff')
        return tag

    @staticmethod
    def _cell_boxes(isl, cells, layer, y, erase, c, add, many=False, only=False):
        """Boxes for brush cells: cubes at the layer (put, remove: only where something is; only: only where a block
        is), else a plate on the ground of each column. With many, faint edges (a big fill would be a grid of
        lines)."""
        edge = 70 if many else 245
        if layer and y is not None:
            get, cls = isl.get_cell, isl.cls_table
            for x, z in cells:
                if only:
                    cell = get(x, y, z)
                    if cell is None or cls[cell & pi.ID_MASK] != pi.C_SOLID:
                        continue
                elif erase:
                    cell = get(x, y, z)
                    if cell is None or cls[cell & pi.ID_MASK] not in (pi.C_SOLID, pi.C_LIQUID):
                        continue
                add(x, y, z, x + 1, y + 1, z + 1, c, 90 if erase else 100, edge, 0.03 if erase else 0.0)
        else:
            for x, z in cells:
                col = isl.column(x, z)
                if col:
                    gy = col[2] + 1
                    add(x, gy - 0.04, z, x + 1, gy + 0.08, z + 1, c, 150, edge)

    def _paste_previews(self, isl, pl, add, acc, bad):
        """A blueprint or copy where it would land: its blocks in their colours, its objects, what it clears."""
        from gui.maprender import look
        L = look()
        ok = pl.problem is None
        c = acc if ok else bad
        top = pl.y0 + 1
        for wx, y, wz, cell in pl.blocks[:40000]:
            add(wx, y, wz, wx + 1, y + 1, wz + 1, tuple(L.color(cell & pi.ID_MASK)) if ok else bad,
                170 if ok else 90, 70)
            top = max(top, y + 1)
        for var, x, y, z, r, _, _ in pl.objects:
            item, w, h, dp = pi.part_size(var)
            x0, z0, x1, z1 = pi.box_of(x, z, r, w, dp)
            add(x0, y, z0, x1 + 1, y + h, z1 + 1, c, 80, 235)
            top = max(top, y + h)
        if ok and pl.clear:
            for h in pl.clear:
                o = isl.by_handle.get(h)
                if o:
                    x0, z0, x1, z1 = o.box
                    add(x0, o.y, z0, x1 + 1, o.y + o.h, z1 + 1, bad, 70, 240, 0.05)
        add(pl.x0, pl.y0, pl.z0, pl.x0 + pl.w, top, pl.z0 + pl.d, c, 0, 170, 0.03)
        lift = f' (+{self.paste_lift})' if self.paste_lift > 0 else f' ({self.paste_lift})' if self.paste_lift else ''
        n = len(pl.clear)
        text = f'Y {pl.y0}{lift}' + (f'  ·  {pl.problem}' if pl.problem else
                                     f'  ·  clears {n} plant{"s" if n != 1 else ""} or stone{"s" if n != 1 else ""}'
                                     if pl.clear else '')
        return text, '#ffffff' if ok else T.P['danger']

    def area_heights(self, x0, z0, x1, z1):
        """(top of the lowest ground, top of the highest block or object) over a world rectangle, from the surface
        map (every few columns when it is big)."""
        isl = self.isl()
        step = max(1, int(math.sqrt((x1 - x0 + 1) * (z1 - z0 + 1) / 4000)))
        lo, hi = 999, -1
        for z in range(z0, z1 + 1, step):
            for x in range(x0, x1 + 1, step):
                c = isl.column(x, z)
                if c:
                    lo, hi = min(lo, c[2] + 1), max(hi, c[0] + 1)
        for n, o in enumerate(isl.objects_in(x0, z0, x1, z1)):
            if n > 3000:
                break
            if o.y <= isl.cut:
                hi = max(hi, o.y + o.h)
        if hi < 0:
            return 40, 41
        return lo, max(hi, lo + 1)

    # ---------- side panels ----------
    def _fit_stack(self, _=None):
        """The tool panel takes the size of the panel showing (the stack lays out only that one)."""
        self.tool_stack.updateGeometry()

    def build_select_panel(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        head = QHBoxLayout()
        self.sel_icon = QLabel()
        self.sel_icon.setFixedSize(52, 52)
        self.sel_icon.setAlignment(Qt.AlignCenter)
        self.sel_icon.setStyleSheet(f'background: {T.P["tile"]}; border-radius: 12px;')
        head.addWidget(self.sel_icon, 0, Qt.AlignTop)
        hv = QVBoxLayout()
        hv.setSpacing(1)
        self.sel_name = W.label('Nothing selected', 'h3')
        self.sel_sub = W.label('Click an object  ·  Shift-drag a box', 'muted', wrap=True)
        hv.addWidget(self.sel_name)
        hv.addWidget(self.sel_sub)
        hv.addStretch(1)
        head.addLayout(hv, 1)
        v.addLayout(head)
        self.sel_info = W.label('', 'small', wrap=True)
        v.addWidget(self.sel_info)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.sel_btns = {}
        for n, (key, text, glyph, tip) in enumerate((
                ('rotate', 'Rotate', T.G['refresh'], 'Turn 90° (R)'),
                ('dup', 'Duplicate', T.G['copy'], 'Copy next to it (Ctrl+D)'),
                ('up', 'Up', T.G['chevron'], 'One block higher (Page Up)'),
                ('down', 'Down', T.G['down'], 'One block lower (Page Down)'),
                ('ground', 'To ground', T.G['pin'], 'Set down on the ground (G)'),
                ('delete', 'Delete', T.G['delete'], 'Remove from the island (Delete)'),
                ('copy', 'Copy', T.G['copy'], 'Copy; paste on any island (Ctrl+C, Ctrl+V)'),
                ('blueprint', 'Save blueprint', T.G['save'],
                 'Save to build again later, in any save'))):
            b = W.button(text, glyph, lambda k=key: self.sel_action(k), danger=key == 'delete', small=True, tip=tip)
            grid.addWidget(b, n // 2, n % 2)
            self.sel_btns[key] = b
        v.addLayout(grid)
        self.sel_blocks = QCheckBox('Also copy walls, floors and paths')
        self.sel_blocks.setChecked(True)
        self.sel_blocks.setToolTip('Also copy walls, floors and paths you built in the box')
        v.addWidget(self.sel_blocks)
        # paint
        self.paint_box = QWidget()
        pv = QVBoxLayout(self.paint_box)
        pv.setContentsMargins(0, 6, 0, 0)
        pv.setSpacing(6)
        prow = QHBoxLayout()
        prow.addWidget(W.label('COLOUR', 'caps'))
        prow.addStretch(1)
        self.paint_parts = QButtonGroup(self)
        self.paint_parts.setExclusive(True)
        for k, text, tip in ((0, 'Part 1', 'First paint part (the only one on one-colour items)'),
                             (1, 'Part 2', 'Second paint part'),
                             (2, 'Part 3', 'Third paint part')):
            b = W.chip(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=k: self.set_paint_part(k))
            self.paint_parts.addButton(b, k)
            prow.addWidget(b)
        self.paint_parts.button(0).setChecked(True)
        pv.addLayout(prow)
        self.paint_picker = PaintPicker()
        self.paint_picker.changed.connect(self.paint_selection)
        pv.addWidget(self.paint_picker)
        self.paint_note = W.label('', 'small', wrap=True)
        pv.addWidget(self.paint_note)
        v.addWidget(self.paint_box)
        # habitat: who lives here
        self.hab_box = QWidget()
        hv2 = QVBoxLayout(self.hab_box)
        hv2.setContentsMargins(0, 4, 0, 0)
        hv2.setSpacing(6)
        self.hab_move = W.button('Move a resident in…', T.G['people'], self.habitat_menu, small=True,
                                 tip='Pick a resident to live here (not tested in game)')
        hv2.addWidget(self.hab_move)
        v.addWidget(self.hab_box)
        self.sel_hint = W.bullets(['Drag: move  ·  Right-click: grab or copy', 'Arrow keys: nudge  ·  Esc: clear',
                                   'Ctrl+C / Ctrl+V: copy and paste'])
        v.addWidget(self.sel_hint)
        v.addStretch(1)
        self.tool_stack.addWidget(w)
        self.select_panel = w

    def build_place_panel(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.place_search = W.SearchField('Search objects')
        self.place_search.textChanged.connect(self.fill_place_grid)
        v.addWidget(self.place_search)
        self.place_grid = IconGrid(40)
        self.place_grid.setMinimumHeight(300)
        self.place_grid.currentItemChanged.connect(self.place_chosen)
        v.addWidget(self.place_grid)
        self.place_info = W.label('', 'small', wrap=True)
        v.addWidget(self.place_info)
        v.addWidget(W.bullets(['Click: place  ·  Drag: a row', 'R: turn  ·  Right-click or Esc: stop']))
        self.tool_stack.addWidget(w)
        self.place_panel = w
        self._place_filled = False

    def build_block_panel(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.block_search = W.SearchField('Search blocks')
        self.block_search.textChanged.connect(self.fill_block_grid)
        v.addWidget(self.block_search)
        self.block_grid = IconGrid(36)
        self.block_grid.currentItemChanged.connect(self.block_chosen)
        v.addWidget(self.block_grid)
        # paint colour for the blocks put, and Repaint only
        v.addWidget(W.label('Colour', 'small'))
        self.block_paint_picker = PaintPicker()
        self.block_paint_picker.setToolTip('Paint colour of the blocks you put (walls, floors, pillars)')
        self.block_paint_picker.changed.connect(self.set_block_color)
        v.addWidget(self.block_paint_picker)
        self.repaint_check = QCheckBox('Repaint only')
        self.repaint_check.setToolTip('Keep the blocks, change their colour to the one above · '
                                      'right-click: back to their own colour')
        self.repaint_check.toggled.connect(self.set_repaint)
        v.addWidget(self.repaint_check)
        # 3D only: build on faces, dig, or paint the ground
        self.op3d_seg = QWidget()
        og = QHBoxLayout(self.op3d_seg)
        og.setContentsMargins(0, 0, 0, 0)
        og.setSpacing(4)
        self.op3d_btns = {}
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        for k, text, tip in (('put', 'Put blocks', 'Put a block on the face you click (right-click removes)'),
                             ('erase', 'Remove blocks', 'Remove the block you click (right-click puts one)'),
                             ('paint', 'Paint ground', 'Repaint the top of the ground')):
            b = W.chip(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=k: self.set_op3d(k))
            grp.addButton(b)
            og.addWidget(b)
            self.op3d_btns[k] = b
        self.op3d_btns[self.op3d].setChecked(True)
        og.addStretch(1)
        v.addWidget(self.op3d_seg)
        v.addLayout(self.shape_row('paint'))
        self.brush_row = QWidget()
        row = QHBoxLayout(self.brush_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(W.label('Brush', 'small'))
        self.brush_slider = QSlider(Qt.Horizontal)
        self.brush_slider.setRange(1, 15)
        self.brush_slider.setValue(self.brush)
        self.brush_slider.valueChanged.connect(self.set_brush)
        row.addWidget(self.brush_slider, 1)
        self.brush_lbl = W.label(f'{self.brush}', 'small')
        self.brush_lbl.setFixedWidth(28)
        row.addWidget(self.brush_lbl)
        v.addWidget(self.brush_row)
        self.fill_check = QCheckBox('Stop where the ground changes height')
        self.fill_check.setToolTip('Fill only the flat patch, not slopes joined to it')
        self.fill_check.toggled.connect(self.set_fill_same_height)
        v.addWidget(self.fill_check)
        self.layer_seg = QWidget()
        sg = QHBoxLayout(self.layer_seg)
        sg.setContentsMargins(0, 0, 0, 0)
        sg.setSpacing(4)
        self.layer_op = QButtonGroup(self)
        self.layer_op.setExclusive(True)
        for k, text, tip in (('put', 'Put blocks', 'Left click puts the block at the layer height'),
                             ('erase', 'Remove blocks', 'Left click empties the layer (right click always does)')):
            b = W.chip(text)
            b.setToolTip(tip)
            b.setProperty('op', k)
            self.layer_op.addButton(b)
            sg.addWidget(b)
            if k == 'put':
                b.setChecked(True)
        self.layer_op.buttonClicked.connect(lambda *_: (self.update_hint(), self.overlay and self.overlay.update()))
        sg.addStretch(1)
        v.addWidget(self.layer_seg)
        self.block_info = W.label('', 'small', wrap=True)
        v.addWidget(self.block_info)
        self.block_hint = W.label('', 'muted', wrap=True)
        v.addWidget(self.block_hint)
        self.tool_stack.addWidget(w)
        self.block_panel = w
        self._blocks_filled = False

    def build_height_panel(self):
        from PySide6.QtWidgets import QCheckBox, QSpinBox
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        seg = QHBoxLayout()
        seg.setSpacing(4)
        self.height_btns = {}
        grp = QButtonGroup(self)
        for key, text, tip in HEIGHT_MODES:
            b = W.chip(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key: self.set_height_mode(k))
            grp.addButton(b)
            seg.addWidget(b)
            self.height_btns[key] = b
        grp.setExclusive(True)
        self.height_btns['raise'].setChecked(True)
        v.addLayout(seg)
        frow = QHBoxLayout()
        frow.addWidget(W.label('Flatten to height', 'small'))
        self.flat_spin = QSpinBox()
        self.flat_spin.setRange(1, 126)
        self.flat_spin.setValue(self.flatten_y)
        self.flat_spin.setPrefix('Y ')
        self.flat_spin.valueChanged.connect(self.set_flatten_y)
        frow.addWidget(self.flat_spin)
        frow.addStretch(1)
        self.flat_row = QWidget()
        self.flat_row.setLayout(frow)
        v.addWidget(self.flat_row)
        v.addLayout(self.shape_row('height'))
        self.hbrush_row = QWidget()
        row = QHBoxLayout(self.hbrush_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(W.label('Brush', 'small'))
        self.hbrush_slider = QSlider(Qt.Horizontal)
        self.hbrush_slider.setRange(1, 15)
        self.hbrush_slider.setValue(self.height_brush)
        self.hbrush_lbl = W.label(str(self.height_brush), 'small')
        self.hbrush_lbl.setFixedWidth(28)
        self.hbrush_slider.valueChanged.connect(self.set_height_brush)
        row.addWidget(self.hbrush_slider, 1)
        row.addWidget(self.hbrush_lbl)
        v.addWidget(self.hbrush_row)
        self.heights_check = QCheckBox('Colour the map by height')
        self.heights_check.setChecked(True)
        self.heights_check.toggled.connect(self.set_show_heights)
        v.addWidget(self.heights_check)
        self.height_legend = QLabel()
        self.height_legend.setFixedHeight(26)
        v.addWidget(self.height_legend)
        self.height_hint = W.label('', 'muted', wrap=True)
        v.addWidget(self.height_hint)
        self.tool_stack.addWidget(w)
        self.height_panel = w
        self.set_height_mode('raise')

    def height_legend_pixmap(self):
        from gui.maprender import HEIGHT_RAMP
        W_, H_ = 280, 26
        pm = QPixmap(W_, H_)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        lo, hi = 24, 72
        for x in range(W_):
            yv = lo + (hi - lo) * x / (W_ - 1)
            r, g, b = HEIGHT_RAMP[int(yv)]
            p.fillRect(x, 0, 1, 12, QColor(r, g, b))
        p.setPen(QColor(T.P['muted']))
        p.setFont(T.font(7.5))
        for yv in (24, 31, 40, 50, 60, 72):
            x = (yv - lo) / (hi - lo) * (W_ - 1)
            p.drawText(QRectF(x - 18, 12, 36, 14), Qt.AlignCenter, f'Y {yv}' if yv != 31 else 'sea')
        p.end()
        return pm

    def set_height_mode(self, key):
        self.height_mode = key
        self.height_btns[key].setChecked(True)
        self.flat_row.setVisible(key == 'flatten')
        self.height_hint.setText(W.bullet_text({
            'raise': ['Click or drag: one layer higher', 'Right-click: lower', 'Ground under objects stays'],
            'lower': ['Click or drag: one layer lower', 'Right-click: raise'],
            'flatten': ['Set the height, or right-click a spot to copy it', 'Drag: flatten to that height'],
        }[key]))
        self.update_hint()
        getattr(self, 'overlay', None) and self.overlay.update()

    def set_flatten_y(self, y):
        self.flatten_y = y
        if self.tool == 'height':
            self.update_hint()
        getattr(self, 'overlay', None) and self.overlay.update()

    def set_height_brush(self, n):
        self.height_brush = n
        self.hbrush_lbl.setText(str(n))
        getattr(self, 'overlay', None) and self.overlay.update()

    def set_show_heights(self, on):
        self.show_heights = on
        getattr(self, 'terrain', None) and self.terrain.update()

    def build_habitat_panel(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.recipe_search = W.SearchField('Search habitats')
        self.recipe_search.textChanged.connect(self.fill_recipes)
        v.addWidget(self.recipe_search)
        self.recipe_list = QListWidget()
        self.recipe_list.setIconSize(QSize(30, 30))
        self.recipe_list.setMinimumHeight(260)
        self.recipe_list.setStyleSheet('QListWidget::item { padding: 3px 6px; border-radius: 8px; }'
                                       f'QListWidget::item:hover {{ background: {T.P["tilehi"]}; }}'
                                       f'QListWidget::item:selected {{ background: {T.P["sel"]}; color: {T.P["text"]}; }}')
        self.recipe_list.currentItemChanged.connect(self.recipe_chosen)
        v.addWidget(self.recipe_list)
        self.recipe_info = W.label('', 'small', wrap=True)
        v.addWidget(self.recipe_info)
        v.addWidget(W.bullets(['Click the map: build it  ·  R: turn', 'Uses the fewest items it needs',
                               'Water is dug in next to it', 'The game checks habitats on load']))
        self.tool_stack.addWidget(w)
        self.habitat_panel = w

    def build_stamp_panel(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.bp_list = QListWidget()
        self.bp_list.setIconSize(QSize(52, 52))
        self.bp_list.setMinimumHeight(330)
        self.bp_list.setSpacing(1)
        self.bp_list.setStyleSheet('QListWidget { background: transparent; border: none; }'
                                   'QListWidget::item { padding: 5px 6px; border-radius: 10px; }'
                                   f'QListWidget::item:hover {{ background: {T.P["tilehi"]}; }}'
                                   f'QListWidget::item:selected {{ background: {T.P["sel"]}; color: {T.P["text"]}; }}')
        self.bp_list.currentItemChanged.connect(self.blueprint_chosen)
        v.addWidget(self.bp_list)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.bp_btns = {}
        for n, (key, text, glyph, tip) in enumerate((
                ('import', 'Import…', T.G['open'], 'Add a blueprint file someone shared with you'),
                ('folder', 'Open folder', T.G['folder'], 'Show the folder the blueprints are saved in'),
                ('rename', 'Rename', T.G['edit'], 'Rename the selected blueprint'),
                ('delete', 'Delete', T.G['delete'], 'Delete the selected blueprint file'))):
            b = W.button(text, glyph, lambda k=key: self.blueprint_action(k), danger=key == 'delete', small=True,
                         tip=tip)
            grid.addWidget(b, n // 2, n % 2)
            self.bp_btns[key] = b
        v.addLayout(grid)
        self.bp_info = W.label('', 'small', wrap=True)
        v.addWidget(self.bp_info)
        self.level_check = QCheckBox('Level the ground under it')
        self.level_check.setChecked(True)
        self.level_check.setToolTip('Flatten the ground under the build first')
        self.level_check.toggled.connect(self.set_paste_level)
        v.addWidget(self.level_check)
        self.clear_check = QCheckBox('Clear small plants and stones in the way')
        self.clear_check.setChecked(True)
        self.clear_check.setToolTip('Removes grass and stones in the way; trees and furniture still block')
        self.clear_check.toggled.connect(lambda _: self.replan())
        v.addWidget(self.clear_check)
        v.addWidget(W.bullets(['Click: build  ·  R: turn', 'Page Up / Down: higher or lower  ·  Right-click: stop',
                               'New: Select, Shift-drag a box, Save blueprint']))
        self.tool_stack.addWidget(w)
        self.stamp_panel = w

    def load_recipes(self):
        """Minimum requirements per habitat, from data/habitat_recipes.json (tools/build_habitat_recipes.py)."""
        if self.recipes:
            return
        import json
        try:
            with open(os.path.join(pi.DATA, 'habitat_recipes.json'), encoding='utf-8') as f:
                rows = json.load(f)
        except (OSError, ValueError):
            rows = []
        self.recipes = {f'{r["dex"]}': r for r in rows}

    def recipe_needs(self, r):
        """Readable list of what a recipe places."""
        out = []
        for p in r['parts']:
            if p['kind'] == 'item':
                exact = ps.item_name(p['item']).lower() == p['label'].lower()
                out.append(f'{p["count"]} × {ps.item_name(p["item"])}' + ('' if exact else f' (for "{p["label"]}")'))
            elif p['kind'] == 'liquid':
                out.append(f'{p["count"]} × {p["label"].lower()} (dug into the ground)')
        return out

    def recipe_notes(self, r):
        return [p['note'] for p in r['parts'] if p['kind'] == 'note']

    def fill_recipes(self):
        self.load_recipes()
        q = self.recipe_search.text().strip().lower()
        self.recipe_list.blockSignals(True)
        cur = self.recipe['dex'] if self.recipe else None
        self.recipe_list.clear()
        sel = None
        have = set()
        if self.view_data:
            have = {h.type for h in self.view_data.isl.habitats}
        for key, r in sorted(self.recipes.items(), key=lambda kv: kv[1]['name'].lower()):
            needs = self.recipe_needs(r)
            if not self.knows('habitat', r.get('type')):
                continue
            if q and q not in r['name'].lower() and not any(q in n.lower() for n in needs):
                continue
            item = next((p['item'] for p in r['parts'] if p['kind'] == 'item'), 0)
            mark = '  ✓' if r.get('type') in have else ''
            it = QListWidgetItem(QIcon(self.app.assets.item(item, 30)) if item else QIcon(), f'  {r["name"]}{mark}')
            it.setToolTip('\n'.join(needs + self.recipe_notes(r))
                          + ('\nYou already have this habitat on this island.' if mark else ''))
            it.setData(Qt.UserRole, key)
            self.recipe_list.addItem(it)
            if key == cur:
                sel = it
        if sel:
            self.recipe_list.setCurrentItem(sel)
        self.recipe_list.blockSignals(False)

    def recipe_chosen(self, it, _=None):
        if not it:
            return
        self.recipe = self.recipes.get(it.data(Qt.UserRole))
        r = self.recipe
        if not r:
            return
        notes = self.recipe_notes(r)
        self.recipe_info.setText(f'{r["name"]}\n' + '\n'.join(self.recipe_needs(r))
                                 + (f'\nAlso: {"; ".join(notes)}' if notes else ''))
        if self.brush_at:
            self.stamp_ghost = self.stamp_parts(*self.brush_at)
            self.overlay and self.overlay.update()

    def recipe_layout(self, r):
        """Pieces of a recipe packed into a tight block: ([(variation, dx, dz, dir, on_table)], liquids [(dx, dz, block)],
        width, depth). Plated food goes on top of a table when there is one."""
        items = []
        table_var = None
        for p in r['parts']:
            if p['kind'] != 'item':
                continue
            for _ in range(p['count']):
                items.append((p['var'], p['label'].lower()))
            if 'table' in p['label'].lower() and table_var is None:
                table_var = p['var']
        food = [it for it in items if it[1] == 'plated food'] if table_var else []
        ground = [it for it in items if it not in food] if food else items
        sizes = [(var, pi.part_size(var)[1], pi.part_size(var)[3], lab) for var, lab in ground]
        sizes.sort(key=lambda t: -(t[1] * t[2]))
        area = sum(w * d for _, w, d, _ in sizes)
        row_w = max(max((w for _, w, _, _ in sizes), default=1), int(math.ceil(math.sqrt(area))))
        out, x, z, rowd = [], 0, 0, 0
        for var, w, d, lab in sizes:
            if x and x + w > row_w:
                x, z, rowd = 0, z + rowd, 0
            # direction 0: anchor at the box's south-west cell (box spans x..x+w-1, z-d+1..z)
            out.append((var, x, z + d - 1, 0, False))
            x += w
            rowd = max(rowd, d)
        width = max((dx + pi.part_size(v)[1] for v, dx, _, _, _ in out), default=1)
        depth = z + rowd
        if food:
            t = next(o for o in out if o[0] == table_var)
            for var, _ in food:
                out.append((var, t[1], t[2], 0, True))
        liquids = []
        k = 0
        for p in r['parts']:
            if p['kind'] == 'liquid':
                for _ in range(p['count']):
                    liquids.append((k % max(1, width), depth + k // max(1, width), p['block']))
                    k += 1
        if liquids:
            depth += (k - 1) // max(1, width) + 1
        return out, liquids, width, depth

    def stamp_parts(self, ax, az):
        """Pieces of the chosen recipe with the block's corner at (ax, az): (ok, [(var, x, y, z, dir)])."""
        r, isl = self.recipe, self.isl()
        self.stamp_liquids = []
        if not r or not isl:
            return False, []
        pieces, liquids, W_, D_ = self.recipe_layout(r)
        rot = self.stamp_rot % 4

        def turn(cx, cz):
            ww, dd = W_, D_
            for _ in range(rot):
                cx, cz = cz, (ww - 1) - cx
                ww, dd = dd, ww
            return cx, cz
        placed, ok = [], True
        tops = {}
        for var, dx, dz, d, on_table in pieces:
            _, w, h, dp = pi.part_size(var)
            bx0, bz0, bx1, bz1 = pi.box_of(dx, dz, d, w, dp)
            cx, cz = turn((bx0 + bx1) / 2, (bz0 + bz1) / 2)
            nd = (d + rot) % 4
            nx0, nz0, nx1, nz1 = pi.box_of(0, 0, nd, w, dp)
            x, z = ax + round(cx - (nx0 + nx1) / 2), az + round(cz - (nz0 + nz1) / 2)
            if on_table:
                y = tops.get((x, z))
                if y is None:
                    ok = False
                    y = 0
            else:
                y = isl.ground_y(var, x, z, nd)
                if y is None:
                    ok = False
                    y = 0
                else:
                    for c in isl._cells_of(var, x, y, z, nd):
                        tops[(c[0], c[2])] = max(tops.get((c[0], c[2]), 0), y + h)
            if isl.blocked(var, x, y, z, nd):
                ok = False
            placed.append((var, x, y, z, nd))
        cells = set()
        for var, x, y, z, d in placed:
            for c in isl._cells_of(var, x, y, z, d):
                if c[:3] in cells:
                    ok = False
                cells.add(c[:3])
        for dx, dz, bid in liquids:
            cx, cz = turn(dx, dz)
            x, z = ax + int(cx), az + int(cz)
            col = isl.column(x, z)
            if not col or col[0] != col[2] or any(True for _ in isl.objects_in(x, z, x, z)):
                ok = False
            self.stamp_liquids.append((x, z, bid))
        return ok, placed

    def stamp_here(self, wx, wz):
        ok, parts = self.stamp_parts(wx, wz)
        if not parts and not self.stamp_liquids:
            return
        if not ok:
            return self.app.toast('Not enough free, dry ground here for this habitat.', 'err')
        isl = self.isl()
        try:
            for x, z, bid in self.stamp_liquids:
                isl.set_liquid([(x, z)], bid)
            isl.refresh()
            for var, x, y, z, d in sorted(parts, key=lambda t: t[2]):
                isl.add_object(var, x, y, z, d)
        except pi.EditError as ex:
            return self.fail(ex)
        self.commit(f'Built a habitat: {self.recipe["name"]}')

    def fill_place_grid(self):
        q = self.place_search.text().strip().lower()
        self.place_grid.blockSignals(True)
        self.place_grid.clear()
        items = self.placeable()
        sel = None
        for item, var, (w, h, d) in items:
            name = ps.item_name(item)
            if q and q not in name.lower() or not self.knows('variation', var):
                continue
            it = QListWidgetItem(QIcon(self.app.assets.item(item, 40)), '')
            it.setData(Qt.UserRole, (item, var))
            it.setToolTip(f'{name}\n{w} × {d} blocks, {h} high')
            self.place_grid.addItem(it)
            if var == self.place_var:
                sel = it
        if sel:
            self.place_grid.setCurrentItem(sel)
        self.place_grid.blockSignals(False)
        self._place_filled = True

    def knows(self, kind, i):
        if self.view_data:
            return self.view_data.isl.knows(kind, i)
        return not self.app.save or self.app.save.common.knows(kind, i)

    def placeable(self):
        if not hasattr(self, '_placeable'):
            seen, out = set(), []
            px.map_part(0)
            newer = ps.NEW_IN_300.get('variation', ())
            # an item's first variation, but one the older game knows before the ones 3.0.0 added
            for var, (base, item, w, h, d, *_) in sorted(px._MAP_PARTS.items(), key=lambda v: (v[0] in newer, v[0])):
                if PLACE_AS.get(item, var) != var:
                    continue
                if item and item not in seen and ps.item_name(item) and not ps.item_name(item).startswith('Item '):
                    seen.add(item)
                    out.append((item, var, (max(1, w), max(1, h), max(1, d))))
            out.sort(key=lambda t: ps.item_name(t[0]).lower())
            self._placeable = out
        return self._placeable

    def place_chosen(self, it, _=None):
        if not it:
            return
        item, var = it.data(Qt.UserRole)
        self.place_var = var
        _, w, h, d = pi.part_size(var)
        self.place_info.setText(f'{ps.item_name(item)}  ·  {w} × {d}, {h} high  ·  turned {ROT_NAMES[self.place_dir]}')
        if self.tool != 'place':
            self.set_tool('place')

    def fill_block_grid(self):
        q = self.block_search.text().strip().lower()
        self.block_grid.blockSignals(True)
        self.block_grid.clear()
        sel = None
        rows = sorted(pi.paintable_blocks(), key=lambda t: (t[2], ps.item_name(t[1]).lower()))
        for bid, item, kind in rows:
            name = ps.item_name(item)
            if q and q not in name.lower() or not self.knows('item', item):
                continue
            it = QListWidgetItem(QIcon(self.app.assets.item(item, 36)), '')
            it.setData(Qt.UserRole, bid)
            it.setToolTip(f'{name}\n{"Natural ground" if kind == pi.K_TERRAIN else "Building block, floor or road"}')
            self.block_grid.addItem(it)
            if bid == self.paint_block:
                sel = it
        if sel:
            self.block_grid.setCurrentItem(sel)
        self.block_grid.blockSignals(False)
        self._blocks_filled = True
        self.block_chosen(self.block_grid.currentItem())

    def block_chosen(self, it, _=None):
        if it:
            self.paint_block = it.data(Qt.UserRole)
        self.update_block_info()

    def block_label(self, color=None):
        """The block the paint tool puts, with its colour: 'plaster wall, rose'."""
        n = self.block_color if color is None else color
        name = pi.block_name(self.paint_block)
        return f'{name}, {pi.PAINT_COLORS[n][0]}' if n in pi.PAINT_COLORS and pi.takes_paint(self.paint_block) else name

    def update_block_info(self):
        if self.repaint:
            n = self.block_color
            self.block_info.setText(f'Repaint to: {pi.PAINT_COLORS[n][0] if n in pi.PAINT_COLORS else "own colour"}')
        else:
            self.block_info.setText(f'Block: {self.block_label()}')

    def set_block_color(self, n):
        self.block_color = n if n in pi.PAINT_COLORS else 0
        self.block_paint_picker.set_value(self.block_color)
        self.update_block_info()
        getattr(self, 'overlay', None) and self.overlay.update()
        if self.mode3d and self.view3d:
            self.view3d.rehover()

    def set_repaint(self, on):
        self.repaint = bool(on)
        if self.repaint_check.isChecked() != self.repaint:
            self.repaint_check.setChecked(self.repaint)
        self.fill_preview = None
        self.update_block_info()
        self.update_tool_panels()
        self.update_hint()
        getattr(self, 'overlay', None) and self.overlay.update()
        if self.mode3d and self.view3d:
            self.view3d.rehover()

    def repainting(self):
        return self.tool == 'paint' and self.repaint

    def set_brush(self, n):
        self.brush = n
        self.brush_lbl.setText(str(n))
        getattr(self, 'overlay', None) and self.overlay.update()

    def set_op3d(self, k):
        """What the paint tool does in 3D: 'put' blocks, 'erase' blocks, or 'paint' the ground."""
        self.op3d = k
        self.op3d_btns[k].setChecked(True)
        self.fill_preview = None
        self.update_tool_panels()
        self.update_hint()
        if self.mode3d and self.view3d:
            self.view3d.rehover()
        getattr(self, 'overlay', None) and self.overlay.update()

    # ---------- brush shapes ----------
    def shape_row(self, tool):
        row = QHBoxLayout()
        row.setSpacing(4)
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        btns = {}
        for key, text, tip in SHAPES:
            if tool == 'height' and key == 'fill':
                continue
            b = QToolButton()
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            ic = QIcon()
            ic.addPixmap(shape_icon(key, T.P['text']), QIcon.Normal, QIcon.Off)
            ic.addPixmap(shape_icon(key, T.P['onaccent']), QIcon.Normal, QIcon.On)
            b.setIcon(ic)
            b.setIconSize(QSize(16, 16))
            b.setText(text)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setFixedHeight(30)
            b.setStyleSheet(f'QToolButton {{ border: 1px solid {T.P["line"]}; border-radius: 8px; background: {T.P["tile"]}; '
                            f'padding: 0 10px; color: {T.P["text"]}; font-weight: 600; }}'
                            f'QToolButton:hover {{ background: {T.P["tilehi"]}; }}'
                            f'QToolButton:checked {{ background: {T.P["accent"]}; border-color: {T.P["accent"]}; '
                            f'color: {T.P["onaccent"]}; }}')
            b.clicked.connect(lambda _=False, k=key, t=tool: self.set_shape(t, k))
            grp.addButton(b)
            row.addWidget(b)
            btns[key] = b
        btns[self.brush_shapes[tool]].setChecked(True)
        row.addStretch(1)
        setattr(self, f'{tool}_shape_btns', btns)
        return row

    def shape(self):
        return self.brush_shapes.get(self.tool, 'square')

    def set_shape(self, tool, key):
        self.brush_shapes[tool] = key
        btns = getattr(self, f'{tool}_shape_btns', {})
        if key in btns:
            btns[key].setChecked(True)
        self.fill_preview = None
        self.update_tool_panels()
        self.update_hint()
        if key == 'fill' and self.brush_at:
            self.fill_timer.start()
        getattr(self, 'overlay', None) and self.overlay.update()

    def set_fill_same_height(self, on):
        self.fill_same_height = on
        self.fill_preview = None
        if self.brush_at:
            self.fill_timer.start()

    def layer_erase_mode(self):
        b = self.layer_op.checkedButton()
        return bool(b and b.property('op') == 'erase')

    def erasing(self):
        """True while painting removes blocks (one-layer view: the Remove chip, or a right-button stroke; 3D: Remove
        blocks, or a right click)."""
        if self.tool != 'paint' or self.repaint or \
                (self.view_mode != 'layer' if not self.mode3d else self.op3d == 'paint'):
            return False
        d = self.drag
        if d and d.get('kind') in ('brush', 'rect'):
            return d.get('mode') == 'erase' or bool(d.get('erase'))
        return self.op3d == 'erase' if self.mode3d else self.layer_erase_mode()

    def update_tool_panels(self):
        """Show the controls that fit the current shape and view."""
        ps_ = self.brush_shapes['paint']
        in3d = self.mode3d
        self.brush_row.setVisible(ps_ == 'square')
        rp = self.repaint
        self.fill_check.setVisible(ps_ == 'fill' and not (rp and in3d) and
                                   (self.op3d == 'paint' if in3d else self.view_mode != 'layer'))
        self.layer_seg.setVisible(self.view_mode == 'layer' and not in3d and not rp)
        self.op3d_seg.setVisible(in3d and not rp)
        self.block_grid.setEnabled(not rp)          # Repaint keeps the blocks: the list does not matter then
        self.block_search.setEnabled(not rp)
        self.hbrush_row.setVisible(self.brush_shapes['height'] == 'square')
        if rp:
            where = 'the block you click' if in3d else f'blocks at Y {self.view_y}' if self.view_mode == 'layer' \
                else 'the ground'
            hint = {'fill': [f'Click: repaint the connected patch ({where})', 'Right-click: back to own colour'],
                    'box': [f'Drag: repaint a box ({where})', 'Right-drag: back to own colour']}.get(
                ps_, [f'Click or drag: repaint {where}', 'Right-click: back to own colour'])
        elif in3d and self.op3d != 'paint':
            put = self.op3d == 'put'
            other = 'Right-click: remove' if put else 'Right-click: put one'
            hint = {'fill': ['Click: fill the patch at that height', other],
                    'box': ['Drag: a box at that height', other]}.get(
                ps_, ['Click a face: put a block against it', 'Drag: a row at that height', other] if put else
                ['Click: remove a block', 'Drag: clear a row at that height', other])
        elif self.view_mode == 'layer' and not in3d:
            y = self.view_y
            hint = {'fill': [f'Click: fill the patch at Y {y}', 'Right-click: empty it'],
                    'box': [f'Drag: a box at Y {y}', 'Right-drag: empty it']}.get(
                ps_, [f'Click or drag: put blocks at Y {y}', 'Right-click: remove  ·  Shift-click: line'])
        else:
            hint = {'fill': ['Click: repaint the connected patch', 'Water stops it'],
                    'box': ['Drag: repaint a box']}.get(
                ps_, ['Click or drag: repaint the ground', 'Shift-click: a straight line'])
        hint = W.bullet_text(hint)
        self.block_hint.setText(hint)
        if self.tool == 'paint' and rp:
            self.tool_card.title_lbl.setText('Repaint blocks')
        elif self.tool == 'paint':
            if in3d:
                self.tool_card.title_lbl.setText({'put': 'Build blocks', 'erase': 'Remove blocks',
                                                  'paint': 'Paint ground'}[self.op3d])
            else:
                self.tool_card.title_lbl.setText(f'Build blocks at Y {self.view_y}' if self.view_mode == 'layer'
                                                 else 'Paint ground')
        self._fit_stack()

    # ---------- tools ----------
    def set_tool(self, key):
        if key == 'place' and self.place_var is None and self._place_filled and self.place_grid.count():
            self.place_grid.setCurrentRow(0)
        self.tool = key
        self.tool_btns[key].setChecked(True)
        self.drag = None
        self.ghost = None
        names = dict((k, n) for k, n, _ in TOOLS)
        self.tool_card.title_lbl.setText(names[key])
        if key in ('select', 'pick'):
            self.tool_stack.setCurrentWidget(self.select_panel)
        elif key == 'height':
            self.tool_stack.setCurrentWidget(self.height_panel)
            self.height_legend.setPixmap(self.height_legend_pixmap())
            getattr(self, 'terrain', None) and self.terrain.update()
        elif key == 'habitat':
            self.tool_stack.setCurrentWidget(self.habitat_panel)
            self.fill_recipes()
        elif key == 'place':
            if not self._place_filled:
                self.fill_place_grid()
            self.tool_stack.setCurrentWidget(self.place_panel)
        elif key == 'stamp':
            self.fill_blueprints()
            self.tool_stack.setCurrentWidget(self.stamp_panel)
        else:
            if not self._blocks_filled:
                self.fill_block_grid()
            self.tool_stack.setCurrentWidget(self.block_panel)
            self.update_block_info()
        self.update_tool_panels()
        self.set_cursor()
        self.stamp_ghost = None
        self.fill_preview = None
        if key != 'stamp':
            self.paste_plan = None
        getattr(self, 'terrain', None) and self.terrain.update()
        self.update_hint()
        self.update_inspector()
        if self.overlay:
            self.overlay.update()
        for mk in self.markers:
            mk.update()
        if self.mode3d and self.view3d:
            # the new tool may look at something else under the pointer (through objects and water, or not)
            QTimer.singleShot(0, self.view3d.rehover)

    def cursor_for_tool(self):
        return Qt.ArrowCursor if self.tool == 'select' else Qt.CrossCursor

    def set_busy(self, on):
        """Wait cursor over the map views while a big edit runs, else the tool's cursor."""
        c = Qt.WaitCursor if on else self.cursor_for_tool()
        self.view.viewport().setCursor(c)
        if self.view3d:
            self.view3d.setCursor(c)

    def set_cursor(self):
        self.set_busy(False)

    def carry_hint(self):
        d = self.drag
        if d and d.get('carry'):
            return ('Click: place the copy' if d['carry'] == 'copy' else 'Click: put it down') + \
                '  ·  Right-click or Esc: cancel'
        return None

    def update_hint(self):
        sh = self.shape()
        size = '' if sh in ('box', 'fill') else '  ·  [ ]: brush size'
        if self.mode3d:
            return self.update_hint3d(sh, size)
        if self.tool == 'paint' and self.repaint:
            paint = {'fill': 'Click: repaint the patch', 'box': 'Drag: repaint a box'}.get(
                sh, 'Click or drag: repaint  ·  Shift-click: line') + '  ·  Right-click: own colour' + size
        elif self.tool == 'paint' and self.view_mode == 'layer':
            y = self.view_y
            paint = {'fill': f'Click: fill at Y {y}  ·  Right-click: empty',
                     'box': f'Drag: a box at Y {y}  ·  Right-drag: empty'}.get(
                sh, f'Put blocks at Y {y}  ·  Right-click: remove  ·  Shift-click: line') + size
        else:
            paint = {'fill': 'Click: fill the patch', 'box': 'Drag: paint a box'}.get(
                sh, 'Click or drag: paint  ·  Shift-click: line') + size
        text = self.carry_hint() or {
            'select': 'Click: select  ·  Shift-drag: box  ·  Right-click: grab or copy  ·  Drag a home pin: move in',
            'place': 'Click: place  ·  R: turn  ·  Right-click: stop',
            'paint': paint,
            'height': self.height_line() + (size if sh != 'box' else '  ·  Drag: a box'),
            'habitat': 'Click: build here  ·  R: turn',
            'stamp': 'Click: build  ·  R: turn  ·  PgUp / PgDn: height  ·  Right-click: stop'
                     if self.paste_bp else 'Pick a blueprint, or copy with Ctrl+C',
            'pick': 'Click an object or the ground to use it'}[self.tool]
        if self.view_mode != 'all' and self.tool not in ('stamp',):
            text += '  ·  PgUp / PgDn: layer'
        self.hint.setText(text)
        self.hint.adjustSize()
        self.place_floating()

    def height_line(self):
        return {'raise': 'Click: raise  ·  Right-click: lower',
                'lower': 'Click: lower  ·  Right-click: raise',
                'flatten': f'Drag: flatten to Y {self.flatten_y}  ·  Right-click: copy a height'}[self.height_mode]

    def update_hint3d(self, sh, size):
        turn = '  ·  Right + left drag: turn'
        if self.tool == 'paint' and self.repaint:
            paint = {'fill': 'Click: repaint the patch', 'box': 'Drag: repaint a box'}.get(
                sh, 'Click a block: repaint it  ·  Shift-click: line') + '  ·  Right-click: own colour' + size
        elif self.tool == 'paint':
            op = self.op3d
            if op == 'paint':
                paint = {'fill': 'Click: fill the patch', 'box': 'Drag: paint a box'}.get(
                    sh, 'Click or drag: paint  ·  Shift-click: line') + size
            else:
                other = 'Right-click: remove' if op == 'put' else 'Right-click: put one'
                paint = {'fill': 'Click: fill at that height', 'box': 'Drag: a box at that height'}.get(
                    sh, ('Click a face: put a block' if op == 'put' else 'Click: remove a block')
                    + '  ·  Shift-click: line') + f'  ·  {other}' + size
        else:
            paint = ''
        text = self.carry_hint() or {
            'select': 'Click: select  ·  Drag: move  ·  Right-click: grab or copy  ·  Shift-drag: box',
            'place': 'Click: place  ·  R: turn  ·  Right-click: stop' + turn,
            'paint': paint + turn,
            'height': self.height_line() + (size if sh != 'box' else '  ·  Drag: a box') + turn,
            'habitat': 'Click: build here  ·  R: turn' + turn,
            'stamp': ('Click: build  ·  R: turn  ·  PgUp / PgDn: height  ·  Right-click: stop'
                      if self.paste_bp else 'Pick a blueprint, or copy with Ctrl+C') + turn,
            'pick': 'Click an object or block to use it'}[self.tool]
        if self.view_mode != 'all' and self.tool not in ('stamp',):
            text += '  ·  PgUp / PgDn: layer'
        self.hint.setText(text)
        self.hint.adjustSize()
        self.place_floating()

    def brush_cells(self, wx, wz):
        size = self.height_brush if self.tool == 'height' else self.brush
        sh = self.shape()
        if sh in ('box', 'fill'):
            return [(wx, wz)]
        lo, hi = -((size - 1) // 2), size // 2
        return [(wx + dx, wz + dz) for dz in range(lo, hi + 1) for dx in range(lo, hi + 1)]

    @staticmethod
    def line_cells(a, b):
        """Cells on a straight line from a to b (Bresenham)."""
        (x0, z0), (x1, z1) = a, b
        dx, dz = abs(x1 - x0), -abs(z1 - z0)
        sx, sz = (1 if x0 < x1 else -1), (1 if z0 < z1 else -1)
        err, out = dx + dz, []
        while True:
            out.append((x0, z0))
            if (x0, z0) == (x1, z1) or len(out) > 4096:
                return out
            e2 = 2 * err
            if e2 >= dz:
                err += dz
                x0 += sx
            if e2 <= dx:
                err += dx
                z0 += sz

    # ---------- floating widgets ----------
    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self.place_floating)

    def place_floating(self):
        v = self.view
        host = self.view3d if self.mode3d and self.view3d else v      # the tool bar, height bar and hint go here
        self.zoombox.adjustSize()
        self.zoombox.move(v.width() - self.zoombox.width() - 14, 14)
        self.toolbox.adjustSize()
        self.toolbox.move(14, 14)
        self.height_bar.adjustSize()
        self.height_bar.move(max(70, (host.width() - self.height_bar.width()) // 2), 14)
        self.height_bar.setVisible(self.view_data is not None)
        self.toolbox.raise_()
        self.height_bar.raise_()
        self.scalebar.move(14, v.height() - self.scalebar.height() - 12)
        self.minimap.move(v.width() - self.minimap.width() - 14, v.height() - self.minimap.height() - 14)
        self.minimap.setVisible(self.opts['minimap'] and self.view_data is not None and not self.mode3d)
        # one line when it fits, wrapped to the view's width when it does not
        self.hint.setWordWrap(True)
        natural = self.hint.fontMetrics().horizontalAdvance(self.hint.text()) + 28
        self.hint.setFixedWidth(max(120, min(natural, host.width() - 40)))
        self.hint.setFixedHeight(self.hint.heightForWidth(self.hint.width()))
        hx, hy = (host.width() - self.hint.width()) // 2, host.height() - self.hint.height() - 14
        if host is v:            # 2D: the scale bar (bottom left) and the mini map (bottom right) share the bottom edge
            hr = self.hint.geometry().translated(hx - self.hint.x(), hy - self.hint.y())
            for w in (self.scalebar, self.minimap):
                if w.isVisible() and hr.intersects(w.geometry()):
                    hy = min(hy, w.y() - self.hint.height() - 8)
        self.hint.move(hx, hy)
        self.hint.raise_()
        self.overlay_msg.adjustSize()
        self.overlay_msg.move((v.width() - self.overlay_msg.width()) // 2, (v.height() - self.overlay_msg.height()) // 2)
        if getattr(self, 'hint3d', None) is not None and self.hint3d.isVisible():
            self.hint3d.place()
        if getattr(self, 'tour', None) is not None and self.tour.running():
            self.tour.place()
        zb3 = getattr(self, 'zoombox3d', None)
        if zb3 is not None:
            zb3.adjustSize()
            zb3.move(host.width() - zb3.width() - 14, 14)
            zb3.raise_()

    # ---------- islands ----------
    def save_changed(self):
        self._place_filled = self._blocks_filled = False     # what can be placed depends on the save's game version
        self.view_data, self.area = None, None
        self.selection, self.sel_habitat, self.sel_box = [], None, None
        self.view_mode = 'all'
        st = self.app.save.stage_files() if self.app.save else {}
        self.isl_combo.blockSignals(True)
        self.isl_combo.clear()
        for n in st:
            self.isl_combo.addItem(T.glyph_icon(T.G['map'], 'muted', 16), ps.name_of(ps.AREA_NAMES, n, 'Area'), n)
        self.isl_combo.blockSignals(False)
        self.update_zones()
        self.clear_scene()

    @property
    def data(self):
        return self.view_data

    def refresh(self):
        if not self.app.save:
            return
        st = self.app.save.stage_files()
        if self.pending is not None and self.pending[0] in st:
            self.area = self.pending[0]
        if self.area not in st:
            self.area = next(iter(st), None)
        self.show_island_choice()
        self.ensure()

    def choose(self, area):
        if area == self.area and self.view_data:
            return
        self.area, self.highlight, self.pending = area, None, None
        self.show_island_choice()
        self.selection, self.sel_habitat, self.sel_box = [], None, None
        self.ensure()

    def focus_home(self, v):
        self.pending = (v['home_area'], v['index'], v['home_xyz'])
        self.highlight = v['index']

    def message(self, text):
        if text:
            self.overlay_msg.setText(text)
            self.overlay_msg.show()
            self.place_floating()
        else:
            self.overlay_msg.hide()

    def ensure(self):
        app, a = self.app, self.area
        if a is None:
            self.clear_scene()
            return self.message('This save has no island files.')
        key = (app.save.folder, a)
        if key in app.map_cache:
            self.show_island(app.map_cache[key])
            return
        self.clear_scene()
        self.message(f'Reading {ps.name_of(ps.AREA_NAMES, a, "the island")}…')
        if key in self.loading:
            return
        self.loading.add(key)
        path = app.save.stage_files()[a]
        from gui.maprender import load_island
        app.run_bg('map', key, lambda: load_island(path, a))

    def loaded(self, key, result, err):
        self.loading.discard(key)
        if err:
            if self.app.save and (self.app.save.folder, self.area) == key:
                self.message(f'Cannot read this island:\n{err}')
            return
        cache = self.app.map_cache
        cache[key] = result
        # keep memory in check: unedited islands other than the newest two are dropped
        keep = [k for k in cache if cache[k].isl.edited]
        rest = [k for k in cache if k not in keep]
        for k in rest[:-2]:
            del cache[k]
        if self.app.save and key[0] == self.app.save.folder:
            self.app.save.islands[key[1]] = result.isl
        if self.app.save and (self.app.save.folder, self.area) == key:
            self.show_island(result)

    def clear_scene(self):
        if self.view3d:
            self.view3d.clear()
        if self.mode3d:
            self.toggle_3d(False)
        self.scene.clear()
        self.terrain = self.objects_item = self.habitats_item = self.grid_item = self.overlay = None
        self.markers, self.zone_labels = [], []
        self.view_data = None
        self.place_floating()

    def show_island(self, v):
        fresh = v is not self.view_data
        if fresh:
            self.clear_scene()
            self.view_data = v
            if self.app.save:
                self.app.save.islands[self.area] = v.isl
            self.prepare_view(v)
            isl = v.isl
            self.scene.setSceneRect(QRectF(-400, -400, isl.width + 800, isl.height + 800))
            self.terrain = TerrainItem(self)
            self.scene.addItem(self.terrain)
            self.grid_item = GridItem(self)
            self.scene.addItem(self.grid_item)
            self.objects_item = ObjectsItem(self)
            self.scene.addItem(self.objects_item)
            self.habitats_item = HabitatsItem(self)
            self.scene.addItem(self.habitats_item)
            self.overlay = OverlayItem(self)
            self.scene.addItem(self.overlay)
            for z in isl.zones:
                x0, z0, x1, z1 = z.box
                lab = ZoneLabel(self, z, QPointF((x0 + x1 + 1) / 2 - isl.x0, z0 - isl.z0 - 2))
                self.scene.addItem(lab)
                self.zone_labels.append(lab)
        self.message('')
        if fresh:
            # the height view carries over to the island just opened
            self.fill_preview, self.paste_plan, self._paste_img = None, None, None
            if v.isl.cut != (127 if self.view_mode == 'all' else self.view_y):
                self.view_timer.start()
            elif self.view_mode == 'layer':
                self.ensure_layer_pm(v)
            self.height_bar.sync()
            self._place_filled = self._blocks_filled = False
            if not self.knows('variation', self.place_var):
                self.place_var = None
                self.place_info.clear()
            if not self.knows('item', pi.block_item(self.paint_block)):
                self.paint_block = 3
            if self.recipe and not self.knows('habitat', self.recipe.get('type')):
                self.recipe = None
                self.recipe_info.clear()
            self.set_tool(self.tool)
        self.update_markers()
        self.update_side()
        self.update_zones()
        self.update_inspector()
        self.place_floating()
        if self.pending and self.pending[0] == self.area:
            _, idx, (x, y, z) = self.pending
            self.pending = None
            if fresh:
                self.fit(True, animate=False)
            self.view.fly_to(QPointF(x - v.isl.x0 + 0.5, z - v.isl.z0 + 0.5), 8.0, 650)
        elif fresh:
            self.fit(True, animate=False)
        if fresh:
            self.zone3d = None
            if self.mode3d and self.view3d:
                self.view3d.set_island(v.isl, v.isl.zones[0])
                self.view3d.set_cut(v.isl.cut)
                self.labels3d()
            if v.isl.last_dirty or v.objects_seen != v.isl.objects_version:
                # undo / redo changed this island while another one was on screen
                self.after_edit()
        QTimer.singleShot(400, self.maybe_hint3d)

    def prepare_view(self, v):
        """Qt pixmaps for an IslandView (made in the GUI thread)."""
        if getattr(v, 'base_pm', None) is None:
            v.base_pm = QPixmap.fromImage(pil_to_qimage(v.base))
            v.objects_pm = QPixmap.fromImage(pil_to_qimage(v.objects))
            isl = v.isl
            v.tiles_with_data = {(((ci & 63) * 32 - isl.x0) // 32, ((ci >> 6) * 32 - isl.z0) // 32) for ci, _ in isl.alloc}
            v._contour = None
            v.objects_seen = isl.objects_version

            def contour_pm():
                if v._contour is None:
                    from PIL import Image, ImageChops
                    hts = Image.frombytes('L', (isl.width, isl.height), bytes(isl.floor_h))
                    q = hts.point(lambda h: 255 if h == 255 else h // 4 * 4)
                    e1 = ImageChops.difference(q, ImageChops.offset(q, 1, 0))
                    e2 = ImageChops.difference(q, ImageChops.offset(q, 0, 1))
                    m = ImageChops.lighter(e1, e2).point(lambda d: 160 if 0 < d < 60 else 0)
                    img = Image.new('RGBA', m.size, (20, 26, 30, 0))
                    img.putalpha(m)
                    v._contour = QPixmap.fromImage(pil_to_qimage(img))
                return v._contour
            v.contour_pm = contour_pm
            v._heights = None

            def heights_pm():
                if v._heights is None:
                    from gui.maprender import render_heights
                    v._heights = QPixmap.fromImage(pil_to_qimage(render_heights(isl, 0, 0, isl.width, isl.height)))
                return v._heights
            v.heights_pm = heights_pm

    def update_zones(self):
        v = self.view_data
        zc = self.zone_combo
        zc.blockSignals(True)
        zc.clear()
        for z in (v.isl.zones if v else ()):
            zc.addItem(T.glyph_icon(T.G.get(ZONE_GLYPH.get(z.kind, 'pin'), ''), 'muted', 16), z.title, z)
            zc.setItemData(zc.count() - 1, f'{z.note}\n{len(z.chunks)} chunks · {z.objects:,} objects', Qt.ToolTipRole)
        cur = self.zone3d if v and self.zone3d in v.isl.zones else None
        zc.setCurrentIndex(v.isl.zones.index(cur) if cur else 0)
        zc.blockSignals(False)
        n = len(v.isl.zones) if v else 0
        zc.setEnabled(n > 1)
        self.zone_sep.setVisible(n > 0)
        self.zone_lbl.setVisible(n > 0)
        zc.setVisible(n > 0)
        zc.setToolTip('Other places stored in this island file' if n > 1 else 'This file holds only the island')

    def show_island_choice(self):
        i = self.isl_combo.findData(self.area)
        if i >= 0 and i != self.isl_combo.currentIndex():
            self.isl_combo.blockSignals(True)
            self.isl_combo.setCurrentIndex(i)
            self.isl_combo.blockSignals(False)

    def build_where_bar(self):
        """Above the map: which island and which area of its file, and the 2D / 3D switch."""
        bar = QFrame()
        bar.setStyleSheet(f'QFrame#Where {{ border: none; border-bottom: 1px solid {T.P["line"]}; }}')
        bar.setObjectName('Where')
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(8)
        self.isl_combo = QComboBox()
        self.isl_combo.setMinimumWidth(200)
        self.isl_combo.setToolTip('Island to show')
        self.isl_combo.currentIndexChanged.connect(
            lambda i: i >= 0 and self.isl_combo.itemData(i) is not None and self.choose(self.isl_combo.itemData(i)))
        self.zone_sep = QLabel()
        self.zone_sep.setPixmap(T.glyph_pixmap(T.G['chevron'], 14, T.P['faint']))
        self.zone_combo = QComboBox()
        self.zone_combo.setMinimumWidth(220)
        self.zone_combo.activated.connect(lambda i: self.zone_combo.itemData(i) and self.fly_zone(self.zone_combo.itemData(i)))
        self.zone_note = QLabel()          # kept for older callers; the area's description shows as a tooltip
        self.zone_lbl = W.label('Sub Area', 'muted')
        bl.addWidget(W.label('Area', 'muted'))
        bl.addWidget(self.isl_combo)
        bl.addWidget(self.zone_sep)
        bl.addWidget(self.zone_lbl)
        bl.addWidget(self.zone_combo)
        bl.addStretch(1)
        self.dim_btns = {}
        seg_box = QFrame()
        seg_box.setObjectName('DimSeg')
        seg_box.setStyleSheet(
            f'QFrame#DimSeg {{ border: 1px solid {T.P["line2"]}; border-radius: 10px; background: {T.P["card2"]}; }}'
            f'QToolButton {{ border: none; border-radius: 7px; padding: 4px 12px; color: {T.P["muted"]}; '
            f'font-weight: 700; background: transparent; }}'
            f'QToolButton:hover {{ color: {T.P["text"]}; background: {T.P["tilehi"]}; }}'
            f'QToolButton:checked {{ background: {T.P["accent"]}; color: {T.P["onaccent"]}; }}')
        seg = QHBoxLayout(seg_box)
        seg.setContentsMargins(3, 3, 3, 3)
        seg.setSpacing(2)
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        for key, text, tip in (('2d', '2D', 'Map from above (3)'), ('3d', '3D', 'Look around in 3D (3)')):
            b = QToolButton()
            b.setText(text)
            ic = QIcon()
            ic.addPixmap(dim_icon(key, T.P['muted']), QIcon.Normal, QIcon.Off)
            ic.addPixmap(dim_icon(key, T.P['onaccent']), QIcon.Normal, QIcon.On)
            b.setIcon(ic)
            b.setIconSize(QSize(16, 16))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key: self.toggle_3d(k == '3d'))
            grp.addButton(b)
            seg.addWidget(b)
            self.dim_btns[key] = b
        self.dim_btns['2d'].setChecked(True)
        self.tour_btn = W.button('Tutorial', T.G['bulb'], self.open_tour, flat=True, small=True,
                                 tip='Learn the 3D editor, step by step')
        bl.addWidget(self.tour_btn)
        bl.addWidget(seg_box)
        return bar

    def start_pick_cut(self):
        if self.tool != 'select':
            self.set_tool('select')
        self.pick_cut = True
        self.hint.setText('Click a roof or ceiling: hide everything above  ·  Esc: cancel')
        self.hint.adjustSize()
        self.place_floating()
        self.view.viewport().setCursor(Qt.CrossCursor)
        if self.view3d:
            self.view3d.setCursor(Qt.CrossCursor)

    # ---------- height view: all / look inside / one layer ----------
    def default_layer(self):
        """Ground height at the middle of the view (where a new layer view starts)."""
        v = self.view_data
        if not v:
            return 40
        c = self.view.mapToScene(self.view.viewport().rect().center())
        col = v.isl.column(int(c.x()) + v.isl.x0, int(c.y()) + v.isl.z0)
        return col[2] if col else 40

    def set_view(self, mode=None, y=None):
        """Change the height view. The map follows a moment later (quick repeated steps redraw once)."""
        if mode is not None:
            self.view_mode = mode
        if y is not None:
            self.view_y = max(1, min(126, int(y)))
        if self.view_mode != 'all' and self.view_y is None:
            self.view_y = self.default_layer()
        self.height_bar.sync()
        self.fill_preview = None
        self.update_tool_panels()
        self.update_hint()
        self.view_timer.start()

    def step_layer(self, n):
        if self.view_mode == 'all':
            self.set_view('layer')
            return
        self.set_view(y=(self.view_y or self.default_layer()) + n)

    def toggle_layer(self):
        self.set_view('all' if self.view_mode == 'layer' else 'layer')

    def apply_view(self):
        """Re-read the surface for the chosen height and redraw what changed."""
        v = self.view_data
        if not v:
            return
        isl = v.isl
        want = 127 if self.view_mode == 'all' else self.view_y
        cols = isl.set_cut(want)
        from gui.maprender import render_base, render_objects
        if cols is not None and len(cols) > 20000:
            cols = None             # most of the island changed: one full redraw is quicker
        if cols is None:
            v.base = render_base(isl)
            v.base_pm = QPixmap.fromImage(pil_to_qimage(v.base))
            v._contour = None
            v._heights = None
            self.terrain.drop_tiles()
            v.layer_pm = None
        elif cols:
            self.redraw_columns(cols)
        ly = self.view_y if self.view_mode == 'layer' else None
        if cols is None or cols or getattr(v, 'objects_layer', None) != ly:
            v.objects = render_objects(isl, ly)
            v.objects_pm = QPixmap.fromImage(pil_to_qimage(v.objects))
            v.objects_seen = isl.objects_version
            v.objects_layer = ly
        if self.view_mode == 'layer':
            self.ensure_layer_pm(v)
        for it in (self.terrain, self.objects_item, self.overlay):
            it and it.update()
        self.minimap.update()
        if self.view3d:
            self.view3d.set_cut(isl.cut)
        if self.mode3d and self.view3d:
            QTimer.singleShot(0, self.view3d.rehover)      # the pointer may now look at what was hidden
        elif self.brush_at:
            self.hover_info(*self.brush_at)

    def ensure_layer_pm(self, v):
        """The veil over empty cells for the one-layer view at the current height."""
        if getattr(v, 'layer_pm', None) is not None and getattr(v, 'layer_y', None) == self.view_y \
                and v.isl.cut == self.view_y:
            return
        from gui.maprender import render_layer
        if v.isl.cut != self.view_y:
            return
        v.layer_pm = QPixmap.fromImage(pil_to_qimage(render_layer(v.isl, self.view_y)))
        v.layer_y = self.view_y

    def fly_zone(self, z):
        v = self.view_data
        if not v:
            return
        self.zone3d = z
        if self.mode3d and self.view3d:
            self.view3d.set_island(v.isl, z)
            self.labels3d()
        isl = v.isl
        x0, z0, x1, z1 = z.box
        vw, vh = max(50, self.view.viewport().width()), max(50, self.view.viewport().height())
        zoom = max(MIN_ZOOM, min(vw / (x1 - x0 + 40), vh / (z1 - z0 + 40)))
        self.view.fly_to(QPointF((x0 + x1) / 2 - isl.x0, (z0 + z1) / 2 - isl.z0), zoom, 650)
        i = v.isl.zones.index(z) if z in v.isl.zones else -1
        if i >= 0 and self.zone_combo.currentIndex() != i:
            self.zone_combo.blockSignals(True)
            self.zone_combo.setCurrentIndex(i)
            self.zone_combo.blockSignals(False)
        if z.kind == 'center':
            self.app.toast('Tip: Look inside (around Y 60) shows the rooms.', 'info')

    def update_markers(self):
        for mk in self.markers:
            self.scene.removeItem(mk)
        self.markers = []
        v, c = self.view_data, self.c
        if not v or not c or not self.opts['homes']:
            return
        for i, name, x, y, z in px.homes_on(c, self.area):
            mk = HomeMarker(self, i, name, QPointF(x - v.isl.x0 + 0.5, z - v.isl.z0 + 0.5))
            self.scene.addItem(mk)
            self.markers.append(mk)
        if self.mode3d:
            self.labels3d()

    def update_side(self):
        v, c = self.view_data, self.c
        self.res_list.clear()
        if not v or not c:
            return
        homes = px.homes_on(c, self.area)
        for i, name, x, y, z in sorted(homes, key=lambda h: h[1]):
            it = QListWidgetItem(QIcon(self.app.assets.villager(i, 28, circle=True)), f'  {name}')
            it.setData(Qt.UserRole, i)
            it.setToolTip(f'X {x}  Y {y}  Z {z}')
            self.res_list.addItem(it)
        if not homes:
            it = QListWidgetItem('No resident has a home on this island.')
            it.setFlags(Qt.NoItemFlags)
            self.res_list.addItem(it)
        isl = v.isl
        x0, z0, x1, z1 = isl.main_box()
        main_objs = isl.zones[0].objects
        self.stats.setText(f'{isl.name}\n{x1 - x0 + 1} × {z1 - z0 + 1} blocks · {isl.chunks} chunks in the file\n'
                           f'{main_objs:,} placed objects · {len(isl.habitats)} habitat{"s" if len(isl.habitats) != 1 else ""}'
                           f' · {len(homes)} resident home{"s" if len(homes) != 1 else ""}')
        while self.top_box.count():
            w = self.top_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.top_box.addWidget(W.label('MOST PLACED', 'caps'), 0, 0, 1, 3)
        for n, (item, cnt) in enumerate(v.top, 1):
            ic = QLabel()
            ic.setPixmap(self.app.assets.item(item, 22))
            self.top_box.addWidget(ic, n, 0)
            nm = W.label(ps.item_name(item))
            nm.setToolTip(f'Item ID {item}')
            self.top_box.addWidget(nm, n, 1)
            self.top_box.addWidget(W.label(f'{cnt:,}', 'muted'), n, 2, Qt.AlignRight)
        self.top_box.setColumnStretch(1, 1)

    # ---------- inspector ----------
    def update_inspector(self):
        self._update_inspector()
        if self.tool_stack.currentWidget() is self.select_panel:
            self._fit_stack()

    def _update_inspector(self):
        v = self.view_data
        isl = v.isl if v else None
        sel = [isl.by_handle[h] for h in self.selection if isl and h in isl.by_handle] if isl else []
        self.selection = [o.handle for o in sel]
        area = self.sel_box is not None and isl is not None
        for k, b in self.sel_btns.items():
            b.setVisible(bool(sel) or (area and k in ('copy', 'blueprint')))
        self.sel_blocks.setVisible(area)
        self.sel_hint.setVisible(bool(sel) or area)
        self.hab_box.setVisible(False)
        self._menu_habitat = None
        self.update_paint_box(sel)
        if sel:
            if len(sel) == 1:
                o = sel[0]
                self.sel_icon.setPixmap(self.app.assets.item(o.item, 44) if o.item else T.glyph_pixmap(T.G['grid'], 26, T.P['muted']))
                self.sel_name.setText(o.name)
                self.sel_sub.setText((f'Item ID {o.item}  ·  ' if o.item else '') + f'{o.w} × {o.dp} blocks, {o.h} high')
                col = isl.column(o.x, o.z)
                above = o.y - (col[2] + 1) if col else 0
                hab = next((h for h in isl.habitats if h.min[0] <= o.x <= h.max[0] and h.min[2] <= o.z <= h.max[2]), None)
                self.sel_info.setText(f'X {o.x}   Y {o.y}   Z {o.z}   ·   faces {pi.DIR_NAMES[o.dir]}'
                                      + (f'\n{above} block{"s" if above != 1 else ""} above the ground' if above > 0 else '')
                                      + (f'\nPart of the habitat "{hab.name}"' if hab else ''))
                if hab and hab.home != (0, 0, 0) and self.c:
                    # habitats are mostly covered by their own objects: offer the move from here too
                    self._menu_habitat = hab
                    self.hab_box.setVisible(True)
                    i = px.occupant(self.c, self.area, hab.uid)
                    self.hab_move.setText('Swap in another resident…' if i is not None else 'Move a resident in…')
            else:
                cnt = Counter(o.name for o in sel)
                self.sel_icon.setPixmap(T.glyph_pixmap(T.G['grid'], 26, T.P['accent']))
                self.sel_name.setText(f'{len(sel)} objects')
                self.sel_sub.setText(', '.join(f'{n} × {k}' for k, n in cnt.most_common(3)) + ('…' if len(cnt) > 3 else ''))
                self.sel_info.setText('Moves, turns and deletes apply to all of them.')
            if area:
                self.sel_info.setText(self.sel_info.text() + '\n' + self.area_text())
            self.sel_btns['rotate'].setText('Rotate' if len(sel) == 1 else 'Rotate each')
            return
        self.sel_icon.setPixmap(QPixmap())
        if area:
            self.sel_icon.setPixmap(T.glyph_pixmap(T.G['grid'], 26, T.P['accent']))
            x0, z0, x1, z1 = self.sel_box
            self.sel_name.setText(f'Area {x1 - x0 + 1} × {z1 - z0 + 1}')
            self.sel_sub.setText('No objects in it')
            self.sel_info.setText(self.area_text())
            return
        h = self.sel_habitat
        if h and isl and h in isl.habitats:
            self.sel_icon.setPixmap(T.glyph_pixmap(T.G['home'], 26, T.P['gold']))
            self.sel_name.setText(h.name)
            w, d = h.max[0] - h.min[0] + 1, h.max[2] - h.min[2] + 1
            self.sel_sub.setText(f'Habitat  ·  {w} × {d} blocks')
            who = None
            if self.c:
                i = px.occupant(self.c, self.area, h.uid)
                who = ps.name_of(ps.VILLAGER_NAMES, i, 'Resident') if i is not None else None
            ok = h.home != (0, 0, 0)
            self.sel_info.setText(W.bullet_text([f'Home of {who}' if who else 'Nobody lives here yet' if ok else
                                                 'Not complete: nobody can live here',
                                                 'Made by the objects inside it', 'The game rechecks it on load']))
            self.hab_box.setVisible(bool(self.c) and ok)
            self._menu_habitat = h
            self.hab_move.setText('Swap in another resident…' if who else 'Move a resident in…')
            return
        self.sel_habitat = None
        self.sel_name.setText('Nothing selected')
        if self.tool == 'pick':
            self.sel_sub.setText('Click an object or the ground to use it')
        else:
            self.sel_sub.setText('Click an object or habitat  ·  Shift-drag a box')
        self.sel_info.setText('')

    def area_text(self):
        """What a copy of the box selection would take."""
        isl = self.isl()
        if not isl or not self.sel_box:
            return ''
        key = (self.area, self.sel_box, isl.objects_version, len(isl.history))
        if getattr(self, '_sel_cells', None) is None or self._sel_cells[0] != key:
            n = len(isl.built_cells(*self.sel_box))
            self._sel_cells = (key, n)
        n = self._sel_cells[1]
        return (f'{n:,} built block{"s" if n != 1 else ""} in the box, copied with it'
                if n else 'Only objects in the box')

    # ---------- paint on objects ----------
    def update_paint_box(self, sel):
        dye = [o for o in sel if pi.dyeable(o.item)]
        self.paint_box.setVisible(bool(dye))
        if not dye:
            return
        # only the first colour: on placed objects the next fields of the extra word are not paint colours (in game
        # 2026-12-10: a chair's "part 2 = 3" showed light grey, not blue), so Part 2 / Part 3 are hidden
        self.paint_part = 0
        self.paint_parts.button(0).setChecked(True)
        for k in range(3):
            self.paint_parts.button(k).setVisible(False)
        part = self.paint_part
        vals = {o.paint[part] for o in dye}
        cur = next(iter(vals)) if len(vals) == 1 else 0
        self.paint_picker.set_value(cur if cur in pi.PAINT_COLORS or cur == 0 else -1, mixed=len(vals) > 1)
        for k in range(3):
            b = self.paint_parts.button(k)
            vs = {o.paint[k] for o in dye}
            v = next(iter(vs)) if len(vs) == 1 else None
            b.setIcon(swatch_icon(v, 12) if v else QIcon())
        notes = []
        if len(vals) > 1:
            notes.append('Mixed colours.')
        elif cur and cur not in pi.PAINT_COLORS:
            notes.append(f'Has {pi.paint_label(cur)}; pick a colour to replace it.')
        if len(dye) < len(sel):
            notes.append(f'Applies to {len(dye)} of {len(sel)}: the others cannot be dyed.')
        self.paint_note.setText(' '.join(notes))

    def set_paint_part(self, k):
        self.paint_part = k
        self.update_inspector()

    def paint_selection(self, value):
        isl = self.isl()
        if not isl:
            return
        dye = [h for h in self.selection if h in isl.by_handle and pi.dyeable(isl.by_handle[h].item)
               and self.paint_part < (pi.paint_parts(isl.by_handle[h].item) or 3)]    # only items with that part
        if not dye:
            return
        try:
            n = isl.set_paint(dye, self.paint_part, value)
        except pi.EditError as ex:
            return self.fail(ex)
        if not n:
            return
        what = isl.by_handle[dye[0]].name if len(dye) == 1 else f'{n} objects'
        part = ('', ' (part 2)', ' (part 3)')[self.paint_part]
        self.commit(f'Painted {what} {pi.paint_label(value)}{part}' if value else f'Removed the paint{part} from {what}')

    # ---------- residents' homes ----------
    def habitats_by_area(self):
        out = {}
        for a, isl in (self.app.save.islands.items() if self.app.save else ()):
            out[a] = {h.uid: h for h in isl.habitats}
        return out

    def habitat_at(self, wx, wz):
        isl = self.isl()
        if not isl:
            return None
        return next((h for h in isl.habitats if h.min[0] <= wx <= h.max[0] and h.min[2] <= wz <= h.max[2]), None)

    def start_home_drag(self, index, pos):
        self.home_drag = {'index': index, 'from': QPointF(pos), 'pos': QPointF(pos), 'target': None, 'why': None}
        self.view.viewport().setCursor(Qt.ClosedHandCursor)

    def drag_home(self, sp):
        hd = self.home_drag
        if not hd or not self.view_data:
            return
        hd['pos'] = QPointF(sp)
        wx, wz = self.world(sp)
        h = self.habitat_at(wx, wz)
        name = ps.name_of(ps.VILLAGER_NAMES, hd['index'], 'Resident')
        hd['target'], hd['why'], hd['swap'] = h, None, None
        if h is None:
            hd['text'] = f'Drop {name} on a habitat'
            hd['why'] = 'none'
        elif h.home == (0, 0, 0):
            hd['why'] = 'incomplete'
            hd['text'] = 'Not complete: nobody can live here'
        else:
            occ = px.occupant(self.c, self.area, h.uid)
            if occ == hd['index']:
                hd['why'] = 'same'
                hd['text'] = f'{name} already lives here'
            elif occ is not None:
                hd['swap'] = occ
                hd['text'] = f'Swap homes with {ps.name_of(ps.VILLAGER_NAMES, occ, "them")}'
            else:
                hd['text'] = f'Move {name} into the {h.name}'
        self.overlay.update()

    def drop_home(self, sp):
        self.drag_home(sp)
        hd, self.home_drag = self.home_drag, None
        self.view.viewport().setCursor(self.cursor_for_tool())
        self.overlay.update()
        if hd and hd.get('target') is not None and not hd.get('why'):
            self.move_resident(hd['index'], hd['target'])

    def move_resident(self, index, h):
        name = ps.name_of(ps.VILLAGER_NAMES, index, 'Resident')
        swapped = []

        def run():
            swapped.append(px.move_resident(self.c, index, self.area, h, self.habitats_by_area()))
        if self.app.do(f'Moved {name} into the {h.name}', run) and swapped and swapped[0] is not None:
            self.app.toast(f'{name} and {ps.name_of(ps.VILLAGER_NAMES, swapped[0], "the other resident")} swapped '
                           'homes (experimental: check them in game)', 'info')
        self.update_markers()
        self.update_side()
        self.update_inspector()

    def habitat_menu(self):
        h, c = getattr(self, '_menu_habitat', None) or self.sel_habitat, self.c
        if not h or not c:
            return
        m = QMenu(self)
        here = px.occupant(c, self.area, h.uid)
        groups = {'none': [], 'here': [], 'other': []}
        for i in c.villagers():
            t, uid, a = px.home_of(c, i)
            if i == here or t not in (px.HOME_NONE, px.HOME_HABITAT):
                continue
            key = 'none' if t == px.HOME_NONE or not uid else 'here' if a == self.area else 'other'
            groups[key].append((ps.name_of(ps.VILLAGER_NAMES, i, 'Resident'), i, a))
        mine = self.habitats_by_area().get(self.area, {})
        for key, title in (('none', 'Without a habitat'), ('here', 'Living on this island'),
                           ('other', 'Living on other islands')):
            rows = sorted(groups[key])
            if not rows:
                continue
            m.addSection(title)
            for name, i, a in rows:
                extra = ''
                if key == 'here':
                    hh = mine.get(px.home_of(c, i)[1])
                    extra = f'  ·  {hh.name}' if hh else ''
                elif key == 'other':
                    extra = f'  ·  {ps.name_of(ps.AREA_NAMES, a, "another island")}'
                act = m.addAction(QIcon(self.app.assets.villager(i, 22, circle=True)), f'{name}{extra}')
                act.triggered.connect(lambda _=False, i=i: self.move_resident(i, h))
        if m.isEmpty():
            return self.app.toast('No other residents to move here.', 'info')
        m.exec(QCursor.pos())

    # ---------- interaction ----------
    def world(self, sp):
        v = self.view_data
        return math.floor(sp.x()) + v.isl.x0, math.floor(sp.y()) + v.isl.z0

    def hit2d(self, sp):
        """The 2D map's hit for a scene point: the column under it and the world point (no height)."""
        v = self.view_data
        if not v:
            return None
        X0, Z0 = v.isl.x0, v.isl.z0
        return m3.Hit(math.floor(sp.x()) + X0, math.floor(sp.y()) + Z0, (sp.x() + X0, sp.y() + Z0))

    def obj_at(self, hit):
        """The object a hit is on: the one the 3D ray met, or on the 2D map the top one in its column."""
        if hit.y is not None:
            return hit.obj
        return self.view_data.isl.object_at(hit.x, hit.z)

    @staticmethod
    def cell_on(hit, y):
        """Column under the pointer at height y: in 3D where its ray crosses that height, on the 2D map the hit's."""
        p = hit.on_plane(y)
        return (math.floor(p[0]), math.floor(p[1])) if p else (hit.x, hit.z)

    @staticmethod
    def place_spot(hit):
        """(x, z, top) where the place tool puts an object: the column, and in 3D the empty cell in front of the face
        the pointer is on (the object is set down from there); top is None on the 2D map (on the ground)."""
        if hit.y is None:
            return hit.x, hit.z, None
        x, y, z = hit.target()
        return x, z, y

    def stand_y(self, var, x, z, d, top=None):
        """Height an object anchored at (x, z) would stand at: on the 2D map one above the highest ground under its
        footprint; in 3D on the highest block under its footprint at or below `top`, so it can go into caves, under
        roofs and onto platforms. None if there is no ground."""
        isl = self.isl()
        if top is None:
            return isl.ground_y(var, x, z, d)
        _, w, h, dp = pi.part_size(var)
        best = None
        get, cls = isl.get_cell, isl.cls_table
        for u in range(w):
            for v in range(dp):
                cx, cz = pi.local_to_world(x, z, d, u, v)
                for y in range(min(top, 127), 0, -1):
                    c = get(cx, y - 1, cz)
                    if c is None:
                        break
                    if cls[c & pi.ID_MASK] == pi.C_SOLID:
                        best = y if best is None else max(best, y)
                        break
        return best

    def press(self, hit, e):
        v = self.view_data
        if not v or hit is None:
            return False
        isl = v.isl
        wx, wz = hit.x, hit.z
        in3d = hit.y is not None
        btn = e.button()
        mods = e.modifiers()
        if self.pick_cut and btn == Qt.LeftButton:
            self.pick_cut = False
            top = (hit.obj.y if hit.obj else hit.y) if in3d else isl.top_at(wx, wz)
            self.update_hint()
            self.set_cursor()
            if top is None or top < 3:
                self.app.toast('Nothing to look under there.', 'info')
                return True
            self.set_view('below' if self.view_mode == 'all' else self.view_mode, top - 1)
            self.app.toast(f'Showing everything below Y {top}', 'info')
            return True
        if self.tool == 'select':
            d = self.drag
            if d and d.get('carry'):
                # carrying (Grab, Copy): left click puts it down, right click puts it back
                if btn == Qt.LeftButton:
                    self.drop_carry()
                elif btn == Qt.RightButton:
                    self.cancel_carry()
                return True
            if btn == Qt.RightButton:
                o = self.obj_at(hit) if self.opts['objects'] else None
                if o:
                    self.object_menu(o, hit)
                    return True
                return False
            if btn != Qt.LeftButton:
                return False
            if mods & Qt.ShiftModifier:
                # corners in world coordinates; in 3D the box follows the height it was started at
                self.drag = dict(kind='box', a=hit.pt, b=hit.pt, add=bool(mods & Qt.ControlModifier),
                                 plane=hit.p[1] if hit.p else None)
                return True
            o = self.obj_at(hit) if self.opts['objects'] else None
            if o:
                if mods & Qt.ControlModifier:
                    if o.handle in self.selection:
                        self.selection.remove(o.handle)
                    else:
                        self.selection.append(o.handle)
                elif o.handle not in self.selection:
                    self.selection = [o.handle]
                    self.sel_box = None
                self.sel_habitat = None
                if o.handle in self.selection:
                    # in 3D the drag slides along the height the object stands at
                    self.drag = dict(kind='move', start=self.cell_on(hit, o.y), dx=0, dz=0, grab=o.handle, bad=None,
                                     moved=False, plane=o.y if in3d else None)
                self.update_inspector()
                self.overlay.update()
                self.habitats_item.update()
                return True
            # empty ground: habitat, or clear the selection and pan
            hab = None
            if self.opts['habitats']:
                hab = next((h for h in isl.habitats if h.min[0] <= wx <= h.max[0] and h.min[2] <= wz <= h.max[2]), None)
            changed = bool(self.selection) or hab is not self.sel_habitat or self.sel_box is not None
            if not mods & Qt.ControlModifier:
                self.selection = []
                self.sel_box = None
            self.sel_habitat = hab
            if changed:
                self.update_inspector()
                self.overlay.update()
                self.habitats_item.update()
            return False
        if self.tool == 'pick':
            if btn != Qt.LeftButton:
                return False
            o = self.obj_at(hit)
            if o:
                self.place_var, self.place_dir = o.var, o.dir
                self._place_filled = False
                self.set_tool('place')
                self.place_info.setText(f'{o.name}  ·  turned {ROT_NAMES[o.dir]}')
                return True
            col = isl.column(wx, wz)
            # in 3D the block clicked (a wall too), on the 2D map the ground of the column; its paint comes along
            bid = hit.bid if in3d else col[3] if col else None
            if bid is not None and pi.block_kind(bid) in (pi.K_TERRAIN, pi.K_BUILD):
                cy = hit.y if in3d else col[2]
                cell = isl.get_cell(hit.x if in3d else wx, cy, hit.z if in3d else wz) if cy is not None else None
                self.paint_block = bid & pi.ID_MASK
                self._blocks_filled = False
                if self.repaint:
                    self.set_repaint(False)          # a picked block is one to build with
                self.set_block_color(pi.cell_paint(cell))
                self.set_tool('paint')
                return True
            return True
        if self.tool == 'habitat':
            if btn == Qt.RightButton:
                self.set_tool('select')
                return True
            if btn == Qt.LeftButton:
                if not self.recipe:
                    self.app.toast('Pick a habitat from the list first.', 'info')
                else:
                    self.stamp_here(wx, wz)
                    self.stamp_ghost = self.stamp_parts(wx, wz)
                    self.overlay.update()
                return True
            return False
        if self.tool == 'place':
            if btn == Qt.RightButton:
                self.set_tool('select')
                return True
            if btn != Qt.LeftButton or self.place_var is None:
                return btn == Qt.LeftButton
            self.drag = dict(kind='place', done=set(), count=0)
            self.place_here(*self.place_spot(hit))
            return True
        if self.tool == 'stamp':
            if btn == Qt.RightButton:
                self.set_tool('select')
                return True
            if btn == Qt.LeftButton:
                if not self.paste_bp:
                    self.app.toast('Pick a blueprint first, or copy something with Ctrl+C.', 'info')
                else:
                    self.paste_here(wx, wz)
                return True
            return False
        if self.tool in ('paint', 'height'):
            if btn not in (Qt.LeftButton, Qt.RightButton):
                return False
            # blocks at one height (2D: the one-layer view; 3D: Put / Remove blocks), or the ground of each column
            repaint = self.repainting()
            layer = self.tool == 'paint' and (in3d or self.view_mode == 'layer' if repaint else
                                              self.op3d != 'paint' if in3d else self.view_mode == 'layer')
            if self.tool == 'paint' and btn != Qt.LeftButton and not layer and not repaint:
                return False
            color = self.block_color if btn == Qt.LeftButton else 0
            if repaint:
                # Repaint only: the colour picked (left) or the block's own colour back (right), nothing else changes
                mode = 'recolor'
            elif self.tool == 'paint':
                chip = self.op3d == 'erase' if in3d else self.layer_erase_mode()
                mode = ('erase' if (btn == Qt.RightButton) != chip else 'put') if layer else 'paint'
            else:
                mode = self.height_mode
                if btn == Qt.RightButton:
                    if mode == 'flatten':
                        col = isl.column(wx, wz)
                        if col:
                            self.flat_spin.setValue(col[2])
                            self.app.toast(f'Flatten height set to Y {col[2]}', 'info')
                        return True
                    mode = 'lower' if mode == 'raise' else 'raise'
            # 3D: a new block goes in front of the face clicked, a removal takes the block clicked; the rest of the
            # stroke keeps to that height (y), along a flat plane at its bottom (put) or its top (remove)
            y = plane = None
            if in3d and layer and mode == 'recolor':
                if hit.y is None:
                    return True
                y, plane = hit.y, hit.y + 1          # the block clicked, a wall too
            elif in3d and layer:
                if mode == 'put':
                    wx, y, wz = hit.target()
                    if not 1 <= y <= 127:
                        self.app.toast('Blocks go between Y 1 and Y 127.', 'err')
                        return True
                    if y > isl.cut:
                        self.app.toast(f'Y {y} is above the look-inside height: raise it first.', 'err')
                        return True
                    plane = y
                else:
                    y, plane = hit.y, hit.y + 1
            sh = self.shape()
            if sh == 'fill' and self.tool == 'paint':
                self.fill_here(wx, wz, mode, y, color)
                return True
            if sh == 'box':
                self.drag = dict(kind='rect', mode=mode, a=(wx, wz), b=(wx, wz), erase=mode == 'erase', y=y,
                                 plane=plane, color=color)
                self.overlay.update()
                return True
            line = mods & Qt.ShiftModifier and self.last_brush and self.last_brush[0] == self.area
            if line and y is not None and self.last_brush[2] is not None:
                # 3D: a Shift-click line stays at the height of the point it starts from, so a row stays level
                y = self.last_brush[2]
                plane = y if mode == 'put' else y + 1
            self.drag = dict(kind='brush', mode=mode, done=set(), count=0, y=y, plane=plane, color=color)
            if line:
                for cx, cz in self.line_cells(self.last_brush[1], (wx, wz)):
                    self.brush_apply(cx, cz)
            else:
                self.brush_apply(wx, wz)
            self.last_brush = (self.area, (wx, wz), y)
            return True
        return False

    def hover_none(self):
        """The pointer is over nothing (3D: the sky, or it left the view): forget what was under it."""
        if (self.brush_at, self.ghost, self.hover_obj, self.hover_cell, self.stamp_ghost) != (None,) * 5:
            self.brush_at, self.brush_y, self.ghost, self.hover_obj, self.hover_cell = None, None, None, None, None
            self.stamp_ghost = None
            self.overlay and self.overlay.update()
        self.i_pos.setText('Hover the island')
        self.i_obj.setText('')

    def move(self, hit, e=None):
        v = self.view_data
        if not v:
            return
        self.last_hit = hit
        if hit is None:
            return self.hover_none()
        isl = v.isl
        wx, wz = hit.x, hit.z
        self.hover_info(wx, wz, hit)
        if self.pick_cut:
            self.overlay_changed()          # 3D: the height a click would hide from
        d = self.drag
        if self.tool == 'habitat':
            self.brush_at = (wx, wz)
            if self.recipe:
                self.stamp_ghost = self.stamp_parts(wx, wz)
                self.overlay.update()
            return
        if self.tool == 'stamp':
            if (wx, wz) != self.brush_at:
                self.brush_at = (wx, wz)
                self.replan()
            return
        if self.tool in ('paint', 'height'):
            # the height the brush works at: a stroke's own, or in 3D the cell a click would put or remove
            by = d.get('y') if d else None
            if hit.y is not None and not d and self.repainting():
                by = hit.y
            elif hit.y is not None and not d and self.tool == 'paint' and self.op3d != 'paint':
                if self.op3d == 'put':
                    wx, by, wz = hit.target()
                else:
                    by = hit.y
            moved = (wx, wz) != self.brush_at or by != self.brush_y
            self.brush_at, self.brush_y = (wx, wz), by
            if d and d['kind'] == 'brush':
                # fill in the cells between two mouse events, so a quick stroke leaves no gaps
                prev = self.last_brush[1] if self.last_brush and self.last_brush[0] == self.area else (wx, wz)
                for cx, cz in self.line_cells(prev, (wx, wz))[1:] or [(wx, wz)]:
                    self.brush_apply(cx, cz)
                self.last_brush = (self.area, (wx, wz), d.get('y'))
            elif d and d['kind'] == 'rect':
                d['b'] = (wx, wz)
            elif moved and self.tool == 'paint' and self.shape() == 'fill':
                fp = self.fill_preview
                if not (fp and (wx, wz) in fp['set'] and fp['key'] == self.fill_key()):
                    self.fill_timer.start()
            self.overlay.update()
            return
        if self.tool == 'place':
            if self.place_var is not None:
                x, z, top = self.place_spot(hit)
                y = self.stand_y(self.place_var, x, z, self.place_dir, top)
                ok = y is not None and isl.blocked(self.place_var, x, y, z, self.place_dir) is None
                self.ghost = (self.place_var, x, y or 0, z, self.place_dir, ok)
                if d and d['kind'] == 'place':
                    self.place_here(x, z, top)
                self.overlay.update()
            return
        if d and d['kind'] == 'box':
            d['b'] = hit.pt
            self.overlay.update()
            return
        if d and d['kind'] == 'move':
            dx, dz = wx - d['start'][0], wz - d['start'][1]
            if (dx, dz) != (d['dx'], d['dz']):
                d['dx'], d['dz'], d['moved'] = dx, dz, True
                d['bad'] = self.check_move(dx, dz, follow=True, copy=d.get('carry') == 'copy')
                self.overlay.update()
            return
        if self.tool in ('select', 'pick'):
            o = self.obj_at(hit) if self.opts['objects'] else None
            h = o.handle if o else None
            cell = (hit.x, hit.y, hit.z) if hit.y is not None and o is None else None    # 3D: the block under it
            if h != self.hover_obj or cell != self.hover_cell:
                self.hover_obj, self.hover_cell = h, cell
                self.overlay.update()

    def release(self, hit, e=None):
        d = self.drag
        if d and d.get('carry'):
            return          # carrying (Grab, Copy): only a click puts it down
        self.drag = None
        v = self.view_data
        if not d or not v:
            return
        isl = v.isl
        if d['kind'] == 'box':
            (ax, az), (bx, bz) = d['a'], d['b']
            x0, x1 = sorted((ax, bx))
            z0, z1 = sorted((az, bz))
            hits = [o.handle for o in isl.objects_in(x0, z0, x1, z1) if o.y <= isl.cut]
            self.selection = list(dict.fromkeys((self.selection if d['add'] else []) + hits))
            box = (math.floor(x0), math.floor(z0), math.floor(x1), math.floor(z1))
            if box[2] - box[0] >= 1 or box[3] - box[1] >= 1:
                if d['add'] and self.sel_box:
                    o = self.sel_box
                    box = (min(o[0], box[0]), min(o[1], box[1]), max(o[2], box[2]), max(o[3], box[3]))
                self.sel_box = box
                self._sel_cells = None
            self.sel_habitat = None
            self.update_inspector()
            self.overlay.update()
        elif d['kind'] == 'rect':
            (ax, az), (bx, bz) = d['a'], d['b']
            x0, x1 = sorted((ax, bx))
            z0, z1 = sorted((az, bz))
            cells = [(x, z) for z in range(z0, z1 + 1) for x in range(x0, x1 + 1)]
            if len(cells) > pi.FILL_LIMIT:
                self.overlay.update()
                return self.app.toast(f'That box is too big (over {pi.FILL_LIMIT:,} blocks).', 'err')
            self.drag = dict(kind='brush', mode=d['mode'], done=set(), count=0, y=d.get('y'), color=d.get('color', 0))
            self.set_busy(True)
            try:
                self.apply_cells(cells)
            finally:
                self.set_busy(False)
            dd, self.drag = self.drag, None
            if dd and dd['count']:
                self.commit(self.stroke_label(dd['mode'], dd['count'], dd.get('y'), dd.get('color')))
            self.overlay.update()
        elif d['kind'] == 'move':
            if d['moved'] and (d['dx'] or d['dz']):
                if d['bad']:
                    self.app.toast(f'Not moved: {d["bad"]}', 'err')
                else:
                    # the drag is over (self.drag is None): say which object it held, so the move follows the
                    # ground under it as the preview did
                    self.do_move(d['dx'], d['dz'], follow=True, label='Moved', grab=d['grab'])
            self.overlay.update()
        elif d['kind'] == 'place':
            if d['count']:
                name = ps.item_name(pi.part_size(self.place_var)[0])
                self.commit(f'Placed {d["count"]} × {name}' if d['count'] > 1 else f'Placed {name}')
        elif d['kind'] == 'brush':
            if d['count']:
                self.commit(self.stroke_label(d['mode'], d['count'], d.get('y'), d.get('color')))

    def key(self, e):
        k = e.key()
        mods = e.modifiers()
        if mods & Qt.ControlModifier and k in (Qt.Key_C, Qt.Key_X, Qt.Key_V):
            if k == Qt.Key_V:
                self.paste_clip()
            elif self.tool == 'select':
                self.copy_selection(cut=k == Qt.Key_X)
            return True
        if not mods & (Qt.ControlModifier | Qt.AltModifier):
            if k == Qt.Key_L:
                self.toggle_layer()
                return True
            if k == Qt.Key_3:
                self.toggle_3d(True)
                return True
            for key, _, sc in TOOLS:
                if k == ord(sc) and not (self.tool == 'select' and self.selection and sc in 'R'):
                    self.set_tool(key)
                    return True
        if k == Qt.Key_Escape and self.drag and self.drag.get('carry'):
            self.cancel_carry()
            return True
        if k == Qt.Key_Escape and self.pick_cut:
            self.pick_cut = False
            self.update_hint()
            self.set_cursor()
            self.overlay and self.overlay.update()
            return True
        if self.tool == 'stamp':
            if k == Qt.Key_R:
                self.paste_rot = (self.paste_rot + (3 if mods & Qt.ShiftModifier else 1)) % 4
                self.replan()
                return True
            if k in (Qt.Key_PageUp, Qt.Key_PageDown):
                self.paste_lift += 1 if k == Qt.Key_PageUp else -1
                self.replan()
                return True
        elif k in (Qt.Key_PageUp, Qt.Key_PageDown) and self.view_mode != 'all' \
                and not (self.tool == 'select' and self.selection):
            self.step_layer(1 if k == Qt.Key_PageUp else -1)
            return True
        if self.tool == 'habitat' and k == Qt.Key_R:
            self.stamp_rot = (self.stamp_rot + 1) % 4
            if self.brush_at or self.stamp_ghost:
                if self.mode3d:
                    hit = self.last_hit
                    self.stamp_ghost = self.stamp_parts(hit.x, hit.z) if hit else None
                else:
                    c = self.view.mapToScene(self.view.mapFromGlobal(QCursor.pos()))
                    wx, wz = self.world(c)
                    self.stamp_ghost = self.stamp_parts(wx, wz)
                self.overlay.update()
            return True
        if k == Qt.Key_Escape:
            if self.drag and self.drag.get('kind') == 'rect':
                self.drag = None
                self.overlay.update()
            elif self.tool != 'select':
                self.set_tool('select')
            else:
                self.selection, self.sel_habitat, self.sel_box = [], None, None
                self.update_inspector()
                self.overlay.update()
                self.habitats_item and self.habitats_item.update()
            return True
        if k in (Qt.Key_BracketLeft, Qt.Key_BracketRight):
            step = 1 if k == Qt.Key_BracketRight else -1
            if self.tool == 'height':
                self.hbrush_slider.setValue(self.height_brush + step)
            else:
                self.brush_slider.setValue(self.brush + step)
            return True
        if self.tool == 'place' and k == Qt.Key_R:
            self.place_dir = (self.place_dir + 1) % 4
            if self.mode3d:
                if self.last_hit is not None and not self.drag:
                    self.move(self.last_hit)        # the ghost again, turned, from the same spot
            elif self.ghost:
                var, x, y, z, _, _ = self.ghost
                isl = self.view_data.isl
                y = isl.ground_y(var, x, z, self.place_dir) or 0
                self.ghost = (var, x, y, z, self.place_dir, isl.blocked(var, x, y, z, self.place_dir) is None)
                self.overlay.update()
            if self.place_var is not None:
                self.place_info.setText(f'{ps.item_name(pi.part_size(self.place_var)[0])}  ·  turned {ROT_NAMES[self.place_dir]}')
            return True
        if self.tool == 'select' and self.selection:
            if k == Qt.Key_Delete or k == Qt.Key_Backspace:
                self.sel_action('delete')
            elif k == Qt.Key_R:
                self.sel_action('rotate')
            elif k == Qt.Key_G:
                self.sel_action('ground')
            elif k == Qt.Key_D and mods & Qt.ControlModifier:
                self.sel_action('dup')
            elif k == Qt.Key_PageUp:
                self.sel_action('up')
            elif k == Qt.Key_PageDown:
                self.sel_action('down')
            elif k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
                dx = {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(k, 0)
                dz = {Qt.Key_Up: -1, Qt.Key_Down: 1}.get(k, 0)
                why = self.check_move(dx, dz)
                if why:
                    self.app.toast(f'Not moved: {why}', 'err')
                else:
                    self.do_move(dx, dz, label='Nudged')
            else:
                return False
            return True
        return False

    # ---------- edits ----------
    def isl(self):
        return self.view_data.isl if self.view_data else None

    def commit(self, label):
        isl = self.isl()
        if isl and isl.commit(label):
            self.app.save.islands[self.area] = isl
            self.app.save.note_commit(self.area)
            self.app.toast(label, 'info')
            self.after_edit()
            self.app.update_chrome()

    def fail(self, ex):
        isl = self.isl()
        if isl:
            isl.rollback()
        self.app.toast(str(ex), 'err')
        self.after_edit()

    def after_edit(self):
        """Redraw what the last edits changed."""
        v = self.view_data
        if not v:
            return
        isl = v.isl
        cols = isl.take_dirty()
        self.cols_changed(cols, v.objects_seen != isl.objects_version)
        if self.mode3d and self.view3d:
            QTimer.singleShot(0, self.view3d.rehover)       # what is under the pointer may have changed
        if v.objects_seen != isl.objects_version:
            v.objects_seen = isl.objects_version
            from gui.maprender import render_objects
            v.objects = render_objects(isl, self.view_y if self.view_mode == 'layer' else None)
            v.objects_pm = QPixmap.fromImage(pil_to_qimage(v.objects))
            v.refresh_top()
            self.objects_item.update()
            self.update_side()
        self.selection = [h for h in self.selection if h in isl.by_handle]
        self.update_inspector()
        self.terrain.update()
        self.overlay.update()
        self.minimap.update()

    def cols_changed(self, cols, objects=False):
        """Blocks changed in these columns (and the objects, if objects): redraw the 2D map there and tell the 3D
        view, which meshes them again (now, or when it is next shown)."""
        if cols:
            self.redraw_columns(cols)
        if self.view3d and (cols or objects):
            self.view3d.edited(cols, objects)

    def redraw_columns(self, cols):
        """Redraw the map where columns changed: one box per area of the file (the areas lie far apart)."""
        v = self.view_data
        isl = v.isl
        from gui.maprender import render_heights, render_layer_mask, render_region, zone_regions
        groups = {}
        regions = zone_regions(isl)
        for x, z in cols:
            px_, pz = x - isl.x0, z - isl.z0
            k = next((i for i, (a, b, c, d) in enumerate(regions) if a <= px_ < c and b <= pz < d), -1)
            g = groups.get(k)
            if g is None:
                groups[k] = [px_, pz, px_, pz]
            else:
                g[0], g[1], g[2], g[3] = min(g[0], px_), min(g[1], pz), max(g[2], px_), max(g[3], pz)
        layer = self.view_mode == 'layer' and getattr(v, 'layer_pm', None) is not None and v.layer_y == isl.cut
        keys = set()
        for gx0, gz0, gx1, gz1 in groups.values():
            x0, x1 = max(0, gx0 - 2), min(isl.width, gx1 + 3)
            z0, z1 = max(0, gz0 - 2), min(isl.height, gz1 + 3)
            img = pil_to_qimage(render_region(isl, x0, z0, x1, z1))
            p = QPainter(v.base_pm)
            p.setCompositionMode(QPainter.CompositionMode_Source)
            p.drawImage(x0, z0, img)
            p.end()
            keys |= {(tx, tz) for tx in range((x0 - 1) // 32, (x1 + 1) // 32 + 1)
                     for tz in range((z0 - 1) // 32, (z1 + 1) // 32 + 1)}
            if layer:
                lp = QPainter(v.layer_pm)
                lp.setCompositionMode(QPainter.CompositionMode_Source)
                lp.drawImage(x0, z0, pil_to_qimage(render_layer_mask(isl, v.layer_y, x0, z0, x1, z1)))
                lp.end()
            if getattr(v, '_heights', None) is not None:
                hp = QPainter(v._heights)
                hp.setCompositionMode(QPainter.CompositionMode_Source)
                hp.drawImage(x0, z0, pil_to_qimage(render_heights(isl, x0, z0, x1, z1)))
                hp.end()
        self.terrain.drop_tiles(keys)
        v._contour = None

    def brush_apply(self, wx, wz):
        d = self.drag
        if not d:
            return
        cells = [c for c in self.brush_cells(wx, wz) if c not in d['done']]
        if cells:
            self.apply_cells(cells)

    def apply_cells(self, cells):
        """Run the current stroke's operation on some columns (paint, put or remove at the layer, raise, lower,
        flatten) and redraw them."""
        d = self.drag
        isl = self.isl()
        d['done'].update(cells)
        m = d['mode']
        color = d.get('color', 0)
        y = d.get('y')              # the stroke's height (3D), else the one-layer view's
        top = y is None and (self.mode3d or self.view_mode != 'layer')
        if y is None:
            y = self.view_y
        try:
            if m == 'paint':
                n = isl.paint(cells, self.paint_block, color)
            elif m == 'recolor':
                n = isl.recolor(cells, color, None if top else y)
            elif m == 'put':
                n = isl.put_blocks(cells, y, self.paint_block, color)
            elif m == 'erase':
                n = isl.remove_blocks(cells, y)
            elif m == 'raise':
                n = isl.raise_ground(cells, None)
            elif m == 'lower':
                n = isl.lower_ground(cells)
            else:
                n = isl.level_ground(cells, self.flatten_y, None)
        except pi.EditError as ex:
            self.drag = None
            return self.fail(ex)
        d['count'] += n
        if n:
            cols = isl.take_dirty()
            if cols:
                self.cols_changed(cols)
                self.terrain.update()

    def stroke_label(self, mode, n, y=None, color=None):
        bn = self.block_label(color or 0)
        s = 's' if n != 1 else ''
        y = self.view_y if y is None else y
        if mode == 'recolor':
            return f'Repainted {n:,} block{s} ' + (pi.PAINT_COLORS[color][0] if color in pi.PAINT_COLORS
                                                   else 'back to their own colour')
        return {'paint': f'Painted {n:,} block{s} of {bn}',
                'put': f'Put {n:,} block{s} of {bn} at Y {y}',
                'erase': f'Removed {n:,} block{s} at Y {y}',
                'raise': f'Raised the ground ({n:,} block{s})', 'lower': f'Lowered the ground ({n:,} block{s})',
                'flatten': f'Flattened the ground to Y {self.flatten_y} ({n:,} block{s})'}[mode]

    # ---------- bucket fill ----------
    def fill_key(self):
        ly = self.fill_layer_y()
        return (self.area, ly is not None, ly, self.fill_same_height, self.view_data.isl.cut if self.view_data else None)

    def fill_layer_y(self):
        """Height a bucket fill works at: the one-layer view's (2D), the cell a click would put or remove (3D), or
        None for the ground of each column."""
        if self.mode3d:
            return self.brush_y if self.tool == 'paint' and (self.op3d != 'paint' or self.repaint) else None
        return self.view_y if self.view_mode == 'layer' else None

    def fill_area(self, wx, wz, ly=False):
        """(columns, complete) a bucket fill from (wx, wz) would change, at height ly (None: the ground; left out:
        fill_layer_y)."""
        isl = self.isl()
        if ly is False:
            ly = self.fill_layer_y()
        if ly is not None:
            return isl.fill_layer(wx, ly, wz)
        return isl.fill_surface(wx, wz, self.fill_same_height)

    def update_fill_preview(self):
        """Compute what a bucket fill under the cursor would change, as a tinted image for the overlay."""
        if self.tool != 'paint' or self.shape() != 'fill' or not self.brush_at or not self.view_data:
            return
        wx, wz = self.brush_at
        cells, complete = self.fill_area(wx, wz)
        if not cells:
            self.fill_preview = None
            self.overlay.update()
            return
        xs = [c[0] for c in cells]
        zs = [c[1] for c in cells]
        x0, z0 = min(xs), min(zs)
        w, h = max(xs) - x0 + 1, max(zs) - z0 + 1
        buf = bytearray(w * h * 4)
        col = QColor(T.P['danger'] if not complete or self.erasing() else T.P['accent'])
        px_ = bytes((col.blue(), col.green(), col.red(), 255))
        for x, z in cells:
            o = ((z - z0) * w + (x - x0)) * 4
            buf[o:o + 4] = px_
        img = QImage(bytes(buf), w, h, w * 4, QImage.Format_ARGB32).copy()
        self.fill_preview = dict(key=self.fill_key(), cells=cells, set=set(cells), complete=complete, img=img,
                                 origin=(x0, z0))
        self.overlay.update()

    def fill_here(self, wx, wz, mode, y=None, color=0):
        """Bucket fill from (wx, wz): at height y (3D), else as fill_layer_y says; color: paint of the blocks put
        (or the colour Repaint gives)."""
        ly = y if y is not None else self.fill_layer_y()
        cells, complete = self.fill_area(wx, wz, ly)
        if not cells:
            return
        if not complete:
            lim = pi.LAYER_FILL_LIMIT if ly is not None else pi.FILL_LIMIT
            return self.app.toast(f'Too big to fill (over {lim:,} blocks). Close it in, or use the box.', 'err')
        self.drag = dict(kind='brush', mode=mode, done=set(), count=0, y=ly, color=color)
        self.set_busy(True)
        try:
            self.apply_cells(cells)
        finally:
            self.set_busy(False)
        d, self.drag = self.drag, None
        if d and d['count']:
            self.commit(self.stroke_label(d['mode'], d['count'], ly, color).replace('Painted', 'Filled', 1))
        else:
            self.app.toast('Nothing to change there.', 'info')
        self.fill_preview = None
        self.fill_timer.start()

    # ---------- copy, paste and blueprints ----------
    def capture_selection(self, name=''):
        isl = self.isl()
        box = self.sel_box if self.sel_box and self.sel_blocks.isChecked() else None
        handles = list(self.selection)
        if self.sel_box and not self.sel_blocks.isChecked() and not handles:
            raise pi.EditError('No objects in the box. Tick "Also copy walls, floors and paths" for blocks.')
        return pbp.capture(isl, handles, box=box, blocks=box is not None, name=name)

    def copy_selection(self, cut=False):
        if not self.view_data or not (self.selection or self.sel_box):
            return self.app.toast('Select objects, or Shift-drag a box around a build, first.', 'info')
        try:
            bp = self.capture_selection()
        except pi.EditError as ex:
            return self.app.toast(str(ex), 'err')
        self.clip = bp
        self._paste_img = None
        if cut and self.selection:
            self.sel_action('delete', label=f'Cut {bp.describe()}')
        self.app.toast(f'{"Cut" if cut else "Copied"}: {bp.describe()}. Ctrl+V to paste, on any island.', 'info')

    def paste_clip(self):
        if not self.clip:
            return self.app.toast('Nothing copied yet: select something and press Ctrl+C.', 'info')
        self.paste_bp, self.paste_rot, self.paste_lift, self._paste_img = self.clip, 0, 0, None
        self.set_tool('stamp')
        self.replan()

    def save_blueprint(self):
        if not self.view_data or not (self.selection or self.sel_box):
            return self.app.toast('Select objects, or Shift-drag a box around a build, first.', 'info')
        try:
            bp = self.capture_selection()
        except pi.EditError as ex:
            return self.app.toast(str(ex), 'err')
        name, ok = QInputDialog.getText(self, 'Save blueprint', f'Name for this blueprint ({bp.describe()}):',
                                        text=bp.name)
        if not ok or not name.strip():
            return
        bp.name = name.strip()
        try:
            path = pbp.save_new(bp)
        except OSError as ex:
            return self.app.toast(f'Cannot save the blueprint: {ex}', 'err')
        self.app.toast(f'Blueprint saved: {bp.name}  ({os.path.basename(path)})', 'info')
        self._bp_cache = None

    def blueprints(self):
        if getattr(self, '_bp_cache', None) is None:
            self._bp_cache = pbp.list_saved()
        return self._bp_cache

    def blueprint_thumb(self, bp, size=52):
        """Top view of a blueprint on blueprint-blue paper: its highest blocks, then its objects, with a faint grid."""
        key = (id(bp), size, T.NAME)
        cache = self.__dict__.setdefault('_thumbs', {})
        if key in cache:
            return cache[key]
        from gui.maprender import look, paint_rgb
        L = look()
        r = 2.0
        pm = QPixmap(int(size * r), int(size * r))
        pm.setDevicePixelRatio(r)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#1d4f86'))
        p.drawRoundedRect(QRectF(0, 0, size, size), 9, 9)
        cell = (size - 10) / max(bp.w, bp.d)
        ox, oz = (size - bp.w * cell) / 2, (size - bp.d * cell) / 2
        p.setRenderHint(QPainter.Antialiasing, False)
        if cell >= 3:
            p.setPen(QPen(QColor(255, 255, 255, 34), 0))
            for i in range(bp.w + 1):
                p.drawLine(QPointF(ox + i * cell, oz), QPointF(ox + i * cell, oz + bp.d * cell))
            for j in range(bp.d + 1):
                p.drawLine(QPointF(ox, oz + j * cell), QPointF(ox + bp.w * cell, oz + j * cell))
        p.setPen(Qt.NoPen)
        top = {}
        for x, y, z, c in bp.blocks:
            if (x, z) not in top or y > top[(x, z)][0]:
                top[(x, z)] = (y, c)
        for (x, z), (y, c) in top.items():
            p.setBrush(QColor(*L.color(c & pi.ID_MASK)))
            p.drawRect(QRectF(ox + x * cell, oz + z * cell, cell, cell))
        p.setRenderHint(QPainter.Antialiasing)
        edge = QPen(QColor(255, 255, 255, 200), 0.8)
        for o in sorted(bp.objects, key=lambda o: o['y']):
            _, w, h, dp = pi.part_size(o['var'])
            x0, z0, x1, z1 = pi.box_of(o['x'], o['z'], o['dir'], w, dp)
            c = (paint_rgb(o['extra'] & 0xFF) if pi.dyeable(o['item']) else None) or \
                (L.item_color(o['item']) if o['item'] else (176, 166, 150))
            p.setPen(edge if cell >= 2.5 else Qt.NoPen)
            p.setBrush(QColor(*c))
            p.drawRect(QRectF(ox + x0 * cell, oz + z0 * cell, (x1 - x0 + 1) * cell, (z1 - z0 + 1) * cell))
        p.end()
        cache[key] = pm
        return pm

    def _bp_header(self, text):
        it = QListWidgetItem(text)
        it.setFlags(Qt.NoItemFlags)
        it.setFont(T.font(7.5, QFont.Bold))
        it.setForeground(QColor(T.P['muted']))
        it.setSizeHint(QSize(10, 24))
        self.bp_list.addItem(it)

    def fill_blueprints(self):
        self.bp_list.blockSignals(True)
        self.bp_list.clear()
        sel = None
        if self.clip:
            self._bp_header('COPIED  ·  CTRL+V')
            it = QListWidgetItem(QIcon(self.blueprint_thumb(self.clip)), f'{self.clip.name}\n{self.clip.describe()}')
            it.setData(Qt.UserRole, ('clip', None))
            it.setToolTip(f'Copied from {self.clip.source}  ·  Kept until you close the editor')
            self.bp_list.addItem(it)
            if self.paste_bp is self.clip:
                sel = it
        saved = self.blueprints()
        if saved:
            self._bp_header('SAVED BLUEPRINTS')
        for bp in saved:
            it = QListWidgetItem(QIcon(self.blueprint_thumb(bp)), f'{bp.name}\n{bp.describe()}')
            it.setData(Qt.UserRole, ('file', bp.path))
            it.setToolTip(f'{bp.name}\nFrom {bp.source or "?"}' + (f', {bp.created[:10]}' if bp.created else '')
                          + f'\n{os.path.basename(bp.path)}')
            self.bp_list.addItem(it)
            if self.paste_bp is not None and self.paste_bp.path == bp.path and self.paste_bp is not self.clip:
                sel = it
        if not self.clip and not saved:
            it = QListWidgetItem('No blueprints yet.\n\nTo make one: pick Select, Shift-drag a box\naround a build, '
                                 'then press Save blueprint.')
            it.setFlags(Qt.NoItemFlags)
            it.setForeground(QColor(T.P['muted']))
            self.bp_list.addItem(it)
        if sel:
            self.bp_list.setCurrentItem(sel)
        self.bp_list.blockSignals(False)
        self.update_bp_info()

    def blueprint_chosen(self, it, _=None):
        if not it or not it.data(Qt.UserRole):
            return
        kind, path = it.data(Qt.UserRole)
        bp = self.clip if kind == 'clip' else next((b for b in self.blueprints() if b.path == path), None)
        if bp is None:
            return
        self.paste_bp, self.paste_rot, self.paste_lift, self._paste_img = bp, 0, 0, None
        self.update_bp_info()
        self.update_hint()
        self.replan()

    def update_bp_info(self):
        bp = self.paste_bp
        is_file = bp is not None and bp is not self.clip and bp.path
        for k in ('rename', 'delete'):
            self.bp_btns[k].setEnabled(bool(is_file))
        if not bp:
            self.bp_info.setText('')
            return
        items = ', '.join(f'{n} × {ps.item_name(i)}' for i, n in bp.top_items())
        self.bp_info.setText(f'{bp.name}: {bp.describe()}' + (f'\n{items}' if items else '')
                             + (f'\nFrom {bp.source}' if bp.source else ''))

    def blueprint_action(self, key):
        if key == 'folder':
            self.app.open_folder(pbp.folder(), create=True)
            return
        if key == 'import':
            src, _ = QFileDialog.getOpenFileName(self, 'Import blueprint', os.path.expanduser('~'),
                                                 'Pokopia blueprint (*.json)')
            if not src:
                return
            try:
                bp = pbp.import_file(src)
            except (OSError, ValueError, KeyError, TypeError) as ex:
                return self.app.toast(f'Cannot import: {ex}', 'err')
            self._bp_cache = None
            self.fill_blueprints()
            return self.app.toast(f'Imported blueprint: {bp.name}', 'info')
        bp = self.paste_bp
        if not bp or bp is self.clip or not bp.path:
            return
        if key == 'rename':
            name, ok = QInputDialog.getText(self, 'Rename blueprint', 'New name:', text=bp.name)
            if ok and name.strip():
                bp.name = name.strip()
                try:
                    bp.save(bp.path)
                except OSError as ex:
                    return self.app.toast(f'Cannot rename: {ex}', 'err')
                self._bp_cache = None
                self.paste_bp = None
                self.fill_blueprints()
        elif key == 'delete':
            if QMessageBox.question(self, 'Delete blueprint', f'Delete the blueprint "{bp.name}"? '
                                    f'The file {os.path.basename(bp.path)} is removed and cannot be brought back.',
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
            try:
                os.remove(bp.path)
            except OSError as ex:
                return self.app.toast(f'Cannot delete: {ex}', 'err')
            self._bp_cache = None
            self.paste_bp, self.paste_plan = None, None
            self.fill_blueprints()
            self.overlay and self.overlay.update()

    def set_paste_level(self, on):
        self.paste_level = on
        self.replan()

    def replan(self):
        """Work out where the blueprint lands under the cursor (for the ghost and the next click)."""
        if self.tool != 'stamp' or not self.paste_bp or not self.brush_at or not self.view_data:
            self.paste_plan = None
        else:
            self.paste_plan = pbp.plan(self.isl(), self.paste_bp, *self.brush_at, self.paste_rot, self.paste_lift,
                                       self.paste_level, self.clear_check.isChecked())
        self.overlay and self.overlay.update()

    def paste_image(self):
        """The blueprint's blocks seen from above, turned like the paste, one pixel per block (cached)."""
        bp = self.paste_bp
        if not bp:
            return None
        key = (id(bp), self.paste_rot % 4)
        if self._paste_img and self._paste_img[0] == key:
            return self._paste_img[1]
        from gui.maprender import look
        L = look()
        w, d, _, blocks = bp.rotated(self.paste_rot)
        img = QImage(w, d, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        top = {}
        for x, y, z, c in blocks:
            if (x, z) not in top or y > top[(x, z)][0]:
                top[(x, z)] = (y, c)
        for (x, z), (y, c) in top.items():
            r, g, b = L.color(c & pi.ID_MASK)
            img.setPixel(x, z, QColor(r, g, b, 230).rgba())
        self._paste_img = (key, img)
        return img

    def paste_here(self, wx, wz):
        self.brush_at = (wx, wz)
        self.replan()
        pl = self.paste_plan
        if not pl:
            return
        if pl.problem:
            return self.app.toast(f'Cannot build here: {pl.problem}', 'err')
        isl = self.isl()
        self.set_busy(True)
        try:
            handles, nb = isl.paste(pl)
        except pi.EditError as ex:
            return self.fail(ex)
        finally:
            self.set_busy(False)
        cleared = f', cleared {len(pl.clear)} plants and stones' if pl.clear else ''
        self.commit(f'Built {self.paste_bp.name} ({len(handles)} objects, {nb} blocks{cleared})')
        self.replan()

    def place_here(self, wx, wz, top=None):
        """Place the chosen object at (wx, wz): on the ground (2D), or set down from height top (3D, stand_y)."""
        d = self.drag
        isl = self.isl()
        if (wx, wz) in d['done']:
            return
        d['done'].add((wx, wz))
        var, dr = self.place_var, self.place_dir
        y = self.stand_y(var, wx, wz, dr, top)
        if y is None or isl.blocked(var, wx, y, wz, dr):
            if d['count'] == 0 and len(d['done']) == 1:
                self.app.toast(f'Cannot place here: {isl.blocked(var, wx, y or 0, wz, dr) or "outside the island"}', 'err')
            return
        try:
            isl.add_object(var, wx, y, wz, dr)
        except pi.EditError as ex:
            return self.app.toast(str(ex), 'err')
        d['count'] += 1
        self.after_edit_light()

    def after_edit_light(self):
        """Cheap redraw during a stroke (objects image rebuilt at the end)."""
        v = self.view_data
        isl = v.isl
        cols = isl.take_dirty()
        self.cols_changed(cols, objects=True)
        from gui.maprender import render_objects
        v.objects = render_objects(isl, self.view_y if self.view_mode == 'layer' else None)
        v.objects_pm = QPixmap.fromImage(pil_to_qimage(v.objects))
        v.objects_seen = isl.objects_version
        self.terrain.update()
        self.objects_item.update()

    def moves_for(self, dx, dz, follow=False, dy=0, rotate=False, grab=None):
        """[(handle, x, y, z, dir)] for the selection moved by (dx, dz). With follow, everything goes up or down
        with the ground under the object held (grab, else the one the current drag holds)."""
        isl = self.isl()
        objs = [isl.by_handle[h] for h in self.selection if h in isl.by_handle]
        lift = 0
        if grab is None and self.drag:
            grab = self.drag.get('grab')
        if follow and (dx or dz) and grab in isl.by_handle:
            g = isl.by_handle[grab]
            a, b = isl.column(g.x, g.z), isl.column(g.x + dx, g.z + dz)
            if a and b:
                lift = b[2] - a[2]
        out = []
        for o in objs:
            x, z, d = o.x + dx, o.z + dz, o.dir
            if rotate:
                d = (o.dir + 1) % 4
                ox0, oz0, ox1, oz1 = o.box
                nx0, nz0, nx1, nz1 = pi.box_of(o.x, o.z, d, o.w, o.dp)
                x += round(((ox0 + ox1) - (nx0 + nx1)) / 2 - 0.01)
                z += round(((oz0 + oz1) - (nz0 + nz1)) / 2 - 0.01)
            out.append((o.handle, x, o.y + dy + lift, z, d))
        return out

    def check_move(self, dx, dz, follow=False, dy=0, rotate=False, copy=False):
        isl = self.isl()
        moves = self.moves_for(dx, dz, follow, dy, rotate)
        for hnd, x, y, z, d in moves:
            o = isl.by_handle[hnd]
            why = isl.blocked(o.var, x, y, z, d, ignore=() if copy else self.selection)
            if why:
                return why
        return None

    # ---------- right-click menu: grab or copy an object, carry it, click to put it down ----------
    def object_menu(self, o, hit):
        if o.handle not in self.selection:
            self.selection, self.sel_box, self.sel_habitat = [o.handle], None, None
            self.update_inspector()
            self.overlay.update()
            self.habitats_item.update()
            self.overlay_changed()
        n = len(self.selection)
        what = o.name if n == 1 else f'{n} objects'
        m = QMenu(self)
        grab = m.addAction(T.glyph_icon(T.G['pin'], 'text', 16), f'Grab {what}')
        copy = m.addAction(T.glyph_icon(T.G['copy'], 'text', 16), f'Copy {what}')
        act = m.exec(QCursor.pos())
        if act in (grab, copy):
            self.start_carry('copy' if act is copy else 'grab', o, hit)

    def start_carry(self, kind, o, hit):
        """Pick up the selection (or a copy of it): it follows the pointer until a left click puts it down."""
        in3d = hit.y is not None
        self.drag = dict(kind='move', carry=kind, start=self.cell_on(hit, o.y), dx=0, dz=0, grab=o.handle,
                         bad=None, moved=False, plane=o.y if in3d else None)
        self.update_hint()
        self.start_carry_cursor(kind)
        self.overlay_changed()

    def drop_carry(self):
        d = self.drag
        if d['bad'] and d['moved']:
            return self.app.toast(f'Not here: {d["bad"]}', 'err')       # still carrying: try another spot
        self.drag = None
        self.set_cursor()
        self.update_hint()
        if d['dx'] or d['dz']:
            if d['carry'] == 'grab':
                self.do_move(d['dx'], d['dz'], follow=True, label='Moved', grab=d['grab'])
            else:
                isl = self.isl()
                g = isl.by_handle.get(d['grab'])
                moves = self.moves_for(d['dx'], d['dz'], follow=True, grab=d['grab'])
                lift = next((y for h, _, y, _, _ in moves if h == d['grab']), g.y) - g.y if g else 0
                n = len(self.selection)
                what = g.name if n == 1 and g else f'{n} objects'
                try:
                    new = isl.duplicate_objects(list(self.selection), d['dx'], d['dz'], lift)
                except pi.EditError as ex:
                    return self.fail(ex)
                self.selection = new
                self.commit(f'Copied {what}')
        elif d['carry'] == 'copy':
            self.app.toast('Move the copy off the original first.', 'info')
            self.drag = d
            return self.start_carry_cursor('copy')
        self.overlay.update()
        self.overlay_changed()

    def start_carry_cursor(self, kind):
        c = Qt.DragCopyCursor if kind == 'copy' else Qt.ClosedHandCursor
        self.view.viewport().setCursor(c)
        if self.view3d:
            self.view3d.setCursor(c)

    def cancel_carry(self):
        self.drag = None
        self.set_cursor()
        self.update_hint()
        self.overlay.update()
        self.overlay_changed()

    def do_move(self, dx, dz, follow=False, dy=0, rotate=False, label='Moved', grab=None):
        isl = self.isl()
        moves = self.moves_for(dx, dz, follow, dy, rotate, grab)
        if not moves:
            return
        try:
            isl.move_objects(moves)
        except pi.EditError as ex:
            return self.fail(ex)
        what = isl.by_handle[moves[0][0]].name if len(moves) == 1 else f'{len(moves)} objects'
        self.commit(f'{label} {what}')

    def sel_action(self, key, label=None):
        if key == 'copy':
            return self.copy_selection()
        if key == 'blueprint':
            return self.save_blueprint()
        isl = self.isl()
        if not isl or not self.selection:
            return
        objs = [isl.by_handle[h] for h in self.selection if h in isl.by_handle]
        what = objs[0].name if len(objs) == 1 else f'{len(objs)} objects'
        if key == 'delete':
            try:
                for o in sorted(objs, key=lambda o: -o.index):
                    isl.remove_object(o.handle)
            except pi.EditError as ex:
                return self.fail(ex)
            self.selection = []
            self.commit(label or f'Removed {what}')
        elif key == 'rotate':
            why = self.check_move(0, 0, rotate=True)
            if why:
                return self.app.toast(f'Cannot turn: {why}', 'err')
            self.do_move(0, 0, rotate=True, label='Turned')
        elif key in ('up', 'down'):
            dy = 1 if key == 'up' else -1
            why = self.check_move(0, 0, dy=dy)
            if why:
                return self.app.toast(f'Cannot move {key}: {why}', 'err')
            self.do_move(0, 0, dy=dy, label='Raised' if dy > 0 else 'Lowered')
        elif key == 'ground':
            moves = []
            for o in objs:
                y = isl.ground_y(o.var, o.x, o.z, o.dir)
                if y is not None and y != o.y:
                    moves.append((o.handle, o.x, y, o.z, o.dir))
            if not moves:
                return self.app.toast('Already on the ground.', 'info')
            for hnd, x, y, z, d in moves:
                why = isl.blocked(isl.by_handle[hnd].var, x, y, z, d, ignore=self.selection)
                if why:
                    return self.app.toast(f'Cannot set down: {why}', 'err')
            try:
                isl.move_objects(moves)
            except pi.EditError as ex:
                return self.fail(ex)
            self.commit(f'Set down {what}')
        elif key == 'dup':
            x0 = min(o.box[0] for o in objs)
            x1 = max(o.box[2] for o in objs)
            z0 = min(o.box[1] for o in objs)
            z1 = max(o.box[3] for o in objs)
            for dx, dz in ((x1 - x0 + 1, 0), (0, z1 - z0 + 1), (-(x1 - x0 + 1), 0), (0, -(z1 - z0 + 1)), (1, 1)):
                if all(isl.blocked(o.var, o.x + dx, o.y, o.z + dz, o.dir) is None for o in objs):
                    try:
                        new = isl.duplicate_objects([o.handle for o in objs], dx, dz)
                    except pi.EditError as ex:
                        return self.fail(ex)
                    self.selection = new
                    self.commit(f'Duplicated {what}')
                    return
            self.app.toast('No free space next to the selection for a copy.', 'err')

    def island_changed(self, area):
        """Undo / redo touched an island: redraw it if it is the one on screen."""
        v = self.view_data
        if v and area == self.area:
            self.after_edit()

    # ---------- hover / info ----------
    @staticmethod
    def block_at_name(isl, wx, y, wz, bid):
        """A block's name, with its paint colour when it is painted."""
        n = pi.cell_paint(isl.get_cell(wx, y, wz)) if y is not None and y != pi.NO_DATA else 0
        return f'{pi.block_name(bid)}, painted {pi.PAINT_COLORS[n][0]}' if n else pi.block_name(bid)

    def hover_info(self, wx, wz, hit=None):
        v = self.view_data
        isl = v.isl
        if hit is not None and hit.y is not None:
            # 3D: the very block (or object) the pointer is on
            o = hit.obj
            what = o.name if o else self.block_at_name(isl, hit.x, hit.y, hit.z, hit.bid) if hit.bid is not None else ''
            self.i_pos.setText(f'X {hit.x}   Y {hit.y}   Z {hit.z}   ·   {what}')
        else:
            col = isl.column(wx, wz)
            if not col:
                z = isl.zone_at(wx, wz)
                self.i_pos.setText(f'{z.title}' if z else 'Outside the island')
                self.i_obj.setText('')
                return
            th, tid, fh, fid = col
            ground = self.block_at_name(isl, wx, fh, wz, fid)
            if th != fh:
                what = f'{pi.block_name(tid)} ({th - fh} deep) over {ground}'
            else:
                what = ground
            if self.view_mode == 'layer':
                y = self.view_y
                st = isl.layer_state(wx, y, wz)
                if st and st[0] == 'empty':
                    what = f'empty at Y {y}' + (f'  ·  {pi.block_name(tid)} {y - th} below' if th < y else '')
                elif st:
                    what = f'{"a placed object" if st[0] == "object" else self.block_at_name(isl, wx, y, wz, st[1])} at Y {y}'
                self.i_pos.setText(f'X {wx}   Z {wz}   ·   {what}')
            else:
                self.i_pos.setText(f'X {wx}   Y {fh}   Z {wz}   ·   {what}')
            o = isl.object_at(wx, wz) if self.opts['objects'] else None
        parts = []
        if o:
            parts.append(o.name + (f'  ·  ID {o.item}' if o.item else '') + f'  ·  {o.w}×{o.dp}')
        h = None
        if self.opts['habitats']:
            h = next((h for h in isl.habitats if h.min[0] <= wx <= h.max[0] and h.min[2] <= wz <= h.max[2]), None)
            if h:
                parts.append(f'habitat: {h.name}')
        if h is not self.hover_habitat:
            self.hover_habitat = h
            self.habitats_item.update()
        z = isl.zone_at(wx, wz)
        if z and z.kind != 'island':
            parts.append(z.title)
        self.i_obj.setText(('   ·   ' + '   ·   '.join(parts)) if parts else '')

    # ---------- layers / view ----------
    def set_opt(self, key, on):
        if key == 'objects' and self.view3d:
            self.view3d.show_objects = on
            self.view3d._shadow_dirty = True
            self.view3d.update()
        if key in ('homes', 'habitats') and self.mode3d:
            self.opts[key] = on
            self.labels3d()
        self.opts[key] = on
        if key == 'homes':
            self.update_markers()
        elif key == 'minimap':
            self.place_floating()
        elif key == 'areas':
            for z in self.zone_labels:
                z.setVisible(on)
        for it in (self.terrain, self.objects_item, self.habitats_item, self.grid_item, self.overlay):
            if it:
                it.update()
        self.minimap.update()

    def fit(self, island=True, animate=True):
        v = self.view_data
        if not v:
            return
        isl = v.isl
        if island:
            x0, z0, x1, z1 = isl.main_box()
            x0, z0, x1, z1 = x0 - isl.x0, z0 - isl.z0, x1 - isl.x0 + 1, z1 - isl.z0 + 1
        else:
            x0, z0, x1, z1 = -40, -60, isl.width + 40, isl.height + 30
        vw, vh = max(50, self.view.viewport().width()), max(50, self.view.viewport().height())
        z = max(MIN_ZOOM, min(vw / (x1 - x0 + 24), vh / (z1 - z0 + 24)))
        c = QPointF((x0 + x1) / 2, (z0 + z1) / 2)
        if animate:
            self.view.fly_to(c, z)
        else:
            self.view.resetTransform()
            self.view.scale(z, z)
            self.view.centerOn(c)
            self.zoom_changed(z)

    def fly_home(self, index):
        v, c = self.view_data, self.c
        if not v or not c:
            return
        vv = c.get_villager(index)
        if not vv['home_xyz']:
            return
        self.highlight = index
        x, y, z = vv['home_xyz']
        for mk in self.markers:
            mk.update()
        self.view.fly_to(QPointF(x - v.isl.x0 + 0.5, z - v.isl.z0 + 0.5), max(8.0, self.view.zoom()))

    def open_resident(self, index):
        self.app.show_page('Residents')
        self.app.pages['Residents'].select_resident(index)

    def zoom_changed(self, z):
        for lab in self.zone_labels:
            lab.update()
        self.i_zoom.setText(f'Zoom {z:.1f}×')
        self.scalebar.update()
        self.minimap.update()
        for mk in self.markers:
            mk.update()

    # ---------- whole island layouts ----------
    @staticmethod
    def layouts_folder():
        """Documents/Pokopia Layouts for the exe, ./layouts when run from source."""
        if getattr(sys, 'frozen', False):
            return os.path.join(os.path.expanduser('~'), 'Documents', 'Pokopia Layouts')
        return os.path.join(os.path.dirname(pbp.folder()), 'layouts')

    def save_layout(self):
        isl = self.isl()
        if not isl:
            return self.app.toast('Open an island first.', 'info')
        import datetime
        f = self.layouts_folder()
        os.makedirs(f, exist_ok=True)
        name = f'{isl.name} {datetime.datetime.now():%Y-%m-%d %H%M}.pkisland'
        path, _ = QFileDialog.getSaveFileName(self, 'Save layout', os.path.join(f, name),
                                              'Island layout (*.pkisland)')
        if not path:
            return
        self.set_busy(True)
        try:
            blob = isl.to_bytes()
            isl.validate(blob)
            with open(path, 'wb') as fh:
                fh.write(blob)
        except (OSError, ps.FormatError) as ex:
            return self.app.toast(f'Cannot save the layout: {ex}', 'err')
        finally:
            self.set_busy(False)
        self.app.toast(f'Layout saved: {os.path.basename(path)}', 'info')

    def load_layout(self):
        isl = self.isl()
        if not isl:
            return self.app.toast('Open an island first.', 'info')
        f = self.layouts_folder()
        path, _ = QFileDialog.getOpenFileName(
            self, f'Load a layout into {isl.name}', f if os.path.isdir(f) else os.path.expanduser('~'),
            'Island layouts (*.pkisland STGDAT*.BIN);;All files (*)')
        if not path:
            return
        r = QMessageBox.question(
            self, 'Load layout',
            f'Replace all of {isl.name} with this layout?\n\n'
            '•  Ground, buildings, objects and habitats are replaced\n'
            '•  Residents keep their homes: move them if a habitat is gone\n'
            '•  Undo puts the island back\n'
            '•  Not tested in the game yet',
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if r != QMessageBox.Yes:
            return
        self.set_busy(True)
        try:
            with open(path, 'rb') as fh:
                n = isl.load_layout(fh.read())
        except (OSError, ps.FormatError, pi.EditError) as ex:
            isl.rollback()
            return self.app.toast(f'Cannot load the layout: {ex}', 'err')
        finally:
            self.set_busy(False)
        if not n:
            return self.app.toast('That layout is the same as the island now.', 'info')
        was3d = self.mode3d
        label = f'Loaded layout {os.path.splitext(os.path.basename(path))[0]}'
        self.set_busy(True)
        try:
            isl.commit(label)
            self.app.save.islands[self.area] = isl
            self.app.save.note_commit(self.area)
            # everything may have changed: draw the island again from scratch
            from gui.maprender import IslandView
            v = IslandView(isl)
            v.refresh_top()
            self.app.map_cache[(self.app.save.folder, self.area)] = v
            self.selection, self.sel_habitat, self.sel_box = [], None, None
            self.show_island(v)
        finally:
            self.set_busy(False)
        if was3d:
            self.toggle_3d(True)
        self.app.update_chrome()
        self.app.toast(label, 'info')

    def export(self):
        v = self.view_data
        if not v:
            return
        if self.mode3d and self.view3d:
            f, _ = QFileDialog.getSaveFileName(self, 'Save the 3D view', f'pokopia_island_{self.area:02}_3d.png',
                                               'PNG image (*.png)')
            if f:
                self.view3d.set_previews([])          # the picture without the selection and edit previews
                self.view3d.grabFramebuffer().save(f)
                self.update3d()
                self.app.toast(f'3D view saved: {f}')
            return
        f, _ = QFileDialog.getSaveFileName(self, 'Export island map', f'pokopia_island_{self.area:02}.png', 'PNG image (*.png)')
        if not f:
            return
        isl = v.isl
        x0, z0, x1, z1 = isl.main_box()
        src = QRectF(x0 - isl.x0 - 8, z0 - isl.z0 - 8, x1 - x0 + 17, z1 - z0 + 17)
        S = 6
        img = QImage(int(src.width() * S), int(src.height() * S), QImage.Format_ARGB32)
        img.fill(T.c('mapbg'))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        self.terrain.exporting = True
        sel, self.selection = self.selection, []
        try:
            self.scene.render(p, QRectF(0, 0, img.width(), img.height()), src)
        finally:
            self.terrain.exporting = False
            self.selection = sel
        p.end()
        img.save(f)
        self.app.toast(f'Map exported: {f}')
