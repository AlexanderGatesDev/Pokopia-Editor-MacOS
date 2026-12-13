"""Editable islands (G00/STGDAT##.BIN): terrain blocks, placed objects, habitats and the separate areas in each file.

Island file layout (decompressed; addresses below are for 2.0.x, see pokopia_extras.STAGE_FORMATS for 3.0.0):
- 0x58571B  64 x 64 u16 chunk map (chunk index = cz * 64 + cx -> storage slot, 0xFFFF = no chunk). Chunk = 32 x 32 columns.
- 0x58771F  i32 count of placed-object records in use (record 0 is an empty dummy).
- 0x587723  placed-object pool, 0xC8000 x 16 bytes: u32 link, u32 location, u32 state, u32 extra.
            location = variation (12 bits) | flag << 12 | x << 13 | y << 18 | z << 25 | direction << 30 (x, z inside the chunk)
                       direction: the side the object faces, 0 = south (+z), 1 = east (+x), 2 = north, 3 = west
                       (sofas and chairs face their tables that way in real saves, 2026-11-30)
            state    = kind (4 bits) | handle << 4 (20 bits) | flags << 24
            extra    = paint (8 bits) | part 2 colour (5 bits) << 8 | part 3 colour (5 bits) << 13 | other flags above.
                       The same fields as a bag item's paint (bits 13-30 of a bag slot), shifted down: values seen in
                       real saves fit them (pattern 127 on a chest, part 2 colour 24 on roofs). Untested in game.
            link     = index of the previous record in the same chunk, 0xFFFFFFFF for the first one.
            The game loads handle h < count from record points[h] when that index is below the count too
            (confirmed in game 2026-11-18: records whose handle was not below the count did not appear).
            Removed objects leave a hole in place: variation 0 and a handle at or above the count; the record
            past the count keeps the freed handle. Records are never moved.
- 0x1207723 handle table, 0xC8000 x u32: (record index << 12) | chunk index (chunk 0 for free handles).
- 0x4C0640  habitats, 924 x 26 bytes: i16 min xyz, max xyz, home xyz, u32 habitat type, 4 bytes. Habitat uid = 101 + row.
- 0x23FFEDC voxel grid, one 32 x 128 x 32 block of 3-byte cells per slot, index (y * 1024 + z * 32 + x).
            cell = block id (11 bits) | flags << 11. 0 = air, 1 = bedrock (y = 0), 0x7FF = space taken by a placed object.
            Flag 0x200 marks cells the player placed. Liquids keep their fill level (0x1F = full) in the low flag bits.
            Some objects (fences, roofs, partitions...) fill their space with a dedicated collision block id instead of 0x7FF.

Block ids are named through data/blocks.bin (tools/extract_block_table.py), placed objects through data/map_parts.bin.
Writes keep the 0x124-byte header and update the compressed length at 0x10, like the game does.
"""
import array
import os
import struct
import sys
import zlib
from collections import Counter

import pokopia_extras as px
import pokopia_save as ps

HERE = getattr(sys, '_MEIPASS', None) or os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'data')

VERSION = px.STAGE_VERSION
HEADER = px.STAGE_HEADER
DATA_SIZE = px.STAGE_SIZE
CHUNK_MAP = px.STAGE_FORMATS[VERSION].chunk_map
PART_COUNT = px.STAGE_FORMATS[VERSION].part_count
PART_POOL = px.STAGE_FORMATS[VERSION].part_pool
PART_CAP = px.STAGE_PART_CAPACITY
POINTS = px.STAGE_FORMATS[VERSION].points
HABITATS = px.STAGE_FORMATS[VERSION].habitats
HABITAT_SIZE = 26
HABITAT_CAP = 924
GRID = px.StageMap.GRID
CHUNK_BYTES = 0x20000 * 3
PLANE = 1024 * 3
ZERO_PLANE = bytes(PLANE)

AIR, BEDROCK, OBJECT = 0, 1, 0x7FF
ID_MASK = 0x7FF
PLAYER = 0x200 << 11          # "placed by the player" cell flag
FREE_LINK = 0xFFFFFFFF
NO_DATA = 255
SEA_LEVEL = 31
COMPRESS_LEVEL = 9            # smaller than the game's own file; the game reads any zlib stream
FILL_LIMIT = 100000           # most columns one bucket fill may change
LAYER_FILL_LIMIT = 60000      # most cells one bucket fill on a single layer may change
FRONT = ((0, 1), (1, 0), (0, -1), (-1, 0))   # (dx, dz) an object facing each direction looks towards
DIR_NAMES = ('south', 'east', 'north', 'west')

# paint on placed objects (the "extra" word), same numbering as bag items
PAINT_MASK = 0xFF | 0x1F << 8 | 0x1F << 13
PAINT_COLORS = getattr(ps, 'PAINT_COLORS', None) or {   # number: (name on the paint balloon, swatch)
    1: ('white', '#f2f2ee'), 2: ('red', '#e0302c'), 3: ('blue', '#2f5fe0'), 4: ('yellow', '#f2c81e'),
    5: ('green', '#3aa83c'), 6: ('aquamarine', '#2fc4a2'), 7: ('orange', '#f2802a'), 8: ('purple', '#8a4ad8'),
    9: ('brown', '#8a5530'), 10: ('cyan', '#30c0e8'), 11: ('rose', '#d8345a'), 12: ('lime', '#9cd832'),
    13: ('beige', '#e0c896'), 14: ('plum', '#7a2a5c'), 15: ('navy', '#1e2e78'), 16: ('black', '#222226'),
    17: ('gray', '#8c8c94'), 18: ('pink', '#f48ac8'),
}


def unpack_paint(extra):
    """(paint, part 2, part 3) of a placed object's extra word; 0 = the item's own colour."""
    return extra & 0xFF, extra >> 8 & 0x1F, extra >> 13 & 0x1F


def pack_paint(paint, part2, part3):
    if not (0 <= paint <= 181 and 0 <= part2 <= 29 and 0 <= part3 <= 29):
        raise EditError(f'Paint out of range: {paint}, {part2}, {part3}')
    return paint | part2 << 8 | part3 << 13


def paint_label(v):
    if not v:
        return 'own colour'
    if v in PAINT_COLORS:
        return PAINT_COLORS[v][0]
    return f'pattern {v}' if v >= 32 else f'colour {v}'


_DYEABLE = None


def dyeable(item):
    """True if the item takes paint (data/item_paint.bin, tools/extract_item_paint.py). Without that file every item
    counts as dyeable."""
    global _DYEABLE
    if _DYEABLE is None:
        try:
            with open(os.path.join(DATA, 'item_paint.bin'), 'rb') as f:
                _DYEABLE = f.read()
        except OSError:
            _DYEABLE = b''
    if not item:
        return False
    if not _DYEABLE:
        return True
    return item < len(_DYEABLE) and bool(_DYEABLE[item])


def paint_parts(item):
    """How many paint parts a dyeable item has (1-3, from its game model), None if not known, 0 if it can't be dyed."""
    if not dyeable(item):
        return 0
    n = _DYEABLE[item] if item < len(_DYEABLE) else 0
    return n if 1 <= n <= 3 else None

# block kinds (data/blocks.bin)
K_NONE, K_TERRAIN, K_BUILD, K_LIQUID = 0, 1, 2, 3
# cell classes used while scanning
C_AIR, C_SOLID, C_LIQUID, C_OBJECT = 0, 1, 2, 3

_BLOCKS = None


_FLAGS = None
F_NATURAL = 1                 # blocks.bin flag: natural ground (soil, grass, sand, rock), which the game never paints


def _blocks():
    global _BLOCKS, _FLAGS
    if _BLOCKS is None:
        tab, flags = [(0, K_NONE)] * 2048, bytes(2048)
        try:
            with open(os.path.join(DATA, 'blocks.bin'), 'rb') as f:
                b = f.read()
            if len(b) == 2048 * 4:
                tab = [(it, k) for it, k, _ in struct.iter_unpack('<HBB', b)]
                flags = b[3::4]
        except OSError:
            pass
        _BLOCKS, _FLAGS = tab, flags
    return _BLOCKS


def natural_ground(bid):
    """True for soil, grass, sand and rock (and their dry or barren forms)."""
    _blocks()
    return bool(_FLAGS[bid & ID_MASK] & F_NATURAL)


def block_item(bid):
    return _blocks()[bid & ID_MASK][0]


def block_kind(bid):
    return _blocks()[bid & ID_MASK][1]


def block_name(bid):
    bid &= ID_MASK
    if bid == AIR:
        return 'air'
    if bid == BEDROCK:
        return 'bedrock'
    if bid == OBJECT:
        return 'placed object'
    item, kind = _blocks()[bid]
    if kind and item:
        return ps.item_name(item)
    return f'block {bid}'


