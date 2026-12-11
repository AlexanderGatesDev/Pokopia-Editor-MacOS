"""3D view of an island (Qt RHI: Metal on macOS, Direct3D 11 on Windows).

The island's blocks are meshed in a worker thread (gui/mesh3d.py), nearest chunks first, and drawn as instanced quads:
every face record is one instance of six vertices, built on the GPU (gui/shaders, compiled to data/shaders/*.qsb by
tools/build_shaders.py). Block textures come from the item icons, like the 2D map's. Placed objects are the game's
own models where they have been built (gui/models3d.py, one instanced draw per model) and the item has one, otherwise
tinted boxes and icon cards. The sea runs out to the horizon, and the sun casts shadows (a shadow map drawn again only when the
blocks, the sun or the look-inside height change). Resident homes and habitat names float above the island.

Editing: the map page (self.editor) gets the same press / move / release as on the 2D map, with an m3.Hit that also
knows the height of the cell under the pointer, the face it was hit on and the object there. A left press the page
takes starts its drag (a stroke, a move, a box); drags that keep to one height follow a flat plane (editor.plane3d).
The page shows what an edit would do with set_previews: translucent boxes with crisp edges, drawn a second time faintly
where the island hides them.

Mouse: drag to orbit (right + left drag, or Alt + drag, while a tool covers the island), right or middle drag (or Shift + drag) to pan, a
right click is the tool's second action, wheel to zoom towards the pointer, double-click to look at a spot (Select
tool). Keys: W A S D move, Q E down / up, Shift faster, Home shows the whole area.
Rendering stops while nothing moves (except the water, when its animation is on).
"""
import math
import os
import struct
import sys
import threading
import time

from PySide6.QtCore import QElapsedTimer, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QImage, QMatrix4x4, QPainter, QPolygonF, QRhiBuffer, QRhiDepthStencilClearValue,
                           QRhiGraphicsPipeline, QRhiSampler, QRhiShaderResourceBinding, QRhiShaderStage, QRhiTexture,
                           QRhiTextureRenderTargetDescription, QRhiTextureSubresourceUploadDescription,
                           QRhiTextureUploadDescription, QRhiTextureUploadEntry, QRhiVertexInputAttribute,
                           QRhiVertexInputBinding, QRhiVertexInputLayout, QRhiViewport, QShader, QVector3D, QVector4D)
from PySide6.QtWidgets import QLabel, QRhiWidget, QWidget

import pokopia_island as pi
from gui import mesh3d as m3
from gui import models3d as md

