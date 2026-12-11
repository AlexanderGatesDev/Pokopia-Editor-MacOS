"""Game models for the 3D view's placed objects.

data/object_models.json (shipped) says which game model each item uses: matched by comparing renders of every model
with the item icons (the most placed items checked by eye). The models themselves are built from the user's own game
files by pokopia_models.build() into models_dir() (never shipped): models.bin (vertices then indices), textures.bin
(texture layers), models.json (each model's size and detail levels, and the stamp of what they were built from).
Without them the 3D view draws placed objects as icon cards and boxes.
"""
import json
import math
import os
import struct
import sys
import threading
import zlib

from gui import packaged_data_dir

HERE = getattr(sys, '_MEIPASS', None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, 'data')
VERTEX = 28                  # position 3f, normal 3 x u8 + paint parts, uv 2f, texture layer u16 + paint mask u16
# base point (footprint centre, bottom), cos / sin of the turn, tint rgba, then the colour of paint parts 1-3 (sRGB; alpha 0 =
# the item's own colour)
INSTANCE = struct.Struct('<3f2f4B4B4B4B')
NO_PAINT = (0, 0, 0, 0)
# an object's direction (0 south, 1 east, 2 north, 3 west) turns its model by this many degrees
FACING = (0.0, 270.0, 180.0, 90.0)
FILES = ('models.bin', 'textures.bin', 'models.json')


def models_dir():
    """Keep models alongside packaged settings, or in models_cache in a source checkout."""
    if os.environ.get('POKOPIA_MODELS'):
        return os.environ['POKOPIA_MODELS']
    if getattr(sys, 'frozen', False):
        return os.path.join(packaged_data_dir(), 'models')
    return os.path.join(HERE, 'models_cache')


class Library:
    __slots__ = ('items', 'models', 'keys', 'vertices', 'indices', 'tex_size', 'layers', 'textures', 'stamp',
                 'romfs')

    def __init__(self, folder):
        with open(os.path.join(DATA, 'object_models.json'), encoding='utf-8') as f:
            match = json.load(f)['items']
        with open(os.path.join(folder, 'models.json'), encoding='utf-8') as f:
            doc = json.load(f)
        models = doc['models']
        self.stamp, self.romfs = doc.get('stamp', ''), doc.get('romfs')
        self.keys = sorted(models)
        index = {k: i for i, k in enumerate(self.keys)}
        # model index -> (size, [(first index, index count, first vertex) per detail level])
        self.models = [(models[k]['size'], [tuple(l) for l in models[k]['lods']]) for k in self.keys]
        # item -> (model index, extra turn in degrees)
        self.items = {int(it): (index[v[0]], float(v[1])) for it, v in match.items() if v[0] in index}
        with open(os.path.join(folder, 'models.bin'), 'rb') as f:
            magic, nv, ni = struct.unpack('<4sII', f.read(12))
            if magic != b'PKM1':
                raise ValueError('models.bin is not a model file')
            self.vertices = f.read(nv * VERTEX)
            self.indices = f.read(ni * 4)
        if len(self.vertices) != nv * VERTEX or len(self.indices) != ni * 4:
            raise ValueError('models.bin is cut short')
        with open(os.path.join(folder, 'textures.bin'), 'rb') as f:
            magic, self.tex_size, self.layers = struct.unpack('<4sII', f.read(12))
            if magic != b'PKT1':
                raise ValueError('textures.bin is not a texture file')
            self.textures = zlib.decompress(f.read())

    def instance(self, o, ox, oz):
        """(model index, instance bytes) for a placed object, or None if its item has no model."""
        hit = self.items.get(o.item)
        if hit is None:
            return None
        m, extra = hit
        x0, z0, x1, z1 = o.box
        a = math.radians(FACING[o.dir & 3] + extra)
        return m, INSTANCE.pack((x0 + x1 + 1) / 2 - ox, o.y, (z0 + z1 + 1) / 2 - oz, math.cos(a), math.sin(a),
                                255, 255, 255, 255, *paint_rgba(o.extra))


_SWATCH = {}


def paint_rgba(extra):
    """12 bytes: the colour of each paint part of a placed object (its "extra" word), alpha 0 where it keeps the item's
    own colour. Patterns are not drawn: they keep the own colour too. Only the first colour is drawn: in game
    (2026-12-10) parts 2 and 3 do not use the 18 paint colours (a chair's part 2 = 3 showed light grey, not blue; a
    protruding wall's part 2 = 8 showed ochre, not purple), so they keep the item's own colour here. Kit roofs carry
    a part 2 above 18 (0x180c), which no paint has: those keep their own colour entirely."""
    if not extra & 0xFF or (extra >> 8 & 0x1F) > 18 or (extra >> 13 & 0x1F) > 18:
        return NO_PAINT * 3
    if not _SWATCH:
        import pokopia_island as pi
        for k, (_, sw) in pi.PAINT_COLORS.items():
            _SWATCH[k] = (int(sw[1:3], 16), int(sw[3:5], 16), int(sw[5:7], 16), 255)
    return _SWATCH.get(extra & 0xFF, NO_PAINT) + NO_PAINT * 2


_LIB = None
_ERR = None
_LOCK = threading.Lock()


def built():
    """True when models have been built (they may be out of date: see stale())."""
    return all(os.path.isfile(os.path.join(models_dir(), n)) for n in FILES)


def built_stamp():
    try:
        with open(os.path.join(models_dir(), 'models.json'), encoding='utf-8') as f:
            return json.load(f).get('stamp', '')
    except (OSError, ValueError):
        return ''


def stale(romfs):
    """True when models built from romfs now would differ from the ones there (new game update, new item list)."""
    import pokopia_models as pm
    return built_stamp() != pm.stamp(romfs)


def library():
    """The Library (loading it the first time: about half a second), or None if not built or unreadable."""
    global _LIB, _ERR
    with _LOCK:
        if _LIB is None and _ERR is None and built():
            try:
                _LIB = Library(models_dir())
            except (OSError, ValueError, KeyError, zlib.error, struct.error) as ex:
                _ERR = str(ex) or ex.__class__.__name__
        return _LIB


def loaded():
    """The Library if it is already in memory (never loads)."""
    return _LIB


def reset():
    """Forget the loaded Library (after a build): the next library() reads the new files."""
    global _LIB, _ERR
    with _LOCK:
        _LIB, _ERR = None, None


def error():
    return _ERR