def paintable_blocks():
    """[(block id, item id, kind)] that the paint tool offers: terrain and building blocks."""
    return [(b, it, k) for b, (it, k) in enumerate(_blocks()) if it and k in (K_TERRAIN, K_BUILD)]


_TAKES_PAINT = None


def takes_paint(bid):
    """True for blocks the game paints: building blocks (walls, floors, pillars, plating), not natural ground (in game
    2026-12-10: paint on field grass shows nothing)."""
    global _TAKES_PAINT
    if _TAKES_PAINT is None:
        _TAKES_PAINT = bytearray(2048)
        for b, _, _ in paintable_blocks():
            _TAKES_PAINT[b] = not natural_ground(b)
    return bool(_TAKES_PAINT[bid & ID_MASK])


def cell_paint(cell):
    """Paint colour 1-18 of a block cell (bits 11-15, building blocks only), 0 for none."""
    if not cell:
        return 0
    n = cell >> 11 & 0x1F
    return n if 1 <= n <= 18 and takes_paint(cell) else 0


PAINT_CELL = 0x1F << 11        # a block cell's paint colour bits

# How painted blocks look. The game's colour table (LINKDATA 32) holds five shades per paint colour; matched against
# in-game screenshots (2026-12-10, rough wall / stone brick wall / iron tiling in all colours): a dark block (iron
# tiling) shows column 4 (PAINT_DEEP), a mid block (stone brick) column 3 (PAINT_MID), a light block (rough wall)
# column 3 x 1.05 mixed with 35 % white (sRGB). Blocks in between blend by the mean linear brightness of their side
# texture; textured blocks (bricks, high contrast) keep the mid shade even when light (stone brick wall in game).
PAINT_MID = {1: 0x8c8782, 2: 0xc8523c, 3: 0x5087b4, 4: 0xe4aa32, 5: 0x3e963c, 6: 0x4b9168, 7: 0xa5781e, 8: 0x86658c,
             9: 0x856b39, 10: 0x64a0c8, 11: 0xbe5787, 12: 0x718939, 13: 0x7b704f, 14: 0x654468, 15: 0x3c5b9a,
             16: 0x505050, 17: 0x646f7e, 18: 0xc86e7d}
PAINT_DEEP = {1: 0xa09182, 2: 0x78160a, 3: 0x143c87, 4: 0x804600, 5: 0x0c5a0f, 6: 0x236940, 7: 0x963200, 8: 0x5a1e50,
              9: 0x55230f, 10: 0x536881, 11: 0x91304e, 12: 0x4b6e0d, 13: 0x785a46, 14: 0x281d3a, 15: 0x0f1e5f,
              16: 0x28231e, 17: 0x495a65, 18: 0x9f5e7a}   # 10 cyan and 18 pink: measured on iron tiling (column 4
                                                         # was 0x3c5a8c, 0xa5584e: too saturated in game)
PAINT_L_DARK, PAINT_L_MID, PAINT_L_LIGHT = 0.02, 0.31, 0.45    # mean linear brightness of iron tiling, brick, rough wall


def _rgb(v):
    return (v >> 16 & 255, v >> 8 & 255, v & 255)


def paint_blend(lum, contrast=0.0):
    """0 (dark block: PAINT_DEEP) .. 1 (mid: PAINT_MID) .. 2 (light: pastel) for a block's side texture: its mean
    linear brightness and its contrast (standard deviation / mean of the brightness; rough wall 0.09, bricks 0.3+)."""
    if lum <= PAINT_L_DARK:
        return 0.0
    if lum <= PAINT_L_MID:
        return (lum - PAINT_L_DARK) / (PAINT_L_MID - PAINT_L_DARK)
    u = 1.0 + min(1.0, (lum - PAINT_L_MID) / (PAINT_L_LIGHT - PAINT_L_MID))
    return min(u, 2.0 - max(0.0, min(1.0, (contrast - 0.12) / 0.13)))


def block_paint_rgb(n, lum, contrast=0.0):
    """sRGB colour of a block painted with colour n (1-18), for its side texture's brightness and contrast."""
    if n not in PAINT_MID:
        return None
    u = paint_blend(lum, contrast)
    mid, deep = _rgb(PAINT_MID[n]), _rgb(PAINT_DEEP[n])
    if u <= 1:
        return tuple(round(d + (m - d) * u) for d, m in zip(deep, mid))
    light = tuple(min(255, m * 1.05) * 0.65 + 255 * 0.35 for m in mid)
    t = u - 1
    return tuple(round(m + (l - m) * t) for m, l in zip(mid, light))


def painted_cell(bid, color):
    """Cell value for a block the player puts, with paint colour `color` (0 = its own colour; blocks that take no
    paint ignore it)."""
    color = color if 1 <= (color or 0) <= 18 and takes_paint(bid) else 0
    return (bid & ID_MASK) | PLAYER | color << 11


def local_to_world(x, z, d, u, v):
    """Cell (u along the width, v along the depth) of an object anchored at (x, z) facing d."""
    if d == 0:
        return x + u, z - v
    if d == 1:
        return x - v, z - u
    if d == 2:
        return x - u, z + v
    return x + v, z + u


def box_of(x, z, d, w, dp):
    """World footprint (x0, z0, x1, z1), inclusive, of a w x dp object anchored at (x, z) facing d."""
    if d == 0:
        return x, z + 1 - dp, x + w - 1, z
    if d == 1:
        return x + 1 - dp, z + 1 - w, x, z
    if d == 2:
        return x + 1 - w, z, x, z + dp - 1
    return x, z, x + dp - 1, z + w - 1


def part_size(var):
    """(item id, width, height, depth) of a placed-object variation."""
    info = px.map_part(var)
    if not info:
        return 0, 1, 1, 1
    return info[1], max(1, info[2]), max(1, info[3]), max(1, info[4])


class EditError(ValueError):
    pass


class PlacedObject:
    __slots__ = ('index', 'handle', 'link', 'var', 'flag12', 'x', 'y', 'z', 'dir', 'kind', 'flags', 'extra',
                 'chunk', 'item', 'w', 'h', 'dp', 'box')

    @property
    def name(self):
        return ps.item_name(self.item) if self.item else f'structure part {self.var}'

    @property
    def paint(self):
        return unpack_paint(self.extra)

    def covers_y(self, y):
        return self.y <= y < self.y + self.h

    def cells(self):
        """(wx, wy, wz, u, v, t) for every cell this object occupies."""
        for u in range(self.w):
            for v in range(self.dp):
                wx, wz = local_to_world(self.x, self.z, self.dir, u, v)
                for t in range(self.h):
                    yield wx, self.y + t, wz, u, v, t


class Habitat:
    __slots__ = ('uid', 'row', 'min', 'max', 'home', 'type', 'tail')

    @property
    def name(self):
        return ps.name_of(ps.HABITAT_NAMES, self.type, 'Habitat')


class Zone:
    """A connected group of chunks: the island itself, the Pokémon Center interior, a Dream Island, a small plot."""
    __slots__ = ('kind', 'title', 'note', 'chunks', 'box', 'objects')

    def __init__(self, kind, title, note, chunks, box, objects):
        self.kind, self.title, self.note, self.chunks, self.box, self.objects = kind, title, note, chunks, box, objects


BEACH = ('palm', 'seashore', 'seashell', 'sea glass', 'seaweed', 'yellow tall grass')
MOUNTAIN = ('red tall grass', 'pointy tree', 'mountain flowers', 'fern', 'cave mushroom')
SKY = ('skyland', 'iron pipe', 'pink tall grass', 'blue-green', 'robust flowers', 'fire hydrant')
PC_ITEMS = ('Pokémon Center counter', 'healing machine', 'Pokémon Center counter')


def decode(blob):
    """The raw island data of an island file (STGDAT): checks the header, unpacks the zlib stream."""
    return px.decode_stage(blob)[1]