HERE = getattr(sys, '_MEIPASS', None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHADERS = os.path.join(HERE, 'data', 'shaders')

DONE, PART = 1, 2           # a full build finished, an update of some chunks finished
LAYERS = 3 * 256            # texture array: top, side, bottom for up to 255 block kinds (slot 0 = plain grey)
SHADOW = 4096               # shadow map size
FRAME_SIZE = 3 * 64 + 8 * 16
GHOST = struct.Struct('<6f8B')   # edit preview box: lower corner, size, fill rgba, edge rgba
MAX_GHOSTS = 60000
MODEL_LAYERS_PER_FRAME = 32   # game model texture layers uploaded per frame (2 MB): no stall when the models arrive
VS = QRhiShaderResourceBinding.StageFlag.VertexStage
FS = QRhiShaderResourceBinding.StageFlag.FragmentStage


def _lin(c):
    """sRGB 0-255 to linear 0-1."""
    return tuple((v / 255.0) ** 2.2 for v in c)


def _paint_base(bid, faces):
    """(1 for a block that takes paint else 0, paint blend 0-200): the blend picks the game's shade for the block from
    its side texture (pokopia_island.paint_blend: dark, mid or light block). Building blocks (walls, floors,
    pillars) keep a paint colour 1-18 in cell bits 11-15."""
    if not faces or not pi.takes_paint(bid):
        return 0, 0
    lum, contrast = m3.paint_stats(faces[1])
    return 255, round(pi.paint_blend(lum, contrast) * 100)


_SHADER_CACHE = {}


def shader(name):
    s = _SHADER_CACHE.get(name)
    if s is None:
        with open(os.path.join(SHADERS, name + '.qsb'), 'rb') as f:
            s = QShader.fromSerialized(f.read())
        if not s.isValid():
            raise RuntimeError(f'Shader {name} could not be read')
        _SHADER_CACHE[name] = s
    return s


class Camera:
    """Orbit camera around a target point, with smoothing towards the goal values."""

    def __init__(self):
        self.target = [0.0, 40.0, 0.0]
        self.yaw, self.pitch, self.dist = 0.7, 0.75, 200.0
        self.goal = None
        self.fov = 45.0
        self.speed = 14.0

    def set_goal(self, target=None, yaw=None, pitch=None, dist=None, now=False):
        g = list(self.goal or (list(self.target), self.yaw, self.pitch, self.dist))
        if target is not None:
            g[0] = list(target)
        if yaw is not None:
            g[1] = yaw
        if pitch is not None:
            g[2] = max(-0.2, min(1.53, pitch))
        if dist is not None:
            g[3] = max(4.0, min(3000.0, dist))
        self.goal = g
        if now:
            self.target, self.yaw, self.pitch, self.dist = list(g[0]), g[1], g[2], g[3]

    def goal_values(self):
        return self.goal or (list(self.target), self.yaw, self.pitch, self.dist)

    def step(self, dt):
        """Move towards the goal; True while still moving."""
        if not self.goal:
            return False
        k = 1.0 - math.exp(-dt * self.speed)
        t, yaw, pitch, dist = self.goal
        self.target = [a + (b - a) * k for a, b in zip(self.target, t)]
        self.yaw += (yaw - self.yaw) * k
        self.pitch += (pitch - self.pitch) * k
        self.dist *= (dist / self.dist) ** k
        if (abs(yaw - self.yaw) < 1e-4 and abs(pitch - self.pitch) < 1e-4 and abs(dist / self.dist - 1) < 1e-4
                and all(abs(a - b) < 1e-3 for a, b in zip(self.target, t))):
            self.target, self.yaw, self.pitch, self.dist = list(t), yaw, pitch, dist
            self.goal = None
            self.speed = 14.0
            return False
        return True

    def eye(self):
        cp = math.cos(self.pitch)
        tx, ty, tz = self.target
        return (tx + self.dist * cp * math.sin(self.yaw), ty + self.dist * math.sin(self.pitch),
                tz + self.dist * cp * math.cos(self.yaw))

    def view(self):
        m = QMatrix4x4()
        m.lookAt(QVector3D(*self.eye()), QVector3D(*self.target), QVector3D(0, 1, 0))
        return m

    def proj(self, aspect):
        m = QMatrix4x4()
        m.perspective(self.fov, aspect, max(0.05, self.dist * 0.004), 6000.0)
        return m

    def basis(self):
        """(right, forward on the ground) unit vectors."""
        return (math.cos(self.yaw), 0.0, -math.sin(self.yaw)), (-math.sin(self.yaw), 0.0, -math.cos(self.yaw))


class _Labels(QWidget):
    """Names and portraits over the 3D view: resident homes and habitats, placed by the camera each frame."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.items = []         # (kind, text, (x, y, z) zone-local, pixmap or None)

    def paintEvent(self, e):
        v = self.view
        if not self.items or not v.isl:
            return
        w, h = max(1, self.width()), max(1, self.height())
        vp = v.cam.proj(w / h) * v.cam.view()
        eye = v.cam.eye()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = p.font()
        f.setPointSizeF(9.0)
        f.setBold(True)
        p.setFont(f)
        fm = p.fontMetrics()
        shown = []
        for kind, text, pos, pm in self.items:
            if pos[1] > v.cut + 2:
                continue
            c = vp.map(QVector4D(pos[0], pos[1], pos[2], 1.0))
            if c.w() <= 0.1:
                continue
            x, y = (c.x() / c.w() * 0.5 + 0.5) * w, (0.5 - c.y() / c.w() * 0.5) * h
            if not (-60 < x < w + 60 and -60 < y < h + 60):
                continue
            dist = math.dist(eye, pos)
            if kind == 'habitat' and dist > 170:
                continue
            shown.append((dist, kind, text, x, y, pm))
        # nearest first: a label that would cover one already placed is left out
        shown.sort(key=lambda t: (t[1] != 'home', t[0]))
        taken, draw = [], []
        for dist, kind, text, x, y, pm in shown:
            rects = []
            if kind == 'home' and pm is not None:
                s = int(max(22, min(44, 2600 / max(dist, 1))))
                rects.append(QRectF(x - s / 2 - 2, y - s - 8, s + 4, s + 8))
                name = dist < 120
                if name:
                    rects.append(self._pill_rect(fm, text, x, y + 4))
            else:
                s, name = 0, True
                rects.append(self._pill_rect(fm, text, x, y))
            if any(r.intersects(t) for r in rects for t in taken):
                if kind != 'home':
                    continue
                if any(rects[0].intersects(t) for t in taken):
                    continue
                rects, name = rects[:1], False
            taken += rects
            draw.append((dist, kind, text, x, y, pm, s, name))
        for dist, kind, text, x, y, pm, s, name in reversed(draw):
            p.setOpacity(max(0.4, min(1.0, 1.6 - dist / 500)))
            if kind == 'home' and pm is not None:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(10, 16, 24, 200))
                p.drawEllipse(QPointF(x, y - s / 2 - 6), s / 2 + 2, s / 2 + 2)
                p.drawPixmap(int(x - s / 2), int(y - s - 6), s, s, pm)
                p.drawPolygon(QPolygonF([QPointF(x - 5, y - 8), QPointF(x + 5, y - 8), QPointF(x, y)]))
                if name:
                    self._pill(p, fm, text, x, y + 4, QColor(10, 16, 24, 190), QColor(233, 239, 245))
            else:
                self._pill(p, fm, text, x, y, QColor(26, 92, 72, 200), QColor(240, 255, 248))
        p.end()

    @staticmethod
    def _pill_rect(fm, text, x, y):
        tw, th = fm.horizontalAdvance(text) + 14, fm.height() + 4
        return QRectF(x - tw / 2, y, tw, th)

    def _pill(self, p, fm, text, x, y, bg, fg):
        r = self._pill_rect(fm, text, x, y)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setPen(fg)
        p.drawText(r, Qt.AlignCenter, text)


class _Bridge(QObject):
    meshed = Signal(int, object, object, int)     # generation, [ChunkMesh], {block id: face images}, 0 / DONE / PART
    objects = Signal(int, object)                 # generation, ObjectMeshes


class _Btn:
    """Button and keys of a mouse press, for a click the page is given later: a right click is only known once the
    button comes up without the mouse having moved (a right drag moves the camera)."""
    __slots__ = ('_b', '_m')

    def __init__(self, button, mods):
        self._b, self._m = button, mods

    def button(self):
        return self._b

    def buttons(self):
        return self._b

    def modifiers(self):
        return self._m


class View3D(QRhiWidget):
    """The 3D island view. set_island() shows one area (zone) of an island."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSampleCount(4)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(200, 150)
        self.cam = Camera()
        self.isl = self.zone = None
        self.origin = (0, 0)
        self._gen = 0
        self._bridge = _Bridge()
        self._bridge.meshed.connect(self._on_meshed)
        self._bridge.objects.connect(self._on_objects)
        self.objects = None
        self._obj_dirty = False
        self.show_objects = True
        self.models_on = True                  # placed objects as game models (when built), else icons and boxes
        self._lib = None                       # the model library on the GPU
        self._tex_job = None                   # [library, next layer] while its textures go up (_model_layers)
        self._lib_check = True                 # look for a newly loaded library (gui/models3d.loaded()) next frame
        self._model_draws = []                 # (model index, instance byte offset, instance count)
        self._cver, self._over = {}, 1        # versions of each chunk's blocks and of the objects
        self._pending, self._pending_obj = set(), False
        self._part_busy = False                # a worker is meshing edited chunks (the next edits wait for it)
        self.on_key = None                     # the page's handler for keys the view does not use
        # the map page: press3d / move3d / release3d (m3.Hit or None, event), plane3d (height a drag keeps to, or
        # None), pick_mode (objects, liquids: what the pointer stops at), focus_on_double
        self.editor = None
        self._editing = False                  # the page owns the current drag
        self._mouse = None                     # last pointer position over the view
        self._was_moving = False
        self._previews, self._prev_dirty, self._prev_count = b'', False, 0
        self.ocean = True
        self.turntable = False
        self._press = None
        self.labels = _Labels(self)
        self.tag = QLabel(self)                # what a click would do, next to the pointer
        self.tag.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.tag.hide()
        self.hour = 10.5
        self.meshes = {}
        self.loading = False
        self._rhi = None
        self._res = None                 # GPU resources, created in initialize()
        self._slots = {}                 # block id -> texture slot
        self._new_tex = []               # (slot, (top, side, bottom)) waiting for upload
        self._all_tex = []               # every texture made, to upload again if the GPU resources are remade
        self._lut = bytearray(2048 * 4 * 4)
        self._lut_dirty = True
        self._geo_dirty = False
        self._counts = (0, 0)
        self._obj_counts = (0, 0)
        self._labels_cam = None
        self._clock = QElapsedTimer()
        self._clock.start()
        self._last = 0.0
        self._keys = set()
        self._drag = None
        self.cut = 127
        self.error = None
        self.sun_azimuth, self.sun_elevation = 0.0, 45.0       # degrees: compass bearing (0 = north) and height
        self.set_hour(self.hour)
        self.shadows, self.animate, self.exposure = True, True, 1.0
        self.sea_y = 31.6
        self._light = None
        self._shadow_dirty = self._heights_dirty = self._cap_dirty = True
        self.msg = QLabel(self)
        self.msg.setStyleSheet('background: rgba(10,16,24,0.82); color: #e9eff5; border-radius: 10px; padding: 6px 12px;')
        self.msg.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.msg.hide()
        self._init_lut()

    # ------------------------------------------------------------------ scene
    def set_island(self, isl, zone=None):
        """Show an island area (zone, default the island itself). Meshing starts in the background."""
        zone = zone or isl.zones[0]
        if isl is self.isl and zone is self.zone:
            return
        first = self.isl is None
        self.isl, self.zone = isl, zone
        x0, z0, x1, z1 = zone.box
        self.origin = (x0, z0)
        self.ocean = zone.kind != 'center'
        self.labels.items = []
        self.cut = isl.cut
        self.meshes = {}
        self.objects = None
        self._obj_dirty = True
        self._geo_dirty = self._heights_dirty = self._shadow_dirty = self._cap_dirty = True
        self._light = None
        self.fit(now=True)
        if first:
            # the first time: come down from high above while the island builds itself
            t, yaw, pitch, dist = self.cam.goal_values()
            self.cam.set_goal(yaw=yaw - 0.9, pitch=1.35, dist=dist * 2.4, now=True)
            self.cam.set_goal(target=t, yaw=yaw, pitch=pitch, dist=dist)
            self.cam.speed = 2.2
        self._start_meshing()

    def _start_meshing(self, chunks=None, objects=True):
        """Mesh the whole zone (a new generation: older results are dropped) or just some chunks of it."""
        part = chunks is not None
        if not part:
            self._gen += 1
        gen, isl, zone = self._gen, self.isl, self.zone
        t = self.cam.goal_values()[0]
        near = (t[0] + self.origin[0], t[2] + self.origin[1])
        order = m3.zone_chunks(zone, near) if not part else [ci for ci in chunks
                                                              if ((ci & 63), ci >> 6) in zone.chunks]
        vers = {ci: self._cver.get(ci, 0) for ci in order}
        over = self._over
        known = set(self._slots)
        if not part:
            self.loading = True
            self._show_msg('Building the 3D view…')
        lib = self._lib if self.models_on else None
        threading.Thread(target=self._work, args=(gen, isl, zone, order, vers, known, objects and over, part, lib),
                         daemon=True).start()

    def _work(self, gen, isl, zone, order, vers, known, objects, part, lib=None):
        try:
            mesher = m3.Mesher(isl)
            batch, texs, t0 = [], {}, time.perf_counter()
            for n, ci in enumerate(order):
                if gen != self._gen:
                    return
                m = mesher.mesh(ci, vers[ci])
                batch.append(m)
                for b in m.bids - known:
                    known.add(b)
                    texs[b] = tuple(im.convert('RGBA').tobytes() for im in m3.block_faces(b))
                if time.perf_counter() - t0 > 0.06 and n + 1 < len(order):
                    self._bridge.meshed.emit(gen, batch, texs, 0)
                    batch, texs, t0 = [], {}, time.perf_counter()
            if part:
                # an update: objects first, so the last signal tells the view this worker is done
                if objects and gen == self._gen:
                    self._bridge.objects.emit(gen, m3.object_meshes(isl, zone, objects, lib))
                self._bridge.meshed.emit(gen, batch, texs, PART)
                return
            self._bridge.meshed.emit(gen, batch, texs, DONE)
            if objects and gen == self._gen:
                self._bridge.objects.emit(gen, m3.object_meshes(isl, zone, objects, lib))
        except Exception as ex:      # keep the window alive; show what went wrong
            self._bridge.meshed.emit(gen, [], {'error': str(ex) or ex.__class__.__name__}, PART if part else DONE)

    # ------------------------------------------------------------------ changes from the map page
    def edited(self, cols, objects=False):
        """Blocks changed in these world columns (and the objects, if objects): mesh their chunks again."""
        if not self.isl:
            return
        chunks = set()
        for x, z in cols or ():
            for dx in ((-1, 0) if x & 31 == 0 else (0, 1) if x & 31 == 31 else (0,)):
                for dz in ((-1, 0) if z & 31 == 0 else (0, 1) if z & 31 == 31 else (0,)):
                    chunks.add(((z >> 5) + dz) * 64 + (x >> 5) + dx)
        for ci in chunks:
            self._cver[ci] = self._cver.get(ci, 0) + 1
        if objects:
            self._over += 1
        if chunks:
            self._heights_dirty = self._cap_dirty = True
        self._pending |= chunks
        self._pending_obj = self._pending_obj or objects
        if self.isVisible():
            self._flush()

    def set_models(self, on):
        """Draw placed objects as game models (on) or as icon cards and boxes."""
        if on != self.models_on:
            self.models_on = on
            self.edited((), objects=True)

    def _flush(self):
        # one update at a time: edits made meanwhile (a stroke) wait and go together in the next one
        if (self._pending or self._pending_obj) and not self._part_busy and self.isl:
            chunks, objects = self._pending, self._pending_obj
            self._pending, self._pending_obj = set(), False
            self._part_busy = True
            self._start_meshing(sorted(chunks), objects=objects)
            self.update()

    def showEvent(self, e):
        super().showEvent(e)
        self._flush()

    def set_labels(self, items):
        """[(kind 'home' or 'habitat', text, (x, y, z) world, pixmap or None)]: shown when in this zone."""
        ox, oz = self.origin
        zone = self.zone
        self.labels.items = [(k, t, (x - ox + 0.5, y, z - oz + 0.5), pm) for k, t, (x, y, z), pm in items
                             if zone and (int(x) >> 5, int(z) >> 5) in zone.chunks]
        self.labels.update()

    def set_cut(self, y):
        """Look inside: nothing above height y is drawn; where that cuts through solid ground a lid covers it."""
        if y != self.cut:
            self.cut = y
            self._cap_dirty = self._shadow_dirty = True
            self.update()

    def clear(self):
        """Forget the island (the save was closed or changed)."""
        self._gen += 1
        self.isl = self.zone = None
        self.meshes, self.objects = {}, None
        self._geo_dirty = self._obj_dirty = True
        self._previews, self._prev_dirty = b'', True
        self._pending, self._pending_obj = set(), False
        self.tag.hide()
        self.loading = False
        self.msg.hide()
        self.update()

    def set_previews(self, boxes, tag=None):
        """What an edit would do, from the map page: boxes [(x, y, z, w, h, d, fill rgba, edge rgba)] in world cells
        (x, y, z the lower corner, colours 0-255 with alpha), and a short text by the pointer: (text, colour) or
        None."""
        ox, oz = self.origin
        pack = GHOST.pack
        data = b''.join([pack(x - ox, y, z - oz, w, h, d, *fc, *ec) for x, y, z, w, h, d, fc, ec in boxes[:MAX_GHOSTS]])
        if data != self._previews:
            self._previews, self._prev_dirty = data, True
            self.update()
        if tag and tag[0]:
            text, col = tag
            self.tag.setStyleSheet(f'background: rgba(10,16,24,0.9); color: {col}; border-radius: 11px; '
                                   'padding: 3px 11px; font-weight: 700;')
            self.tag.setText(text)
            self.tag.adjustSize()
            self.tag.show()
            self._place_tag()
        else:
            self.tag.hide()

    def _place_tag(self):
        if self.tag.isVisible() and self._mouse is not None:
            self.tag.adjustSize()
            x = min(int(self._mouse.x()) + 18, self.width() - self.tag.width() - 4)
            self.tag.move(max(4, x), max(4, int(self._mouse.y()) - 34))

    def set_hour(self, h):
        """Time of day, 6.0 (sunrise) to 19.0 (sunset): the sun's place and the colours of the light and the sky."""
        t = max(0.0, min(1.0, (h - 6.0) / 13.0))
        self.hour = h
        self.sun_elevation = max(4.0, 64.0 * math.sin(math.pi * t))
        self.sun_azimuth = 90.0 + 180.0 * t
        self._light = None
        self._shadow_dirty = True
        self.update()

    def _sky(self):
        """(sun colour, zenith, horizon, ground bounce, exposure) for the sun's height."""
        e = self.sun_elevation
        w = 1.0 - max(0.0, min(1.0, (e - 6.0) / 26.0))       # 1 near sunrise / sunset, 0 by mid-morning
        w = w * w * (3 - 2 * w)
        mixc = lambda a, b: tuple(x + (y - x) * w for x, y in zip(a, b))
        sun = mixc(_lin((255, 240, 214)), _lin((255, 168, 96)))
        top = mixc(tuple(v * 0.75 for v in _lin((128, 170, 232))), tuple(v * 0.6 for v in _lin((96, 118, 186))))
        hor = mixc(_lin((190, 214, 240)), _lin((236, 196, 170)))
        ground = mixc(tuple(v * 0.4 for v in _lin((170, 150, 118))), tuple(v * 0.35 for v in _lin((180, 130, 100))))
        return sun, top, hor, ground, self.exposure * (1.0 + 0.1 * w)

    def _on_objects(self, gen, om):
        if gen != self._gen or om.version < self._over:
            return
        self.objects = om
        self._obj_dirty = True
        self._shadow_dirty = True
        self.update()

    def _on_meshed(self, gen, batch, texs, done):
        if done == PART:
            self._part_busy = False
            if self._pending or self._pending_obj:
                QTimer.singleShot(0, lambda: self.isVisible() and self._flush())
        if gen != self._gen:
            return
        if 'error' in texs:
            self._show_msg(f'3D view: {texs["error"]}')
            self.loading = False
            return
        for b, faces in texs.items():
            if b in self._slots:
                continue
            slot = len(self._slots) + 1
            if slot * 3 + 2 >= LAYERS:
                slot = 0
            self._slots[b] = slot
            if slot:
                self._new_tex.append((slot, faces))
            self._lut_set(b, slot, *_paint_base(b, faces))
        for m in batch:
            if m.version >= self._cver.get(m.ci, 0):
                self.meshes[m.ci] = m
        self._geo_dirty = True
        if done == DONE:
            self.loading = False
            self.msg.hide()
        self.update()

    # ------------------------------------------------------------------ look-up table
    def _init_lut(self):
        from gui import maprender as mr
        lut = self._lut
        for bid in range(2048):
            kind = pi.block_kind(bid)
            if kind == pi.K_LIQUID:
                sh, dp = mr.LIQUID_STYLE.get(bid, mr.LIQUID_STYLE[389])
                o1, o2 = (2048 + bid) * 4, (4096 + bid) * 4
                lut[o1:o1 + 4] = bytes(sh) + b'\xff'
                lut[o2:o2 + 4] = bytes(dp) + b'\xff'
        # row 3: the game's shades of each paint colour (sRGB) for painted blocks: column 3 at n, column 4 at 32 + n
        for n in pi.PAINT_MID:
            for x, v in ((n, pi.PAINT_MID[n]), (32 + n, pi.PAINT_DEEP[n])):
                o = (3 * 2048 + x) * 4
                lut[o:o + 4] = bytes(pi._rgb(v)) + b'\xff'
        self._lut_dirty = True

    def _lut_set(self, bid, slot, paint_base=0, blend=0):
        """Row 0: the block's texture layer; in blue its paint blend (0 dark .. 100 mid .. 200 light block), in alpha
        255 when it takes paint (0: it does not)."""
        o = bid * 4
        layer = slot * 3
        self._lut[o:o + 4] = bytes((layer & 255, layer >> 8, blend, paint_base))
        self._lut_dirty = True

    # ------------------------------------------------------------------ camera helpers
    def fit(self, now=False):
        """Frame the whole area from above at an angle."""
        if not self.isl:
            return
        x0, z0, x1, z1 = self.zone.box
        w, d = x1 - x0 + 1, z1 - z0 + 1
        cx, cz = w / 2, d / 2
        ground = self._ground_y(x0 + int(cx), z0 + int(cz)) or 40
        self.cam.set_goal(target=(cx, ground, cz), yaw=0.65, pitch=0.68, dist=max(w, d) * 1.05, now=now)
        self.update()

    def _ground_y(self, wx, wz):
        col = self.isl.column(wx, wz) if self.isl else None
        return col[0] + 1 if col else None

    def _ray(self, pos):
        """World origin and direction of the ray through a widget point."""
        w, h = max(1, self.width()), max(1, self.height())
        vp = self.cam.proj(w / h) * self.cam.view()
        inv, ok = vp.inverted()
        if not ok:
            return None
        nx, ny = 2.0 * pos.x() / w - 1.0, 1.0 - 2.0 * pos.y() / h
        a = inv.map(QVector4D(nx, ny, -1.0, 1.0))
        b = inv.map(QVector4D(nx, ny, 1.0, 1.0))
        a = (a.x() / a.w(), a.y() / a.w(), a.z() / a.w())
        b = (b.x() / b.w(), b.y() / b.w(), b.z() / b.w())
        ox, oz = self.origin
        return (a[0] + ox, a[1], a[2] + oz), (b[0] - a[0], b[1] - a[1], b[2] - a[2])

    def pick(self, pos, liquids=True):
        """(x, y, z, normal, distance) of the block under a widget point, world cells, or None."""
        if not self.isl:
            return None
        r = self._ray(pos)
        if not r:
            return None
        return m3.raycast(self.isl, r[0], r[1], cut=self.cut, liquids=liquids)

    def _unit_ray(self, pos):
        r = self._ray(pos)
        if not r:
            return None
        o, d = r
        ln = math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]) or 1.0
        return o, (d[0] / ln, d[1] / ln, d[2] / ln)

    def hit_at(self, pos, objects=True, liquids=False):
        """What the pointer at a widget point is on: an m3.Hit (world cells: the block the ray meets first, or the
        placed object, if objects and it is nearer) or None (the sky)."""
        if not self.isl or pos is None:
            return None
        r = self._unit_ray(pos)
        if not r:
            return None
        o, d = r
        isl = self.isl
        b = m3.raycast(isl, o, d, cut=self.cut, liquids=liquids)
        ob = m3.pick_object(isl, o, d, b[4] if b else 3000.0, self.cut, self.zone) \
            if objects and self.show_objects else None
        if ob is not None:
            obj, t = ob
            p = (o[0] + d[0] * t, o[1] + d[1] * t, o[2] + d[2] * t)
            x0, z0, x1, z1 = obj.box
            x, z = min(max(math.floor(p[0]), x0), x1), min(max(math.floor(p[2]), z0), z1)
            y = min(max(math.floor(p[1]), obj.y), obj.y + obj.h - 1)
            n = (0, 1, 0)
        elif b is not None:
            x, y, z, n, t = b
            obj = None
            p = (o[0] + d[0] * t, o[1] + d[1] * t, o[2] + d[2] * t)
        else:
            return None
        if self.zone is not None and (x >> 5, z >> 5) not in self.zone.chunks:
            return None             # another area of the file, far off and not drawn here
        c = isl.get_cell(x, y, z)
        return m3.Hit(x, z, (p[0], p[2]), y=y, n=n, bid=c & pi.ID_MASK if c is not None else None, obj=obj, p=p,
                      ray=(o, d))

    def _drag_hit(self, pos):
        """Hit for a drag the page owns: on its plane when it keeps to one height, else what the pointer is on."""
        ed = self.editor
        plane = ed.plane3d() if ed else None
        if plane is None:
            return self.hit_at(pos, *(ed.pick_mode() if ed else (False, False)))
        r = self._unit_ray(pos)
        return m3.plane_hit(r, plane) if r else None

    def _hover(self, pos):
        ed = self.editor
        if ed and self.isl and pos is not None and not self._editing:
            # an object carried without a button held (Grab, Copy) keeps to its own height
            ed.move3d(self._drag_hit(pos), None)
        self._place_tag()

    def rehover(self):
        """Look again at what is under the pointer (after an edit, or once the camera stopped moving)."""
        m = self._mouse
        if m is not None and not self._editing and not self._drag and self.rect().contains(m.toPoint()):
            self._hover(m)

    def _point_under(self, pos):
        """Zone-local point under the pointer: the block hit, or the ground plane at the target height."""
        hit = self.pick(pos)
        ox, oz = self.origin
        if hit:
            x, y, z, n, t = hit
            o, d = self._ray(pos)
            ln = math.sqrt(sum(v * v for v in d)) or 1
            return (o[0] + d[0] / ln * t - ox, o[1] + d[1] / ln * t, o[2] + d[2] / ln * t - oz)
        r = self._ray(pos)
        if not r:
            return None
        o, d = r
        ty = self.cam.target[1]
        if abs(d[1]) < 1e-6:
            return None
        t = (ty - o[1]) / d[1]
        if t <= 0:
            return None
        return (o[0] + d[0] * t - ox, ty, o[2] + d[2] * t - oz)

    # ------------------------------------------------------------------ input
    def mousePressEvent(self, e):
        self.setFocus()
        self.cam.speed = 14.0
        pos, btn, mods = e.position(), e.button(), e.modifiers()
        self._mouse = pos
        self._press = (pos, btn, mods)
        ed = self.editor
        both = (e.buttons() & (Qt.LeftButton | Qt.RightButton)) == (Qt.LeftButton | Qt.RightButton)
        if both:
            # right + left held together turn the camera: end what the first button started
            self._press = None
            if self._editing:
                self._editing = False
                if ed:
                    ed.release3d(self._drag_hit(pos), _Btn(Qt.LeftButton, mods))
            self._drag = (pos, e.buttons(), mods)
            e.accept()
            return
        if btn == Qt.LeftButton and ed and self.isl and not mods & Qt.AltModifier:
            # the tool first (a stroke, a move, a box selection); what it leaves turns the camera
            if ed.press3d(self.hit_at(pos, *ed.pick_mode()), _Btn(btn, mods)):
                self._editing, self._press, self._drag = True, None, None
                self.update()
                return
        self._drag = (pos, e.buttons(), mods)
        e.accept()

    def mouseMoveEvent(self, e):
        pos = e.position()
        self._mouse = pos
        if self._editing:
            if self.editor:
                self.editor.move3d(self._drag_hit(pos), e)
            self._place_tag()
            return
        if not self._drag or not e.buttons():
            self._hover(pos)
            return
        if self._press and (pos - self._press[0]).manhattanLength() > 4:
            self._press = None
        p0, _, mods = self._drag
        btns = e.buttons()
        p = pos
        dx, dy = p.x() - p0.x(), p.y() - p0.y()
        self._drag = (p, btns, mods)
        t, yaw, pitch, dist = self.cam.goal_values()
        both = (btns & (Qt.LeftButton | Qt.RightButton)) == (Qt.LeftButton | Qt.RightButton)
        pan = not both and (btns & (Qt.MiddleButton | Qt.RightButton) or mods & Qt.ShiftModifier)
        if pan:
            r, fw = self.cam.basis()
            s = dist * 0.0016
            t = [t[0] - r[0] * dx * s - fw[0] * -dy * s, t[1], t[2] - r[2] * dx * s - fw[2] * -dy * s]
            self.cam.set_goal(target=t)
        else:
            self.cam.set_goal(yaw=yaw - dx * 0.008, pitch=pitch + dy * 0.006)
        self.update()

    def mouseReleaseEvent(self, e):
        pos = e.position()
        ed = self.editor
        if self._editing:
            self._editing = False
            if ed:
                ed.release3d(self._drag_hit(pos), e)
            self._hover(pos)
            return
        if self._drag and e.buttons() & (Qt.LeftButton | Qt.RightButton | Qt.MiddleButton):
            # one of two held buttons came up: the other keeps moving the camera
            self._drag = (pos, e.buttons(), self._drag[2])
            self._press = None
            return
        self._drag = None
        pr, self._press = self._press, None
        if pr and pr[1] == Qt.RightButton and ed and self.isl:
            # a right click (the mouse did not move) is the tool's second action; a right drag moved the camera
            ev, hit = _Btn(Qt.RightButton, pr[2]), self.hit_at(pos, *ed.pick_mode())
            if ed.press3d(hit, ev):
                ed.release3d(hit, ev)
        self._hover(pos)

    def leaveEvent(self, e):
        self._mouse = None
        if self.editor and not self._editing:
            self.editor.move3d(None, None)
        self.tag.hide()
        super().leaveEvent(e)

    def mouseDoubleClickEvent(self, e):
        ed = self.editor
        if ed and (e.button() == Qt.RightButton or (e.button() == Qt.LeftButton and not ed.focus_on_double())):
            # building: a quick second click is one more click, not a jump of the camera
            return self.mousePressEvent(e)
        p = self._point_under(e.position())
        if p:
            _, _, _, dist = self.cam.goal_values()
            self.cam.set_goal(target=p, dist=min(dist, 70.0))
            self.update()

    def wheelEvent(self, e):
        self.cam.speed = 14.0
        steps = e.angleDelta().y() / 120.0
        if not steps:
            return
        t, yaw, pitch, dist = self.cam.goal_values()
        f = 0.82 ** steps
        p = self._point_under(e.position())
        if p and steps > 0:
            t = [a + (b - a) * (1 - f) for a, b in zip(t, p)]
        self.cam.set_goal(target=t, dist=dist * f)
        self.update()

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_W, Qt.Key_A, Qt.Key_S, Qt.Key_D, Qt.Key_Q, Qt.Key_E) \
                and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            if not e.isAutoRepeat():
                self._keys.add(k)
            self.update()
            return
        if k == Qt.Key_Home:
            self.fit()
            return
        if self.on_key and self.on_key(e):
            return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if not e.isAutoRepeat():
            self._keys.discard(e.key())
        super().keyReleaseEvent(e)

    def focusOutEvent(self, e):
        self._keys.clear()
        super().focusOutEvent(e)

    def _fly(self, dt, shift):
        if not self._keys:
            return False
        t, yaw, pitch, dist = self.cam.goal_values()
        r, fw = self.cam.basis()
        sp = max(12.0, dist * 0.9) * dt * (3.0 if shift else 1.0)
        mx = (Qt.Key_D in self._keys) - (Qt.Key_A in self._keys)
        mz = (Qt.Key_W in self._keys) - (Qt.Key_S in self._keys)
        my = (Qt.Key_E in self._keys) - (Qt.Key_Q in self._keys)
        t = [t[0] + (r[0] * mx + fw[0] * mz) * sp, t[1] + my * sp, t[2] + (r[2] * mx + fw[2] * mz) * sp]
        self.cam.set_goal(target=t, now=True)
        return True

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.labels.setGeometry(0, 0, self.width(), self.height())
        self.labels.lower()
        self.msg.adjustSize()
        self.msg.move(12, self.height() - self.msg.height() - 12)

    def _show_msg(self, text):
        self.msg.setText(text)
        self.msg.adjustSize()
        self.msg.move(12, self.height() - self.msg.height() - 12)
        self.msg.show()

    # ------------------------------------------------------------------ rendering
    def initialize(self, cb):
        rhi = self.rhi()
        if rhi is None:
            self.error = 'This computer could not start 3D graphics.'
            self._show_msg(self.error)
            return
        if self._rhi is not rhi:
            self._res = None
            self._rhi = rhi
        if self._res is None:
            try:
                self._create(rhi, cb)
            except Exception as ex:
                self.error = f'3D view: {ex}'
                self._show_msg(self.error)
                self._res = None

    def _create(self, rhi, cb):
        r = {}
        T = QRhiTexture
        r['ubuf'] = rhi.newBuffer(QRhiBuffer.Type.Dynamic, QRhiBuffer.UsageFlag.UniformBuffer, FRAME_SIZE)
        r['ubuf'].create()
        r['tex'] = rhi.newTextureArray(T.Format.RGBA8, LAYERS, QSize(m3.TEX, m3.TEX), 1,
                                       T.Flag.MipMapped | T.Flag.UsedWithGenerateMips | T.Flag.sRGB)
        r['tex'].create()
        r['lut'] = rhi.newTexture(T.Format.RGBA8, QSize(2048, 4))
        r['lut'].create()
        S = QRhiSampler
        r['smp'] = rhi.newSampler(S.Filter.Linear, S.Filter.Linear, S.Filter.Linear, S.AddressMode.Repeat,
                                  S.AddressMode.Repeat)
        r['smp'].create()
        r['near'] = rhi.newSampler(S.Filter.Nearest, S.Filter.Nearest, S.Filter.None_, S.AddressMode.ClampToEdge,
                                   S.AddressMode.ClampToEdge)
        r['near'].create()
        r['cmp'] = rhi.newSampler(S.Filter.Linear, S.Filter.Linear, S.Filter.None_, S.AddressMode.ClampToEdge,
                                  S.AddressMode.ClampToEdge)
        r['cmp'].setTextureCompareOp(S.CompareOp.Less)
        r['cmp'].create()
        r['heights'] = rhi.newTexture(T.Format.R8, QSize(2048, 2048))
        r['heights'].create()
        r['cap'] = rhi.newTexture(T.Format.RG8, QSize(2048, 2048))
        r['cap'].create()
        r['atlas'] = rhi.newTexture(T.Format.RGBA8, QSize(m3.ATLAS, m3.ATLAS), 1,
                                    T.Flag.MipMapped | T.Flag.UsedWithGenerateMips | T.Flag.sRGB)
        r['atlas'].create()
        r['clamp'] = rhi.newSampler(S.Filter.Linear, S.Filter.Linear, S.Filter.Linear, S.AddressMode.ClampToEdge,
                                    S.AddressMode.ClampToEdge)
        r['clamp'].create()
        r['shadow_tex'] = rhi.newTexture(T.Format.D32F, QSize(SHADOW, SHADOW), 1, T.Flag.RenderTarget)
        r['shadow_tex'].create()
        r['mtex'] = self._model_texture(rhi, None)     # the real one arrives with the models (_install_models)
        srb = rhi.newShaderResourceBindings()
        srb.setBindings(self._bindings(r))
        srb.create()
        r['srb'] = srb
        rpd = self.renderTarget().renderPassDescriptor()
        r['sky'] = self._pipeline(rhi, 'sky', srb, rpd, None, depth=False)
        faces = QRhiVertexInputLayout()
        faces.setBindings([QRhiVertexInputBinding(m3.RECORD, QRhiVertexInputBinding.Classification.PerInstance)])
        faces.setAttributes([QRhiVertexInputAttribute(0, 0, QRhiVertexInputAttribute.Format.UInt, 0),
                             QRhiVertexInputAttribute(0, 1, QRhiVertexInputAttribute.Format.UInt, 4)])
        r['terrain'] = self._pipeline(rhi, 'terrain', srb, rpd, faces, depth=True,
                                      cull=QRhiGraphicsPipeline.CullMode.Back)
        r['ocean'] = self._pipeline(rhi, 'ocean', srb, rpd, None, depth=True)
        r['water'] = self._pipeline(rhi, 'water', srb, rpd, faces, depth=True, blend=True)
        # sun shadows: depth seen from the sun, drawn again only when the blocks or the sun change
        desc = QRhiTextureRenderTargetDescription()
        desc.setDepthTexture(r['shadow_tex'])
        rt = rhi.newTextureRenderTarget(desc)
        r['shadow_rpd'] = rt.newCompatibleRenderPassDescriptor()
        rt.setRenderPassDescriptor(r['shadow_rpd'])
        rt.create()
        r['shadow_rt'] = rt
        r['shadow_srb'] = rhi.newShaderResourceBindings()
        r['shadow_srb'].setBindings([QRhiShaderResourceBinding.uniformBuffer(0, VS | FS, r['ubuf'])])
        r['shadow_srb'].create()
        r['shadow'] = self._pipeline(rhi, 'shadow', r['shadow_srb'], r['shadow_rpd'], faces, depth=True,
                                     samples=1, bias=True)
        A = QRhiVertexInputAttribute.Format
        inst = QRhiVertexInputBinding.Classification.PerInstance
        boxes = QRhiVertexInputLayout()
        boxes.setBindings([QRhiVertexInputBinding(m3.BOX, inst)])
        boxes.setAttributes([QRhiVertexInputAttribute(0, 0, A.Float3, 0), QRhiVertexInputAttribute(0, 1, A.Float3, 12),
                             QRhiVertexInputAttribute(0, 2, A.UNormByte4, 24),
                             QRhiVertexInputAttribute(0, 3, A.UInt, 28)])
        r['boxes'] = self._pipeline(rhi, 'boxes', srb, rpd, boxes, depth=True,
                                    cull=QRhiGraphicsPipeline.CullMode.Back)
        r['boxshadow'] = self._pipeline(rhi, 'boxshadow', r['shadow_srb'], r['shadow_rpd'], boxes, depth=True,
                                        samples=1, bias=True)
        cards = QRhiVertexInputLayout()
        cards.setBindings([QRhiVertexInputBinding(m3.CARD, inst)])
        cards.setAttributes([QRhiVertexInputAttribute(0, 0, A.Float3, 0), QRhiVertexInputAttribute(0, 1, A.Float2, 12),
                             QRhiVertexInputAttribute(0, 2, A.Float4, 20),
                             QRhiVertexInputAttribute(0, 3, A.UNormByte4, 36),
                             QRhiVertexInputAttribute(0, 4, A.UInt, 40)])
        r['cards'] = self._pipeline(rhi, 'cards', srb, rpd, cards, depth=True)
        r['capps'] = self._pipeline(rhi, 'cap', srb, rpd, None, depth=True)
        # game models: per vertex the model, per instance where it stands (gui/models3d.py)
        models = QRhiVertexInputLayout()
        models.setBindings([QRhiVertexInputBinding(md.VERTEX), QRhiVertexInputBinding(md.INSTANCE.size, inst)])
        models.setAttributes([QRhiVertexInputAttribute(0, 0, A.Float3, 0),
                              QRhiVertexInputAttribute(0, 1, A.UNormByte4, 12),
                              QRhiVertexInputAttribute(0, 2, A.Float2, 16),
                              QRhiVertexInputAttribute(0, 3, A.UInt, 24),
                              QRhiVertexInputAttribute(1, 4, A.Float3, 0),
                              QRhiVertexInputAttribute(1, 5, A.Float2, 12),
                              QRhiVertexInputAttribute(1, 6, A.UNormByte4, 20),
                              QRhiVertexInputAttribute(1, 7, A.UNormByte4, 24),
                              QRhiVertexInputAttribute(1, 8, A.UNormByte4, 28),
                              QRhiVertexInputAttribute(1, 9, A.UNormByte4, 32)])
        r['models'] = self._pipeline(rhi, 'models', srb, rpd, models, depth=True)
        r['modelshadow'] = self._pipeline(rhi, 'modelshadow', r['shadow_srb'], r['shadow_rpd'], models, depth=True,
                                          samples=1, bias=True)
        # edit previews: once where the island hides them (faint), once where it does not
        ghosts = QRhiVertexInputLayout()
        ghosts.setBindings([QRhiVertexInputBinding(GHOST.size, inst)])
        ghosts.setAttributes([QRhiVertexInputAttribute(0, 0, A.Float3, 0), QRhiVertexInputAttribute(0, 1, A.Float3, 12),
                              QRhiVertexInputAttribute(0, 2, A.UNormByte4, 24),
                              QRhiVertexInputAttribute(0, 3, A.UNormByte4, 28)])
        C = QRhiGraphicsPipeline.CompareOp
        r['ghostx'] = self._pipeline(rhi, 'ghostx', srb, rpd, ghosts, depth=True, blend=True, vert='ghost',
                                     cull=QRhiGraphicsPipeline.CullMode.Back, depth_op=C.Greater)
        r['ghost'] = self._pipeline(rhi, 'ghost', srb, rpd, ghosts, depth=True, blend=True,
                                    cull=QRhiGraphicsPipeline.CullMode.Back, depth_op=C.LessOrEqual)
        self._cap_dirty = True
        for k in ('v', 'w', 'b', 'c', 'p', 'm'):
            r[k + 'buf'], r[k + 'cap'] = None, 0
        self._obj_dirty = self._prev_dirty = True
        self._res = r
        self._shadow_dirty = True
        self._heights_dirty = True
        # default texture slot 0: plain grey
        grey = QImage(m3.TEX, m3.TEX, QImage.Format.Format_RGBA8888)
        grey.fill(QColor(150, 150, 150))
        entries = [QRhiTextureUploadEntry(i, 0, QRhiTextureSubresourceUploadDescription(grey)) for i in range(3)]
        for slot, faces_ in self._all_tex:      # textures made before the GPU resources had to be made again
            entries += self._layer_entries(slot, faces_)
        rub = rhi.nextResourceUpdateBatch()
        desc = QRhiTextureUploadDescription()
        desc.setEntries(entries)
        rub.uploadTexture(r['tex'], desc)
        rub.generateMips(r['tex'])
        r['mvbuf'] = r['mibuf'] = None
        self._lib, self._lib_check, self._model_draws = None, True, []     # new GPU resources: upload them again
        self._tex_job = None
        cb.resourceUpdate(rub)
        self._lut_dirty = True
        self._geo_dirty = True

    @staticmethod
    def _bindings(r):
        return [
            QRhiShaderResourceBinding.uniformBuffer(0, VS | FS, r['ubuf']),
            QRhiShaderResourceBinding.sampledTexture(1, VS | FS, r['lut'], r['near']),
            QRhiShaderResourceBinding.sampledTexture(2, FS, r['tex'], r['smp']),
            QRhiShaderResourceBinding.sampledTexture(3, FS, r['shadow_tex'], r['cmp']),
            QRhiShaderResourceBinding.sampledTexture(4, FS, r['heights'], r['near']),
            QRhiShaderResourceBinding.sampledTexture(5, FS, r['mtex'], r['smp']),
            QRhiShaderResourceBinding.sampledTexture(6, FS, r['atlas'], r['clamp']),
            QRhiShaderResourceBinding.sampledTexture(7, FS, r['cap'], r['near']),
        ]

    @staticmethod
    def _model_texture(rhi, lib):
        T = QRhiTexture
        tex = rhi.newTextureArray(T.Format.RGBA8, lib.layers if lib else 1,
                                  QSize(lib.tex_size, lib.tex_size) if lib else QSize(4, 4), 1,
                                  T.Flag.MipMapped | T.Flag.UsedWithGenerateMips | T.Flag.sRGB)
        if not tex.create():
            raise RuntimeError('out of graphics memory for the object models')
        return tex

    def models_changed(self):
        """The model library was loaded, built again or dropped (gui/models3d): use it from the next frame."""
        self._lib_check = True
        self.update()

    def _install_models(self, rhi, rub, lib):
        """Put a model library on the GPU (or take it off, lib None) and mesh the objects again to use it."""
        r = self._res
        r['mvbuf'] = r['mibuf'] = None
        r['mtex'] = self._model_texture(rhi, lib)
        if lib:
            B = QRhiBuffer
            r['mvbuf'] = rhi.newBuffer(B.Type.Immutable, B.UsageFlag.VertexBuffer, len(lib.vertices))
            r['mibuf'] = rhi.newBuffer(B.Type.Immutable, B.UsageFlag.IndexBuffer, len(lib.indices))
            if not (r['mvbuf'].create() and r['mibuf'].create()):
                raise RuntimeError('out of graphics memory for the object models')
            rub.uploadStaticBuffer(r['mvbuf'], 0, lib.vertices)
            rub.uploadStaticBuffer(r['mibuf'], 0, lib.indices)
            self._tex_job = [lib, 0]      # texture layers follow a batch per frame (_model_layers)
        r['srb'].setBindings(self._bindings(r))
        r['srb'].create()
        had = self._lib is not None
        self._lib = None                  # objects stay icons and boxes until the textures are all there
        self._model_draws = []            # their model numbers belong to the old library
        if had and self.isl:
            QTimer.singleShot(0, lambda: self.edited((), objects=True))

    def _model_layers(self, rub):
        """Upload the next batch of the model library's texture layers; with the last one, start drawing the models.
        Spread over frames so that opening the 3D view does not stall (about 800 layers, 50 MB)."""
        lib, first = self._tex_job
        size = lib.tex_size * lib.tex_size * 4
        data = memoryview(lib.textures)
        last = min(lib.layers, first + MODEL_LAYERS_PER_FRAME)
        desc = QRhiTextureUploadDescription()
        desc.setEntries([QRhiTextureUploadEntry(i, 0, QRhiTextureSubresourceUploadDescription(
            data[i * size:(i + 1) * size], size)) for i in range(first, last)])
        rub.uploadTexture(self._res['mtex'], desc)
        if last < lib.layers:
            self._tex_job[1] = last
            return self.update()
        rub.generateMips(self._res['mtex'])
        self._tex_job = None
        self._lib = lib
        if self.isl:
            QTimer.singleShot(0, lambda: self.edited((), objects=True))

    @staticmethod
    def _layer_entries(slot, faces):
        out = []
        for i, data in enumerate(faces):
            img = QImage(data, m3.TEX, m3.TEX, QImage.Format.Format_RGBA8888).copy()
            out.append(QRhiTextureUploadEntry(slot * 3 + i, 0, QRhiTextureSubresourceUploadDescription(img)))
        return out

    def _pipeline(self, rhi, name, srb, rpd, layout, depth=True, cull=None, blend=False, samples=None, bias=False,
                  depth_op=None, vert=None):
        ps = rhi.newGraphicsPipeline()
        ps.setShaderStages([QRhiShaderStage(QRhiShaderStage.Type.Vertex, shader((vert or name) + '.vert')),
                            QRhiShaderStage(QRhiShaderStage.Type.Fragment, shader(name + '.frag'))])
        ps.setVertexInputLayout(layout or QRhiVertexInputLayout())
        ps.setShaderResourceBindings(srb)
        ps.setRenderPassDescriptor(rpd)
        ps.setSampleCount(self.sampleCount() if samples is None else samples)
        ps.setDepthTest(depth)
        ps.setDepthWrite(depth and not blend)
        if depth_op is not None:
            ps.setDepthOp(depth_op)
        if cull is not None:
            ps.setCullMode(cull)
        if bias:
            ps.setDepthBias(2)
            ps.setSlopeScaledDepthBias(2.0)
        if blend:
            tb = QRhiGraphicsPipeline.TargetBlend()
            tb.enable = True
            tb.srcColor = QRhiGraphicsPipeline.BlendFactor.SrcAlpha
            tb.dstColor = QRhiGraphicsPipeline.BlendFactor.OneMinusSrcAlpha
            tb.srcAlpha = QRhiGraphicsPipeline.BlendFactor.One
            tb.dstAlpha = QRhiGraphicsPipeline.BlendFactor.OneMinusSrcAlpha
            ps.setTargetBlends([tb])
        if not ps.create():
            raise RuntimeError(f'could not create the {name} pipeline')
        return ps

    def releaseResources(self):
        self._res = None
        self._rhi = None

    def _uploads(self, rhi, rub):
        r = self._res
        if self._lib_check:
            self._lib_check = False
            lib = md.loaded()
            if lib is not (self._tex_job[0] if self._tex_job else self._lib):
                self._tex_job = None
                try:
                    self._install_models(rhi, rub, lib)
                except RuntimeError as ex:      # not enough graphics memory: objects stay icons and boxes
                    self._show_msg(f'3D view: {ex}')
                    if lib is not None:
                        self._install_models(rhi, rub, None)
        if self._tex_job:
            self._model_layers(rub)
        if self._new_tex:
            entries = []
            for slot, faces in self._new_tex:
                entries += self._layer_entries(slot, faces)
                self._all_tex.append((slot, faces))
            self._new_tex = []
            desc = QRhiTextureUploadDescription()
            desc.setEntries(entries)
            rub.uploadTexture(r['tex'], desc)
            rub.generateMips(r['tex'])
        if self._lut_dirty:
            sub = QRhiTextureSubresourceUploadDescription(bytes(self._lut))
            rub.uploadTexture(r['lut'], QRhiTextureUploadDescription(QRhiTextureUploadEntry(0, 0, sub)))
            self._lut_dirty = False
        if self._geo_dirty:
            self._geo_dirty = False
            counts = []
            for key, attr in (('v', 'opaque'), ('w', 'water')):
                data = b''.join(getattr(m, attr) for m in self.meshes.values())
                counts.append(self._upload_buf(rhi, rub, key, data) // m3.RECORD)
            self._counts = tuple(counts)
            self._shadow_dirty = True
        if self._obj_dirty:
            self._obj_dirty = False
            om = self.objects
            nb = nc = 0
            self._model_draws = []
            if om is not None:
                nb = self._upload_buf(rhi, rub, 'b', om.boxes) // m3.BOX
                nc = self._upload_buf(rhi, rub, 'c', om.cards) // m3.CARD
                if om.models and self._lib is not None and r['mvbuf'] is not None:
                    off = 0
                    for m, data in om.models:
                        self._model_draws.append((m, off, len(data) // md.INSTANCE.size))
                        off += len(data)
                    self._upload_buf(rhi, rub, 'm', b''.join(d for _, d in om.models))
                img = QImage(om.atlas, m3.ATLAS, m3.ATLAS, QImage.Format.Format_RGBA8888).copy()
                rub.uploadTexture(r['atlas'], img)
                rub.generateMips(r['atlas'])
            self._obj_counts = (nb, nc)
        if self._prev_dirty:
            self._prev_dirty = False
            self._prev_count = self._upload_buf(rhi, rub, 'p', self._previews) // GHOST.size
        if self._cap_dirty and self.isl and self.cut < 127:
            self._cap_dirty = False
            data, w, d = m3.cut_layer(self.isl, self.zone, self.cut)
            w, d = min(w, 2048), min(d, 2048)
            sub = QRhiTextureSubresourceUploadDescription(data)
            sub.setSourceSize(QSize(w, d))
            rub.uploadTexture(r['cap'], QRhiTextureUploadDescription(QRhiTextureUploadEntry(0, 0, sub)))
        if self._heights_dirty and self.isl:
            self._heights_dirty = False
            isl = self.isl
            x0, z0, x1, z1 = self.zone.box
            w, d = min(2048, x1 - x0 + 1), min(2048, z1 - z0 + 1)
            from gui.maprender import _region_bytes
            px, pz = x0 - isl.x0, z0 - isl.z0
            data = bytes(_region_bytes(isl.floor_h, isl.width, px, pz, px + w, pz + d))
            sub = QRhiTextureSubresourceUploadDescription(data)
            sub.setSourceSize(QSize(w, d))
            rub.uploadTexture(r['heights'], QRhiTextureUploadDescription(QRhiTextureUploadEntry(0, 0, sub)))

    def sun_dir(self):
        """Unit vector towards the sun, from its compass bearing and height (degrees)."""
        az, el = math.radians(self.sun_azimuth), math.radians(self.sun_elevation)
        return (math.cos(el) * math.sin(az), math.sin(el), -math.cos(el) * math.cos(az))

    def _light_matrix(self, rhi):
        """Sun's view-projection covering the zone (zone-local coordinates)."""
        x0, z0, x1, z1 = self.zone.box
        w, d = x1 - x0 + 1, z1 - z0 + 1
        sun = self.sun_dir()
        c = QVector3D(w / 2, 48, d / 2)
        view = QMatrix4x4()
        up = QVector3D(0, 1, 0) if abs(sun[1]) < 0.98 else QVector3D(0, 0, 1)
        view.lookAt(c + QVector3D(*sun) * 1000.0, c, up)
        pts = [view.map(QVector3D(x, y, z)) for x in (0, w) for y in (0, 128) for z in (0, d)]
        xs, ys, zs = [p.x() for p in pts], [p.y() for p in pts], [p.z() for p in pts]
        proj = QMatrix4x4()
        proj.ortho(min(xs), max(xs), min(ys), max(ys), -max(zs) - 2, -min(zs) + 2)
        return rhi.clipSpaceCorrMatrix() * proj * view

    def _upload_buf(self, rhi, rub, key, data):
        """Put instance data into vertex buffer `key` (grown when needed). Returns the byte count."""
        r = self._res
        if data:
            if len(data) > r[key + 'cap']:
                cap = max(1 << 16, int(len(data) * 1.4))
                buf = rhi.newBuffer(QRhiBuffer.Type.Static, QRhiBuffer.UsageFlag.VertexBuffer, cap)
                if not buf.create():
                    raise RuntimeError('out of graphics memory')
                r[key + 'buf'], r[key + 'cap'] = buf, cap
            rub.uploadStaticBuffer(r[key + 'buf'], 0, data)
        return len(data)

    def _frame(self, rhi, aspect, now):
        cam = self.cam
        view, proj = cam.view(), cam.proj(aspect)
        vp = rhi.clipSpaceCorrMatrix() * proj * view
        inv, _ = vp.inverted()
        if self._light is None:
            self._light = self._light_matrix(rhi)
        ex, ey, ez = cam.eye()
        x0, z0, x1, z1 = self.zone.box
        flags = (0 if rhi.isYUpInFramebuffer() else 1) + (2 if rhi.isClipDepthZeroToOne() else 0)
        sun, top, hor, ground, exposure = self._sky()
        vec = [
            (ex, ey, ez, now),
            self.sun_dir() + (0.85 if self.shadows else 0.0,),
            sun + (exposure,),
            top + (1.0,),
            hor + (0.00045,),
            ground + (self.cut + 1.0,),
            (float(self.origin[0]), float(self.origin[1]), self.sea_y, 1.0 if self.animate else 0.0),
            (1.0 / SHADOW, float(flags), float(x1 - x0 + 1), float(z1 - z0 + 1)),
        ]
        data = struct.pack('<48f', *vp.data(), *inv.data(), *self._light.data())
        data += struct.pack('<32f', *(v for t in vec for v in t))
        return data

    def _draw_models(self, cb, lod):
        """One instanced draw per model in use: detail level lod (0 detailed, -1 the lightest)."""
        r = self._res
        U32 = cb.IndexFormat.IndexUInt32
        for m, off, count in self._model_draws:
            first, n, base = self._lib.models[m][1][lod]
            cb.setVertexInput(0, [(r['mvbuf'], 0), (r['mbuf'], off)], r['mibuf'], 0, U32)
            cb.drawIndexed(n, count, first, base)

    def render(self, cb):
        r = self._res
        rhi = self.rhi()
        if r is None or rhi is None:
            return
        now = self._clock.elapsed() / 1000.0
        dt = min(0.1, max(0.0, now - self._last))
        self._last = now
        from PySide6.QtWidgets import QApplication
        moving = self._fly(dt, bool(QApplication.keyboardModifiers() & Qt.ShiftModifier))
        if self.turntable and not self._drag:
            self.cam.set_goal(yaw=self.cam.goal_values()[1] + dt * 0.1)
        moving = self.cam.step(dt) or moving or self.turntable
        rub = rhi.nextResourceUpdateBatch()
        size = self.renderTarget().pixelSize()
        w, h = max(1, size.width()), max(1, size.height())
        if self.zone is None:
            cb.beginPass(self.renderTarget(), QColor(24, 30, 40), QRhiDepthStencilClearValue(1.0, 0), rub)
            cb.endPass()
            return
        self._uploads(rhi, rub)
        rub.updateDynamicBuffer(r['ubuf'], 0, self._frame(rhi, w / h, now))
        n, nw = self._counts
        if self._shadow_dirty and n and self.shadows and not self.loading:
            self._shadow_dirty = False
            cb.beginPass(r['shadow_rt'], QColor(0, 0, 0, 0), QRhiDepthStencilClearValue(1.0, 0), rub)
            cb.setGraphicsPipeline(r['shadow'])
            cb.setViewport(QRhiViewport(0, 0, SHADOW, SHADOW))
            cb.setShaderResources(r['shadow_srb'])
            cb.setVertexInput(0, [(r['vbuf'], 0)])
            cb.draw(6, n)
            nb = self._obj_counts[0] if self.show_objects else 0
            if nb:
                cb.setGraphicsPipeline(r['boxshadow'])
                cb.setShaderResources(r['shadow_srb'])
                cb.setVertexInput(0, [(r['bbuf'], 0)])
                cb.draw(36, nb)
            if self.show_objects and self._model_draws:
                cb.setGraphicsPipeline(r['modelshadow'])
                cb.setShaderResources(r['shadow_srb'])
                self._draw_models(cb, -1)
            cb.endPass()
            rub = None
        cb.beginPass(self.renderTarget(), QColor(140, 170, 210), QRhiDepthStencilClearValue(1.0, 0), rub)
        cb.setViewport(QRhiViewport(0, 0, w, h))
        cb.setGraphicsPipeline(r['sky'])
        cb.setShaderResources(r['srb'])
        cb.draw(3)
        if n and r['vbuf'] is not None:
            cb.setGraphicsPipeline(r['terrain'])
            cb.setShaderResources(r['srb'])
            cb.setVertexInput(0, [(r['vbuf'], 0)])
            cb.draw(6, n)
        if self.cut < 127:
            cb.setGraphicsPipeline(r['capps'])
            cb.setShaderResources(r['srb'])
            cb.draw(6)
        nb, nc = self._obj_counts if self.show_objects else (0, 0)
        if nb:
            cb.setGraphicsPipeline(r['boxes'])
            cb.setShaderResources(r['srb'])
            cb.setVertexInput(0, [(r['bbuf'], 0)])
            cb.draw(36, nb)
        if nc:
            cb.setGraphicsPipeline(r['cards'])
            cb.setShaderResources(r['srb'])
            cb.setVertexInput(0, [(r['cbuf'], 0)])
            cb.draw(6, nc)
        if self.show_objects and self._model_draws:
            cb.setGraphicsPipeline(r['models'])
            cb.setShaderResources(r['srb'])
            self._draw_models(cb, 0)
        if self.ocean:
            cb.setGraphicsPipeline(r['ocean'])
            cb.setShaderResources(r['srb'])
            cb.draw(6, 2)
        if nw and r['wbuf'] is not None:
            cb.setGraphicsPipeline(r['water'])
            cb.setShaderResources(r['srb'])
            cb.setVertexInput(0, [(r['wbuf'], 0)])
            cb.draw(6, nw)
        if self._prev_count and r['pbuf'] is not None:
            for key in ('ghostx', 'ghost'):
                cb.setGraphicsPipeline(r[key])
                cb.setShaderResources(r['srb'])
                cb.setVertexInput(0, [(r['pbuf'], 0)])
                cb.draw(36, self._prev_count)
        cb.endPass()
        if self.labels.items and (moving or self._labels_cam != (tuple(self.cam.target), self.cam.yaw,
                                                                 self.cam.pitch, self.cam.dist, w, h)):
            self._labels_cam = (tuple(self.cam.target), self.cam.yaw, self.cam.pitch, self.cam.dist, w, h)
            self.labels.update()
        if self._was_moving and not moving:
            QTimer.singleShot(0, self.rehover)      # the camera stopped: the pointer is over something else now
        self._was_moving = moving
        if moving or self._keys or self.loading or (self.animate and nw):
            self.update()