class Island:
    def __init__(self, path, area, progress=None):
        self.path, self.area = path, area
        self.name = ps.name_of(ps.AREA_NAMES, area, 'Area')
        with open(path, 'rb') as f:
            self.original = f.read()
        self.layout, raw = px.decode_stage(self.original)
        self.d = bytearray(raw)
        del raw
        self._undo, self._redo, self._op = [], [], []
        self._dirty_cols, self._objs_dirty = set(), False
        self._hab_dirty = self._relearn = False
        self.last_dirty = set()   # columns changed since a view last took them (take_dirty)
        self.cut = 127           # look-inside height: blocks and objects above it are ignored by the surface
        self._read_chunks()
        self._read_objects()
        self._learn_proxies()
        self._scan(progress)
        self._read_habitats()
        self._make_zones()

    # ------------------------------------------------------------------ structure
    def _read_chunks(self):
        self.cmap = list(struct.unpack_from('<4096H', self.d, self.layout.chunk_map))
        alloc = [(i, s) for i, s in enumerate(self.cmap) if s != 0xFFFF]
        if not alloc:
            raise ps.FormatError('Island has no terrain')
        for _, s in alloc:
            if GRID + (s + 1) * CHUNK_BYTES > len(self.d):
                raise ps.FormatError('Island chunk table points outside the file')
        self.alloc = alloc
        self.slot_chunk = {s: i for i, s in alloc}
        cx0, cx1 = min(i & 63 for i, _ in alloc), max(i & 63 for i, _ in alloc)
        cz0, cz1 = min(i >> 6 for i, _ in alloc), max(i >> 6 for i, _ in alloc)
        self.x0, self.z0 = cx0 * 32, cz0 * 32
        self.width, self.height = (cx1 - cx0 + 1) * 32, (cz1 - cz0 + 1) * 32
        self.chunks = len(alloc)

    def has_chunk(self, wx, wz):
        return 0 <= wx < 2048 and 0 <= wz < 2048 and self.cmap[(wz >> 5) * 64 + (wx >> 5)] != 0xFFFF

    def cell_ofs(self, wx, y, wz):
        if not (0 <= wx < 2048 and 0 <= wz < 2048 and 0 <= y < 128):
            return None
        s = self.cmap[(wz >> 5) * 64 + (wx >> 5)]
        if s == 0xFFFF:
            return None
        return GRID + s * CHUNK_BYTES + (y * 1024 + (wz & 31) * 32 + (wx & 31)) * 3

    def get_cell(self, wx, y, wz):
        o = self.cell_ofs(wx, y, wz)
        if o is None:
            return None
        d = self.d
        return d[o] | d[o + 1] << 8 | d[o + 2] << 16

    def cls(self, bid):
        return self.cls_table[bid & ID_MASK]

    # ------------------------------------------------------------------ objects
    def count(self):
        return struct.unpack_from('<i', self.d, self.layout.part_count)[0]

    def _read_objects(self):
        d = self.d
        n = self.count()
        if not 0 < n <= PART_CAP:
            n = 0
        objs = []
        unpack = struct.unpack_from
        pool, points = self.layout.part_pool, self.layout.points
        for i in range(1, n):
            link, loc, st, ex = unpack('<IIII', d, pool + i * 16)
            h = (st >> 4) & 0xFFFFF
            if h >= n:
                continue        # the game skips these (holes, leftovers)
            pt = unpack('<I', d, points + h * 4)[0]
            if pt >> 12 != i:
                continue
            var = loc & 0xFFF
            if not var:
                continue
            o = PlacedObject()
            ch = pt & 0xFFF
            o.index, o.handle, o.link, o.var, o.flag12 = i, h, link, var, (loc >> 12) & 1
            o.x = (ch & 63) * 32 + ((loc >> 13) & 31)
            o.y = (loc >> 18) & 127
            o.z = (ch >> 6) * 32 + ((loc >> 25) & 31)
            o.dir = loc >> 30
            o.kind, o.flags, o.extra, o.chunk = st & 15, st >> 24, ex, ch
            o.item, o.w, o.h, o.dp = part_size(var)
            o.box = box_of(o.x, o.z, o.dir, o.w, o.dp)
            objs.append(o)
        self.objects = objs
        self.by_handle = {o.handle: o for o in objs}
        self._buckets = None
        self._objs_dirty = False
        self.objects_version = getattr(self, 'objects_version', 0) + 1

    def buckets(self):
        """{(chunk x, chunk z) relative to the image: [object, ...]} for fast lookups by area."""
        if self._buckets is None:
            b = {}
            for o in self.objects:
                x0, z0, x1, z1 = o.box
                for bx in range((x0 - self.x0) >> 5, ((x1 - self.x0) >> 5) + 1):
                    for bz in range((z0 - self.z0) >> 5, ((z1 - self.z0) >> 5) + 1):
                        b.setdefault((bx, bz), []).append(o)
            self._buckets = b
        return self._buckets

    def objects_in(self, x0, z0, x1, z1):
        """Objects whose footprint overlaps the world rectangle (inclusive)."""
        b, seen = self.buckets(), set()
        for bx in range((int(x0) - self.x0) >> 5, ((int(x1) - self.x0) >> 5) + 1):
            for bz in range((int(z0) - self.z0) >> 5, ((int(z1) - self.z0) >> 5) + 1):
                for o in b.get((bx, bz), ()):
                    if o.handle not in seen:
                        bx0, bz0, bx1, bz1 = o.box
                        if bx0 <= x1 and bx1 >= x0 and bz0 <= z1 and bz1 >= z0:
                            seen.add(o.handle)
                            yield o

    def set_cut(self, y):
        """Look inside: ignore everything above height y (127 = see everything). Returns the columns whose surface
        changed, an empty set if nothing did, or None when the whole surface was read again."""
        y = max(1, min(127, int(y)))
        if y == self.cut:
            return set()
        old, self.cut = self.cut, y
        if old < y <= old + 8:
            return self._cut_up(old, y)
        if y < old <= y + 8:
            cols = self._cut_down(y)
            if cols is not None:
                for wx, wz in cols:
                    self._scan_column(wx, wz)
                return cols
        self._scan()
        return None

    def _cut_up(self, old, new):
        """Raise the look-inside height: blocks and liquids in the newly shown layers become the surface where they
        are (lower layers first, so the highest wins). Returns the columns that changed."""
        d, CLS, W = self.d, self.cls_table, self.width
        top_h, top_id, floor_h, floor_id = self.top_h, self.top_id, self.floor_h, self.floor_id
        out = set()
        for ci, slot in self.alloc:
            base = GRID + slot * CHUNK_BYTES
            ox, oz = (ci & 63) * 32, (ci >> 6) * 32
            px0, pz0 = ox - self.x0, oz - self.z0
            for yy in range(old + 1, new + 1):
                o = base + yy * PLANE
                pl = d[o:o + PLANE]
                if pl == ZERO_PLANE:
                    continue
                for k in range(1024):
                    j = k * 3
                    bid = (pl[j] | pl[j + 1] << 8) & ID_MASK
                    c = CLS[bid]
                    if c == C_SOLID:
                        p = (pz0 + (k >> 5)) * W + px0 + (k & 31)
                        top_h[p], top_id[p], floor_h[p], floor_id[p] = yy, bid, yy, bid
                    elif c == C_LIQUID:
                        p = (pz0 + (k >> 5)) * W + px0 + (k & 31)
                        top_h[p], top_id[p] = yy, bid
                        if floor_h[p] == NO_DATA:
                            floor_h[p], floor_id[p] = 0, bid
                    else:
                        continue
                    out.add((ox + (k & 31), oz + (k >> 5)))
        return out

    def _cut_down(self, new, most=120000):
        """Columns whose surface lies above the new look-inside height (None if there are too many: reading
        everything again is quicker then)."""
        out = []
        W = self.width
        m = self.top_h.translate(bytes(1 if new < v != NO_DATA else 0 for v in range(256)))
        i = m.find(1)
        while i >= 0:
            out.append((self.x0 + i % W, self.z0 + i // W))
            if len(out) > most:
                return None
            i = m.find(1, i + 1)
        return set(out)

    def visible(self, o):
        return o.y <= self.cut

    def crosses_cut(self, o):
        """True for objects cut through by look-inside (a building whose roof is above the cut)."""
        return self.cut < 127 and o.y <= self.cut < o.y + o.h - 1

    def object_at(self, wx, wz):
        hits = [o for o in self.objects_in(wx, wz, wx, wz) if o.y <= self.cut]
        return max(hits, key=lambda o: (not self.crosses_cut(o), o.y + o.h, -o.w * o.dp)) if hits else None

    def top_at(self, wx, wz):
        """Height of the highest block or object in a column, ignoring look-inside."""
        top = None
        for y in range(127, -1, -1):
            c = self.get_cell(wx, y, wz)
            if c is None:
                break
            if c & ID_MASK:
                top = y
                break
        for o in self.objects_in(wx, wz, wx, wz):
            t = o.y + o.h - 1
            top = t if top is None else max(top, t)
        return top

    def habitat_recipes(self):
        """What each habitat on this island is made of, to rebuild it elsewhere: dicts with type, name, island,
        size and parts [(variation, dx, height above ground, dz, direction, item)]."""
        out = []
        for h in self.habitats:
            x0, y0, z0 = h.min
            x1, y1, z1 = h.max
            parts = []
            for o in self.objects_in(x0, z0, x1, z1):
                if not (x0 <= o.x <= x1 and z0 <= o.z <= z1 and y0 - 1 <= o.y <= y1 + 1):
                    continue
                col = self.column(o.x, o.z)
                g = col[2] + 1 if col else o.y
                parts.append((o.var, o.x - x0, max(0, o.y - g), o.z - z0, o.dir, o.item))
            if not parts:
                continue
            water = any((c := self.column(x, z)) and c[0] != c[2]
                        for x in range(x0 - 1, x1 + 2) for z in range(z0 - 1, z1 + 2))
            heights = {c[2] for x in range(x0, x1 + 1) for z in range(z0, z1 + 1) if (c := self.column(x, z))}
            out.append(dict(type=h.type, name=h.name, island=self.name, w=x1 - x0 + 1, d=z1 - z0 + 1,
                            parts=parts, water=water, uneven=len(heights) > 1))
        return out

    def _learn_proxies(self):
        """Block ids that objects use as collision cells (not terrain), plus a cell template per variation."""
        tab = _blocks()
        cnt = Counter()
        self.templates = {}
        for o in self.objects:
            tpl = {}
            for wx, wy, wz, u, v, t in o.cells():
                c = self.get_cell(wx, wy, wz)
                if c is None:
                    continue
                bid = c & ID_MASK
                if bid == OBJECT or (bid > BEDROCK and not tab[bid][1]):
                    tpl[(u, v, t)] = c
                    if bid != OBJECT:
                        cnt[bid] += 1
            if o.var not in self.templates or len(tpl) > len(self.templates[o.var]):
                self.templates[o.var] = tpl
        self.proxies = set(cnt)
        ct = bytearray(2048)
        for bid, (it, k) in enumerate(tab):
            if k == K_LIQUID:
                ct[bid] = C_LIQUID
            elif bid:
                ct[bid] = C_SOLID
        for bid in self.proxies:
            if not tab[bid][1]:
                ct[bid] = C_OBJECT
        ct[AIR], ct[BEDROCK], ct[OBJECT] = C_AIR, C_SOLID, C_OBJECT
        self.cls_table = bytes(ct)

    # ------------------------------------------------------------------ surface
    def _scan(self, progress=None):
        W, H = self.width, self.height
        self.top_h = bytearray(b'\xff') * (W * H)       # height of the top block (liquid surface or ground)
        self.top_id = array.array('H', bytes(2 * W * H))
        self.floor_h = bytearray(b'\xff') * (W * H)     # height of the ground under any liquid
        self.floor_id = array.array('H', bytes(2 * W * H))
        for n, (ci, s) in enumerate(self.alloc):
            self._scan_chunk(ci, s)
            if progress:
                progress((n + 1) / len(self.alloc))

    def _scan_chunk(self, ci, slot):
        d, CLS, W = self.d, self.cls_table, self.width
        top_h, top_id, floor_h, floor_id = self.top_h, self.top_id, self.floor_h, self.floor_id
        base = GRID + slot * CHUNK_BYTES
        ox, oz = (ci & 63) * 32 - self.x0, (ci >> 6) * 32 - self.z0
        rem = list(range(1024))
        liq = {}
        for y in range(self.cut, -1, -1):
            o = base + y * PLANE
            pl = d[o:o + PLANE]
            if pl == ZERO_PLANE:
                continue
            nxt = []
            for k in rem:
                j = k * 3
                bid = (pl[j] | pl[j + 1] << 8) & ID_MASK
                c = CLS[bid]
                if c == C_SOLID:
                    p = (oz + (k >> 5)) * W + ox + (k & 31)
                    L = liq.get(k)
                    if L:
                        top_h[p], top_id[p] = L
                    else:
                        top_h[p], top_id[p] = y, bid
                    floor_h[p], floor_id[p] = y, bid
                else:
                    if c == C_LIQUID and k not in liq:
                        liq[k] = (y, bid)
                    nxt.append(k)
            rem = nxt
            if not rem:
                break
        for k in rem:
            L = liq.get(k)
            if L:
                p = (oz + (k >> 5)) * W + ox + (k & 31)
                top_h[p], top_id[p] = L
                floor_h[p], floor_id[p] = 0, L[1]

    def _scan_column(self, wx, wz):
        px_, pz = wx - self.x0, wz - self.z0
        if not (0 <= px_ < self.width and 0 <= pz < self.height):
            return
        p = pz * self.width + px_
        self.top_h[p] = self.floor_h[p] = NO_DATA
        self.top_id[p] = self.floor_id[p] = 0
        s = self.cmap[(wz >> 5) * 64 + (wx >> 5)]
        if s == 0xFFFF:
            return
        d, CLS, liq = self.d, self.cls_table, None
        o = GRID + s * CHUNK_BYTES + (self.cut * 1024 + (wz & 31) * 32 + (wx & 31)) * 3
        for y in range(self.cut, -1, -1):
            bid = (d[o] | d[o + 1] << 8) & ID_MASK
            o -= PLANE
            c = CLS[bid]
            if c == C_SOLID:
                if liq:
                    self.top_h[p], self.top_id[p] = liq
                else:
                    self.top_h[p], self.top_id[p] = y, bid
                self.floor_h[p], self.floor_id[p] = y, bid
                return
            if c == C_LIQUID and liq is None:
                liq = (y, bid)
        if liq:
            self.top_h[p], self.top_id[p] = liq
            self.floor_h[p], self.floor_id[p] = 0, liq[1]

    def column(self, wx, wz):
        """(top height, top block, ground height, ground block) or None outside the island."""
        px_, pz = wx - self.x0, wz - self.z0
        if not (0 <= px_ < self.width and 0 <= pz < self.height):
            return None
        p = pz * self.width + px_
        if self.top_h[p] == NO_DATA:
            return None
        return self.top_h[p], self.top_id[p], self.floor_h[p], self.floor_id[p]

    # ------------------------------------------------------------------ habitats & zones
    def _read_habitats(self):
        d, out = self.d, []
        for row in range(HABITAT_CAP):
            o = self.layout.habitats + row * HABITAT_SIZE
            v = struct.unpack_from('<9h', d, o)
            t = struct.unpack_from('<I', d, o + 18)[0]
            if not t:
                continue
            if not (0 <= v[0] <= v[3] < 2048 and 0 <= v[1] <= v[4] < 128 and 0 <= v[2] <= v[5] < 2048 and t < 4096):
                break
            h = Habitat()
            h.uid, h.row, h.min, h.max, h.home, h.type = 101 + row, row, v[0:3], v[3:6], v[6:9], t
            h.tail = bytes(d[o + 22:o + 26])
            out.append(h)
        self.habitats = out

    def _make_zones(self):
        todo, groups = {(i & 63, i >> 6) for i, _ in self.alloc}, []
        while todo:
            stack, g = [todo.pop()], []
            while stack:
                c = stack.pop()
                g.append(c)
                for nb in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
                    if nb in todo:
                        todo.remove(nb)
                        stack.append(nb)
            groups.append(g)
        groups.sort(key=len, reverse=True)
        names = {}
        for o in self.objects:
            names.setdefault((o.x >> 5, o.z >> 5), Counter())[o.name] += 1
        zones = []
        for n, g in enumerate(groups):
            gs = set(g)
            cnt = Counter()
            for c in g:
                cnt.update(names.get(c, {}))
            xs, zs = [c[0] for c in g], [c[1] for c in g]
            box = (min(xs) * 32, min(zs) * 32, (max(xs) + 1) * 32 - 1, (max(zs) + 1) * 32 - 1)
            objs = sum(cnt.values())
            text = ' '.join(cnt).lower()
            if n == 0:
                z = Zone('island', self.name, 'The island you explore and build on', gs, box, objs)
            elif any(k in cnt for k in PC_ITEMS) or 'counter' in cnt or (min(xs) >= 56 and min(zs) >= 60):
                z = Zone('center', 'Pokémon Center interior', 'Pokémon Center rooms, stored far from the island',
                         gs, box, objs)
            elif len(g) >= 16:
                z = Zone('dream', 'Dream Island', 'Probably the current Dream Island; replaced on your next visit',
                         gs, box, objs)
            else:
                biome = max((sum(k in text for k in BEACH), 'Beach'), (sum(k in text for k in MOUNTAIN), 'Mountain'),
                            (sum(k in text for k in SKY), 'Skyland'))
                title = f'{biome[1]} plot' if biome[0] else 'Small plot'
                z = Zone('plot', title, 'Small scenery plot, not reachable on foot', gs, box, objs)
            zones.append(z)
        self.zones = zones

    def zone_at(self, wx, wz):
        c = (wx >> 5, wz >> 5)
        return next((z for z in self.zones if c in z.chunks), None)

    def main_box(self):
        return self.zones[0].box

    # ------------------------------------------------------------------ journal
    def _put(self, ofs, data):
        old = bytes(self.d[ofs:ofs + len(data)])
        if old == data:
            return
        self._op.append((ofs, old, bytes(data)))
        self.d[ofs:ofs + len(data)] = data
        if ofs >= GRID:
            self._mark_cell_ofs(ofs)
        elif self.layout.part_count <= ofs < self.layout.points + PART_CAP * 4:
            self._objs_dirty = True

    def _mark_range(self, ofs, n):
        """Something changed at [ofs, ofs + n): which columns, objects, habitats need reading again. A whole
        layer or more (a loaded layout) marks every column of the chunks it touches."""
        if ofs < self.layout.habitats + HABITAT_CAP * HABITAT_SIZE and ofs + n > self.layout.habitats:
            self._hab_dirty = True
        if ofs < self.layout.points + PART_CAP * 4 and ofs + n > self.layout.part_count:
            self._objs_dirty = True
        if ofs + n <= GRID:
            return
        if n <= 3:
            return self._mark_cell_ofs(ofs)
        self._relearn = True
        a, b = max(ofs, GRID) - GRID, ofs + n - GRID
        for s in range(a // CHUNK_BYTES, (b - 1) // CHUNK_BYTES + 1):
            ci = self.slot_chunk.get(s)
            if ci is not None:
                cx, cz = (ci & 63) * 32, (ci >> 6) * 32
                self._dirty_cols.update((cx + i, cz + j) for j in range(32) for i in range(32))

    def _mark_cell_ofs(self, ofs):
        rel = ofs - GRID
        s, r = divmod(rel, CHUNK_BYTES)
        ci = self.slot_chunk.get(s)
        if ci is None:
            return
        k = (r // 3) % 1024
        self._dirty_cols.add(((ci & 63) * 32 + (k & 31), (ci >> 6) * 32 + (k >> 5)))

    def set_cell(self, wx, y, wz, value):
        o = self.cell_ofs(wx, y, wz)
        if o is None:
            raise EditError('That spot is outside the island.')
        self._put(o, bytes((value & 255, value >> 8 & 255, value >> 16 & 255)))

    @property
    def edited(self):
        return bool(self._undo)

    @property
    def history(self):
        return [lab for lab, _ in self._undo]

    @property
    def can_redo(self):
        return bool(self._redo)

    def commit(self, label):
        if not self._op:
            return False
        self._undo.append((label, self._op))
        self._op = []
        self._redo.clear()
        self.refresh()
        return True

    def rollback(self):
        for ofs, old, _ in reversed(self._op):
            self.d[ofs:ofs + len(old)] = old
            self._mark_range(ofs, len(old))
        self._op = []
        self.refresh()

    def undo(self):
        if not self._undo:
            return None
        label, op = self._undo.pop()
        for ofs, old, _ in reversed(op):
            self.d[ofs:ofs + len(old)] = old
            self._mark_range(ofs, len(old))
        self._redo.append((label, op))
        self.refresh()
        return label

    def redo(self):
        if not self._redo:
            return None
        label, op = self._redo.pop()
        for ofs, _, new in op:
            self.d[ofs:ofs + len(new)] = new
            self._mark_range(ofs, len(new))
        self._undo.append((label, op))
        self.refresh()
        return label

    def refresh(self):
        """Bring the object list and surface back in step with the raw data. Returns the columns that changed now;
        they also collect in last_dirty until a view takes them, so a refresh made inside an edit, a commit, an
        undo or a redo never hides them from the map."""
        if self._objs_dirty:
            self._read_objects()
        relearn, self._relearn = self._relearn, False
        if relearn:
            self._learn_proxies()          # a loaded layout may hold objects with collision blocks new here
        cols, self._dirty_cols = self._dirty_cols, set()
        for wx, wz in cols:
            self._scan_column(wx, wz)
        if self._hab_dirty:
            self._hab_dirty = False
            self._read_habitats()
        if relearn:
            self._make_zones()
        self.last_dirty |= cols
        return cols

    def take_dirty(self):
        """Every column changed since the last call (for a view to redraw), after a refresh."""
        self.refresh()
        cols, self.last_dirty = self.last_dirty, set()
        return cols

    # ------------------------------------------------------------------ whole layouts
    def load_layout(self, blob):
        """Replace everything on this island (ground, blocks, objects, habitats) with another copy of the same
        island: an island file from another save, a backup, or a saved layout. One undoable edit; commit it after.
        Returns how many bytes changed."""
        layout, raw = px.decode_stage(blob)
        if layout != self.layout:
            raise EditError('That island layout is from a different save format.')
        a, b = layout.chunk_map, layout.chunk_map + 4096 * 2
        if raw[a:b] != self.d[a:b]:
            raise EditError('That layout is from a different island: its shape does not match this one.')
        d, mv, n = self.d, memoryview(raw), 0
        for ofs in range(0, len(d), PLANE):
            new = mv[ofs:ofs + PLANE]
            if d[ofs:ofs + PLANE] != new:
                old = bytes(d[ofs:ofs + PLANE])
                new = bytes(new)
                self._op.append((ofs, old, new))
                d[ofs:ofs + len(new)] = new
                self._mark_range(ofs, len(new))
                n += len(new)
        return n

    def summary(self):
        """Readable lines describing the edits made so far."""
        return [f'{self.name}: {lab}' for lab, _ in self._undo]

    # ------------------------------------------------------------------ writing
    def to_bytes(self):
        if not self.edited:
            return self.original
        comp = zlib.compress(bytes(self.d), COMPRESS_LEVEL)
        length = HEADER + len(comp)
        out = bytearray(self.original)
        out[HEADER:length] = comp
        struct.pack_into('<I', out, 0x10, length)
        return bytes(out)

    def validate(self, blob):
        layout, raw = px.decode_stage(blob)
        if layout != self.layout or raw != self.d:
            raise ps.FormatError(f'Re-encoded {self.name} failed validation, nothing written')

    def changed_on_disk(self):
        try:
            with open(self.path, 'rb') as f:
                return f.read() != self.original
        except OSError:
            return True

    # ------------------------------------------------------------------ terrain edits
    def _top_solid(self, wx, wz):
        """(y, cell) of the ground block of a column, or None."""
        col = self.column(wx, wz)
        if not col:
            return None
        y = col[2]
        c = self.get_cell(wx, y, wz)
        return (y, c) if c is not None else None

    def paint(self, cols, bid, color=0):
        """Replace the ground block of each column (in paint colour `color`, 0 = the block's own). Columns under
        water keep their water. Returns the count."""
        if self.cls(bid) != C_SOLID or bid in (AIR, BEDROCK, OBJECT):
            raise EditError('Pick a terrain or building block to paint with.')
        new = painted_cell(bid, color)
        n = 0
        for wx, wz in cols:
            t = self._top_solid(wx, wz)
            if not t or t[0] == 0:
                continue
            y, c = t
            if c & (ID_MASK | PAINT_CELL) == new & (ID_MASK | PAINT_CELL):
                continue
            self.set_cell(wx, y, wz, new)
            n += 1
        return n

    def recolor(self, cols, color, y=None):
        """Repaint blocks without changing them: the ground block of each column, or the block at height y.
        color 0 = back to the block's own colour. Blocks that take no paint are left alone. Returns the count."""
        color = color if 1 <= (color or 0) <= 18 else 0
        n = 0
        for wx, wz in cols:
            if y is None:
                t = self._top_solid(wx, wz)
                if not t or t[0] == 0:
                    continue
                cy, c = t
            else:
                cy, c = y, self.get_cell(wx, y, wz)
                if c is None or self.cls_table[c & ID_MASK] != C_SOLID:
                    continue
            if not takes_paint(c) or (c & PAINT_CELL) >> 11 == color:
                continue
            self.set_cell(wx, cy, wz, (c & ~PAINT_CELL) | color << 11)
            n += 1
        return n

    def set_liquid(self, cols, bid):
        """Turn the ground block of each column into a full liquid block (a one-deep pool). Returns the count."""
        if self.cls(bid) != C_LIQUID:
            raise EditError('That is not a liquid.')
        n = 0
        for wx, wz in cols:
            t = self._top_solid(wx, wz)
            if not t or t[0] <= 1:
                continue
            y, c = t
            above = self.get_cell(wx, y + 1, wz)
            if above is not None and self.cls_table[above & ID_MASK] == C_OBJECT:
                continue
            self.set_cell(wx, y, wz, bid | (0x21F << 11))
            n += 1
        return n

    def _fill_for(self, wx, y, wz):
        """What an emptied cell becomes: the neighbouring liquid if it touches one, else air."""
        for nx, ny, nz in ((wx, y + 1, wz), (wx + 1, y, wz), (wx - 1, y, wz), (wx, y, wz + 1), (wx, y, wz - 1)):
            c = self.get_cell(nx, ny, nz)
            if c is not None and self.cls_table[c & ID_MASK] == C_LIQUID:
                return c
        return AIR

    def raise_ground(self, cols, bid=None):
        n = 0
        for wx, wz in cols:
            t = self._top_solid(wx, wz)
            if not t or t[0] >= 126:
                continue
            y, c = t
            above = self.get_cell(wx, y + 1, wz)
            if above is None or self.cls_table[above & ID_MASK] in (C_SOLID, C_OBJECT):
                continue
            self.set_cell(wx, y + 1, wz, (bid if bid else c & (ID_MASK | PAINT_CELL)) | PLAYER)
            n += 1
        return n

    def lower_ground(self, cols):
        n = 0
        for wx, wz in cols:
            t = self._top_solid(wx, wz)
            if not t or t[0] <= 1:
                continue
            y, c = t
            above = self.get_cell(wx, y + 1, wz)
            if above is not None and self.cls_table[above & ID_MASK] == C_OBJECT:
                continue          # something stands on it
            self.set_cell(wx, y, wz, self._fill_for(wx, y, wz))
            n += 1
        return n

    def level_ground(self, cols, target, bid=None):
        """Raise or lower each column until its ground is at `target`."""
        n = 0
        for wx, wz in cols:
            for _ in range(64):
                self.refresh()
                t = self._top_solid(wx, wz)
                if not t or t[0] == target:
                    break
                k = self.raise_ground([(wx, wz)], bid) if t[0] < target else self.lower_ground([(wx, wz)])
                if not k:
                    break
                n += k
        return n

    # ------------------------------------------------------------------ single layers (caves, floating islands)
    def put_blocks(self, cols, y, bid, color=0):
        """Put a block (in paint colour `color`, 0 = its own) at height y in each column, whatever is there now
        (air, liquid or another block). Cells taken by placed objects are left alone. Returns the count."""
        if self.cls(bid) != C_SOLID or bid in (AIR, BEDROCK, OBJECT):
            raise EditError('Pick a terrain or building block.')
        if not 1 <= y <= 127:
            raise EditError('Blocks go between Y 1 and Y 127.')
        new = painted_cell(bid, color)
        n = 0
        for wx, wz in cols:
            c = self.get_cell(wx, y, wz)
            if c is None or self.cls_table[c & ID_MASK] == C_OBJECT or \
                    c & (ID_MASK | PAINT_CELL) == new & (ID_MASK | PAINT_CELL):
                continue
            self.set_cell(wx, y, wz, new)
            n += 1
        return n

    def remove_blocks(self, cols, y):
        """Empty height y in each column (blocks and liquids). Blocks with an object standing on them stay, like the
        ground tool does; next to water the hole fills with that water. Returns the count."""
        if y < 1:
            return 0
        n = 0
        for wx, wz in cols:
            c = self.get_cell(wx, y, wz)
            if c is None:
                continue
            k = self.cls_table[c & ID_MASK]
            if k == C_AIR or k == C_OBJECT:
                continue
            if k == C_SOLID:
                above = self.get_cell(wx, y + 1, wz)
                if above is not None and self.cls_table[above & ID_MASK] == C_OBJECT:
                    continue
                self.set_cell(wx, y, wz, self._fill_for(wx, y, wz))
            else:
                self.set_cell(wx, y, wz, AIR)
            n += 1
        return n

    def fill_surface(self, wx, wz, same_height=False, limit=FILL_LIMIT):
        """Bucket fill area: columns joined to (wx, wz) whose ground is the same block, on the same side of the water
        line (and at the same height when asked) and, for a painted block, in the same paint colour.
        Returns (columns, complete); complete is False past the limit."""
        W, H = self.width, self.height
        px_, pz = wx - self.x0, wz - self.z0
        if not (0 <= px_ < W and 0 <= pz < H):
            return [], True
        th, fh, fid = self.top_h, self.floor_h, self.floor_id
        p0 = pz * W + px_
        if th[p0] == NO_DATA:
            return [], True
        bid, wet, h0 = fid[p0], th[p0] != fh[p0], fh[p0]
        get, x0, z0 = self.get_cell, self.x0, self.z0
        paint = (lambda q: (get(x0 + q % W, fh[q], z0 + q // W) or 0) & PAINT_CELL) if takes_paint(bid) else None
        p0_paint = paint(p0) if paint else 0
        seen = bytearray(W * H)
        seen[p0] = 1
        stack, out, N = [p0], [], W * H
        while stack:
            p = stack.pop()
            out.append(p)
            if len(out) > limit:
                return [(self.x0 + q % W, self.z0 + q // W) for q in out], False
            x = p % W
            for q in (p - 1 if x else -1, p + 1 if x < W - 1 else -1, p - W, p + W):
                if 0 <= q < N and not seen[q]:
                    seen[q] = 1
                    if (fid[q] == bid and th[q] != NO_DATA and (th[q] != fh[q]) == wet
                            and (not same_height or fh[q] == h0) and (paint is None or paint(q) == p0_paint)):
                        stack.append(q)
        return [(self.x0 + p % W, self.z0 + p // W) for p in out], True

    def fill_layer(self, wx, y, wz, limit=LAYER_FILL_LIMIT):
        """Bucket fill area on one layer: cells at height y joined to (wx, wz) holding the same block (or air), in
        the same paint colour. Returns (columns, complete)."""
        c = self.get_cell(wx, y, wz)
        if c is None:
            return [], True
        bid = c & ID_MASK
        if self.cls_table[bid] == C_OBJECT:
            return [], True
        key = c & (ID_MASK | PAINT_CELL) if takes_paint(bid) else None
        seen = {(wx, wz)}
        stack, out = [(wx, wz)], []
        get = self.get_cell
        while stack:
            x, z = stack.pop()
            out.append((x, z))
            if len(out) > limit:
                return out, False
            for nb in ((x + 1, z), (x - 1, z), (x, z + 1), (x, z - 1)):
                if nb not in seen:
                    seen.add(nb)
                    cc = get(nb[0], y, nb[1])
                    if cc is not None and (cc & ID_MASK == bid if key is None else cc & (ID_MASK | PAINT_CELL) == key):
                        stack.append(nb)
        return out, True

    def layer_state(self, wx, y, wz):
        """('block' | 'liquid' | 'object' | 'empty', block id) at one cell, or None outside the island."""
        c = self.get_cell(wx, y, wz)
        if c is None:
            return None
        bid = c & ID_MASK
        k = self.cls_table[bid]
        return ({C_SOLID: 'block', C_LIQUID: 'liquid', C_OBJECT: 'object'}.get(k, 'empty'), bid)

    def _chunk_rect(self, x0, z0, x1, z1):
        """(chunk index, slot) for allocated chunks overlapping a world rectangle (inclusive)."""
        out = []
        for cz in range(max(0, z0 >> 5), min(63, z1 >> 5) + 1):
            for cx in range(max(0, x0 >> 5), min(63, x1 >> 5) + 1):
                s = self.cmap[cz * 64 + cx]
                if s != 0xFFFF:
                    out.append((cz * 64 + cx, s))
        return out

    def built_cells(self, x0, z0, x1, z1):
        """[(x, y, z, cell)] for everything built in a world rectangle (all heights): building blocks (walls,
        floors, roads, also those a house kit or a quest put there, which carry no player flag) and any block or
        liquid with the player flag (paths painted into the ground, dug ponds). The island's own ground and water
        are left out, and so are cells taken by placed objects, which bring their own."""
        d, CLS, out = self.d, self.cls_table, []
        build = bytes(1 if k == K_BUILD else 0 for _, k in _blocks())
        for ci, slot in self._chunk_rect(x0, z0, x1, z1):
            base = GRID + slot * CHUNK_BYTES
            ox, oz = (ci & 63) * 32, (ci >> 6) * 32
            ks = [k for k in range(1024) if x0 <= ox + (k & 31) <= x1 and z0 <= oz + (k >> 5) <= z1]
            for y in range(1, 128):
                o = base + y * PLANE
                pl = d[o:o + PLANE]
                if pl == ZERO_PLANE:
                    continue
                for k in ks:
                    j = k * 3
                    cell = pl[j] | pl[j + 1] << 8 | pl[j + 2] << 16
                    bid = cell & ID_MASK
                    c = CLS[bid]
                    if (c == C_SOLID and (build[bid] or cell & PLAYER)) or (c == C_LIQUID and cell & PLAYER):
                        out.append((ox + (k & 31), y, oz + (k >> 5), cell))
        return out

    player_cells = built_cells

    def natural_ground(self, x0, z0, x1, z1):
        """{(x, z): height of the island's own ground} for a world rectangle: the highest solid block that is
        neither a building block nor placed by the player."""
        d, CLS = self.d, self.cls_table
        build = bytes(1 if k == K_BUILD else 0 for _, k in _blocks())
        out = {}
        for ci, slot in self._chunk_rect(x0, z0, x1, z1):
            base = GRID + slot * CHUNK_BYTES
            ox, oz = (ci & 63) * 32, (ci >> 6) * 32
            rem = [k for k in range(1024) if x0 <= ox + (k & 31) <= x1 and z0 <= oz + (k >> 5) <= z1]
            for y in range(127, -1, -1):
                if not rem:
                    break
                o = base + y * PLANE
                pl = d[o:o + PLANE]
                if pl == ZERO_PLANE:
                    continue
                nxt = []
                for k in rem:
                    j = k * 3
                    bid = (pl[j] | pl[j + 1] << 8) & ID_MASK
                    if CLS[bid] == C_SOLID and not pl[j + 2] & 0x10 and not build[bid]:
                        out[(ox + (k & 31), oz + (k >> 5))] = y
                    else:
                        nxt.append(k)
                rem = nxt
        return out

    # ------------------------------------------------------------------ object edits
    def _rec(self, i):
        return struct.unpack_from('<IIII', self.d, self.layout.part_pool + i * 16)

    def _set_rec(self, i, rec):
        self._put(self.layout.part_pool + i * 16, struct.pack('<IIII', *rec))

    def _point(self, h):
        return struct.unpack_from('<I', self.d, self.layout.points + h * 4)[0]

    def _set_point(self, h, v):
        self._put(self.layout.points + h * 4, struct.pack('<I', v))

    def _relink(self, chunks):
        """Rewrite the per-chunk links (previous record in the same chunk) for the given chunks."""
        chunks = set(chunks)
        if not chunks:
            return
        n, last = self.count(), {}
        for i in range(1, n):
            link, loc, st, ex = self._rec(i)
            h = (st >> 4) & 0xFFFFF
            if not loc & 0xFFF or h >= n or self._point(h) >> 12 != i:
                continue
            ch = self._point(h) & 0xFFF
            if ch in chunks:
                want = last.get(ch, FREE_LINK)
                if link != want:
                    self._set_rec(i, (want, loc, st, ex))
                last[ch] = i

    def template_for(self, var):
        return self.templates.get(var)

    def _learn_template(self, var, tpl):
        """Take on an object's cells from a copy (maybe from another island): its collision block ids count as
        object cells here too, not as ground."""
        if var not in self.templates:
            self.templates[var] = dict(tpl)
        tab = _blocks()
        ct = None
        for c in tpl.values():
            bid = c & ID_MASK
            if bid not in (AIR, BEDROCK, OBJECT) and not tab[bid][1] and bid not in self.proxies:
                self.proxies.add(bid)
                ct = ct or bytearray(self.cls_table)
                ct[bid] = C_OBJECT
        if ct is not None:
            self.cls_table = bytes(ct)

    def _cells_of(self, var, x, y, z, d):
        _, w, h, dp = part_size(var)
        for u in range(w):
            for v in range(dp):
                wx, wz = local_to_world(x, z, d, u, v)
                for t in range(h):
                    yield wx, y + t, wz, u, v, t

    def blocked(self, var, x, y, z, d, ignore=(), solid_ok=False):
        """None if the object fits there, else a reason. Cells of objects in `ignore` (handles) count as free;
        with solid_ok, terrain in the way is not a reason (a paste that levels the ground first)."""
        if not (0 <= y and y + part_size(var)[2] <= 128):
            return 'Too high or too low.'
        mine = set()
        for hnd in ignore:
            o = self.by_handle.get(hnd)
            if o:
                mine.update((wx, wy, wz) for wx, wy, wz, *_ in o.cells())
        cells = [(wx, wy, wz) for wx, wy, wz, *_ in self._cells_of(var, x, y, z, d)]
        _, w, h, dp = part_size(var)
        bx0, bz0, bx1, bz1 = box_of(x, z, d, w, dp)
        want = set(cells)
        for o in self.objects_in(bx0, bz0, bx1, bz1):
            if o.handle in ignore or o.y > y + h - 1 or o.y + o.h - 1 < y:
                continue
            if any((wx, wy, wz) in want for wx, wy, wz, *_ in o.cells()):
                return f'It would overlap the {o.name}.'
        for wx, wy, wz in cells:
            c = self.get_cell(wx, wy, wz)
            if c is None:
                return 'Part of it would be outside the island.'
            k = self.cls_table[c & ID_MASK]
            if k == C_SOLID and not solid_ok:
                return 'Something solid is in the way.'
            if k == C_OBJECT and (wx, wy, wz) not in mine:
                return 'Another object is in the way.'
        return None

    def ground_y(self, var, x, z, d):
        """Height an object would stand at: one above the highest ground under its footprint."""
        _, w, h, dp = part_size(var)
        best = None
        for u in range(w):
            for v in range(dp):
                wx, wz = local_to_world(x, z, d, u, v)
                col = self.column(wx, wz)
                if col:
                    best = col[2] + 1 if best is None else max(best, col[2] + 1)
        return best

    def _write_cells(self, var, x, y, z, d, tpl):
        default = OBJECT | PLAYER
        for wx, wy, wz, u, v, t in self._cells_of(var, x, y, z, d):
            val = tpl.get((u, v, t)) if tpl is not None else default
            if val is None:
                continue
            self.set_cell(wx, wy, wz, (val & ~PLAYER & 0xFFFFFF) | PLAYER)

    def _clear_cells(self, o):
        """Empty the cells an object takes. Returns its template (u, v, t) -> cell."""
        tpl, cells = {}, []
        shared = set()
        for other in self.objects_in(*o.box):
            if other.handle != o.handle and not (other.y > o.y + o.h - 1 or other.y + other.h - 1 < o.y):
                shared.update((wx, wy, wz) for wx, wy, wz, *_ in other.cells())
        for wx, wy, wz, u, v, t in o.cells():
            c = self.get_cell(wx, wy, wz)
            if c is not None and self.cls_table[c & ID_MASK] == C_OBJECT and (wx, wy, wz) not in shared:
                tpl[(u, v, t)] = c
                cells.append((wx, wy, wz))
        for wx, wy, wz in cells:
            self.set_cell(wx, wy, wz, AIR)
        for wx, wy, wz in cells:
            self.set_cell(wx, wy, wz, self._fill_for(wx, wy, wz))
        return tpl

    def _parked(self, j):
        """Handle parked in free record j (index at or past the count), initialising never-used records."""
        link, loc, st, ex = self._rec(j)
        h = (st >> 4) & 0xFFFFF
        if h and self._point(h) >> 12 == j:
            return h
        if not st and not loc and j and self._point(j) in (0, j << 12) and j not in self.by_handle:
            # the game never initialised this record: its handle is its index
            self._set_rec(j, (FREE_LINK, 0, j << 4, 0))
            self._set_point(j, j << 12)
            return j
        return None

    def _swap_handles(self, i, j):
        """Exchange the handles of records i and j (keeping each handle's chunk bits)."""
        ri, rj = self._rec(i), self._rec(j)
        hi, hj = (ri[2] >> 4) & 0xFFFFF, (rj[2] >> 4) & 0xFFFFF
        ci, cj = self._point(hi) & 0xFFF, self._point(hj) & 0xFFF
        self._set_rec(i, (ri[0], ri[1], (ri[2] & ~0xFFFFF0) | hj << 4, ri[3]))
        self._set_rec(j, (rj[0], rj[1], (rj[2] & ~0xFFFFF0) | hi << 4, rj[3]))
        self._set_point(hj, (i << 12) | cj)
        self._set_point(hi, (j << 12) | ci)

    def _find_parked(self, n, want_low, start=None):
        """Index of a free record (at or past the count n) whose handle is below n (want_low) or not."""
        for j in range(start if start is not None else n, min(PART_CAP, n + 200000)):
            h = self._parked(j)
            if h is not None and (h < n) == want_low:
                return j
        return None

    def _normalize(self):
        """Holes below the count must hold handles at or above it, live records handles below it."""
        n = self.count()
        for i in range(1, n):
            link, loc, st, ex = self._rec(i)
            h = (st >> 4) & 0xFFFFF
            if self._point(h) >> 12 != i:
                continue
            hole = not loc & 0xFFF
            if hole and h < n:
                j = self._find_parked(n, want_low=False)
                if j is None:
                    raise EditError('No spare object handles left on this island.')
                self._swap_handles(i, j)

    def add_object(self, var, x, y, z, d, like=None, exact=False, state=None, tpl=None):
        """Place a new object at the end of the pool. Kind and extra state come from `state` (kind, flags, extra),
        else from `like` (an existing object of the same kind, found automatically if not given); its flags too when
        `exact` (duplicates). `tpl` gives the object's own cells {(u, v, t): cell} (copies from another island).
        Returns the handle."""
        if var <= 0 or var >= 4096:
            raise EditError('Unknown object.')
        why = self.blocked(var, x, y, z, d)
        if why:
            raise EditError(why)
        n = self.count()
        if n + 1 >= PART_CAP:
            raise EditError('This island has no room for more objects.')
        if state is not None:
            kind, flags, extra = state
        else:
            if like is None:
                like = next((o for o in self.objects if o.var == var), None)
            kind, flags, extra = (like.kind, like.flags if exact else like.flags & 0x0F, like.extra) if like else (4, 0, 0)
        if tpl is not None:
            self._learn_template(var, tpl)
        # the new record sits at index n and needs a handle the game will load: at most n (count becomes n + 1)
        h = self._parked(n)
        if h is None or h > n:
            j = self._find_parked(n + 1, want_low=True, start=n + 1)
            if j is not None and self._parked(j) <= n:
                if h is None:
                    raise EditError('The object list of this island is not in a shape the editor understands.')
                self._swap_handles(n, j)
            else:
                # handle n may sit on a hole; take it from there
                k = next((i for i in range(1, n) if (self._rec(i)[2] >> 4) & 0xFFFFF == n
                          and not self._rec(i)[1] & 0xFFF), None)
                if k is None or h is None:
                    raise EditError('No free object handle on this island.')
                self._swap_handles(n, k)
            h = (self._rec(n)[2] >> 4) & 0xFFFFF
        ch = (z >> 5) * 64 + (x >> 5)
        loc = var | (x & 31) << 13 | y << 18 | (z & 31) << 25 | (d & 3) << 30
        self._set_rec(n, (FREE_LINK, loc, kind | h << 4 | flags << 24, extra))
        self._set_point(h, (n << 12) | ch)
        self._put(self.layout.part_count, struct.pack('<i', n + 1))
        self._normalize()
        self._write_cells(var, x, y, z, d, tpl if tpl is not None else self.templates.get(var))
        self._relink([ch])
        self._read_objects()
        return h

    def remove_object(self, handle):
        """Remove an object the way the game does: its record becomes a hole in place, nothing else moves."""
        o = self.by_handle.get(handle)
        if not o:
            raise EditError('That object is already gone.')
        self._clear_cells(o)
        n = self.count()
        i = o.index
        if i == n - 1:
            # the last record: just shrink the count; the record keeps the freed handle past the end
            self._set_rec(i, (FREE_LINK, 0, handle << 4, 0))
            self._set_point(handle, (i << 12) | o.chunk)
            self._put(self.layout.part_count, struct.pack('<i', n - 1))
            self._normalize()
        else:
            j = self._find_parked(n, want_low=False)
            if j is None:
                raise EditError('No spare object handles left on this island.')
            self._set_rec(i, (FREE_LINK, 0, handle << 4, 0))
            self._swap_handles(i, j)          # the hole gets the spare handle, record j keeps the freed one
            hs = (self._rec(i)[2] >> 4) & 0xFFFFF
            self._set_point(hs, (i << 12) | o.chunk)
            self._set_rec(j, (FREE_LINK, 0, handle << 4, 0))
            self._set_point(handle, (j << 12) | o.chunk)
        self._relink([o.chunk])
        self._read_objects()

    def move_objects(self, moves):
        """moves: [(handle, x, y, z, dir)]. All or nothing."""
        objs = []
        for hnd, x, y, z, d in moves:
            o = self.by_handle.get(hnd)
            if not o:
                raise EditError('An object in the selection is gone.')
            objs.append((o, x, y, z, d & 3))
        mine = [o.handle for o, *_ in objs]
        # check the new spots against everything except the moving objects themselves
        for o, x, y, z, d in objs:
            why = self.blocked(o.var, x, y, z, d, ignore=mine)
            if why:
                raise EditError(why)
        # the moved objects may not overlap each other's new spots
        taken = set()
        for (o, x, y, z, d) in objs:
            for wx, wy, wz, *_ in self._cells_of(o.var, x, y, z, d):
                if (wx, wy, wz) in taken:
                    raise EditError('Two moved objects would overlap.')
                taken.add((wx, wy, wz))
        tpls = [self._clear_cells(o) for o, *_ in objs]
        chunks = set()
        for (o, x, y, z, d), tpl in zip(objs, tpls):
            link, loc, st, ex = self._rec(o.index)
            ch = (z >> 5) * 64 + (x >> 5)
            loc = (loc & 0x1FFF) | (x & 31) << 13 | y << 18 | (z & 31) << 25 | d << 30
            self._set_rec(o.index, (link, loc, st, ex))
            self._set_point(o.handle, (o.index << 12) | ch)
            chunks.update((o.chunk, ch))
            self._write_cells(o.var, x, y, z, d, tpl)
        self._relink(chunks)
        self._read_objects()

    def own_cells(self, o):
        """{(u, v, t): cell} the object writes into the voxel grid (its collision cells)."""
        own = {}
        for wx, wy, wz, u, v, t in o.cells():
            c = self.get_cell(wx, wy, wz)
            if c is not None and self.cls_table[c & ID_MASK] == C_OBJECT:
                own[(u, v, t)] = c
        return own

    def duplicate_objects(self, handles, dx, dz, dy=0):
        """Copy objects, shifted by (dx, dy, dz). Returns the new handles."""
        src = [self.by_handle[h] for h in handles if h in self.by_handle]
        out = []
        for o in sorted(src, key=lambda o: o.y):
            out.append(self.add_object(o.var, o.x + dx, o.y + dy, o.z + dz, o.dir,
                                       state=(o.kind, o.flags, o.extra), tpl=self.own_cells(o)))
        return out

    def set_paint(self, handles, part, value):
        """Set one colour of objects: part 0 = paint (colour 1-18 or a pattern), 1 = part 2, 2 = part 3; 0 = the
        item's own colour. Returns how many objects changed."""
        n = 0
        for h in handles:
            o = self.by_handle.get(h)
            if not o:
                continue
            link, loc, st, ex = self._rec(o.index)
            p = list(unpack_paint(ex))
            p[part] = value
            new = (ex & ~PAINT_MASK & 0xFFFFFFFF) | pack_paint(*p)
            if new != ex:
                self._set_rec(o.index, (link, loc, st, new))
                n += 1
        if n:
            self._read_objects()
        return n

    def paste(self, plan):
        """Build a pasted blueprint (pokopia_blueprint.Plan): level the ground, put the blocks, then the objects.
        Raises EditError half way; the caller rolls back. Returns (objects, blocks) placed."""
        for h in sorted(getattr(plan, 'clear', ()) or (), key=lambda h: -self.by_handle[h].index
                        if h in self.by_handle else 0):
            if h in self.by_handle:
                self.remove_object(h)
        if plan.level:
            for wx, wz in plan.cols:
                t = self._top_solid(wx, wz)
                if t and t[0] != plan.ground:
                    self.level_ground([(wx, wz)], plan.ground)
            self.refresh()
        nb = 0
        for wx, y, wz, cell in plan.blocks:
            c = self.get_cell(wx, y, wz)
            if c is None or not 1 <= y <= 127 or self.cls_table[c & ID_MASK] == C_OBJECT:
                continue
            if c != cell:
                self.set_cell(wx, y, wz, cell | PLAYER)
                nb += 1
        self.refresh()
        handles = []
        for var, x, y, z, d, state, tpl in sorted(plan.objects, key=lambda t: t[2]):
            if plan.level:
                # terrain may still be where an object goes (overhangs, a steep hill, parts of the build that sat
                # below the ground where it was copied): make room, as the original had
                for wx, wy, wz, *_ in self._cells_of(var, x, y, z, d):
                    c = self.get_cell(wx, wy, wz)
                    if c is not None and wy > 0 and self.cls_table[c & ID_MASK] == C_SOLID:
                        self.set_cell(wx, wy, wz, AIR)
            handles.append(self.add_object(var, x, y, z, d, state=state, tpl=tpl))
        return handles, nb


def load(path, area, progress=None):
    return Island(path, area, progress)
