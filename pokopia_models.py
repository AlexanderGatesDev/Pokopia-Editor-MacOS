"""Game models for the Island Map's 3D view, built from the user's own Pokopia game files (never shipped).

The editor builds them by itself (gui/models3d.py): it finds the game files through Recompia's pkp.ini (its "romfs ="
line) or a folder the user picked once, and builds again when the game update or data/object_models.json changes.
Command line:  py pokopia_models.py ROMFS_DIR [OUT_DIR]

ROMFS_DIR is a dumped romfs folder (the one holding motor_asset_re), or a dump folder holding romfs/ or
updates/<version>/romfs/. The game files are only read. The models named in data/object_models.json are written to
OUT_DIR (models.bin, textures.bin, models.json). Needs Pillow.

How the game stores them (own findings, 2026-12-02; Koei Tecmo "motor" engine, Switch 2):
  fdata      PDRK archives of IDRK entries (u64 entry size, packed size, size; u32 id at 0x24, type at 0x28), zlib.
  names      ids and property names are hashes: h = sum(c_i * 31^(i+1)) mod 2^32.
  KOD        object database (type 0x20a6a0bb): IDOK records = u32 size, id, type, property count, then per property
             (u32 value type, count, name hash), then the packed values (1 byte: types 0-2, 2: type 3, 4: types 4/5/8,
             16: type 10).
  chain      Displayset (0x7eda1fc0) .DisplaysetObjectNameHash -> model objects (0xd40b3c8f, detailed then light):
             .KTGLModelDataResourceHash = G1M file, .TexturesRenderStateObjectHash -> (0x3059b9c3)
             .TextureBindTableCSVFileResourceHash = KTID file: (slot, texture object) pairs; texture object (0xff7dbfd4)
             .KTGLTexContextResourceHash = G1T file.
             Model placeables (0xc4b9b28d: nature, building parts, buildings, props) name a displayset-like object
             or a model object in their own DisplaysetObjectNameHash; data/object_models.json may name either kind.
  G1M        chunks G1MF/G1MS/G1MM/G1MG; G1MG sub-chunks 0x10002 materials (texture slot, layer, kind 1 = colour),
             0x10004 vertex buffers, 0x10005 vertex layouts, 0x10007 index buffers, 0x10008 meshes
             (layout r1, material r6, index buffer r7, primitive r9 3 = list / 4 = strip, first vertex r10, count r11,
             first index r12, count r13). 100 units = one block, y up.
  G1T        BC1 (0x60), BC3 (0x62), BC7 (0x66) or RGBA8 (0x0a), Switch 2 block-linear layout.
  paint      dyeable models have a paint mask (material texture kind 29, the shader's sCcrMap) and a colour pair per
             paint part in their shader parameters (sub-chunk 0x10003: ccrACol/ccrMCol, ...2, ...3; 2 or 3 parts).
             The mask has two areas: green channel set (red = shading) and alpha set (blue = shading); a third part
             covers the rest. Which area is which paint part is a guess (patterns go on the green area, and only the
             first paint field takes patterns), still to be checked in game, as is how the game mixes in the colour.

Output: models.bin = vertices (28 bytes: position 3f in blocks, normal 3 x u8 (n * 127.5 + 127.5) + paint part count
(0, 2 or 3), uv 2f, texture layer u16 + paint mask layer u16 (0 = none)) then
u32 indices; models.json = per model its size and the (first index, index count, first vertex) of each detail level;
textures.bin = zlib of TEX x TEX RGBA layers (layer 0 plain light grey).
"""
import glob
import json
import os
import re
import struct
import sys
import zlib

from PIL import Image

HERE = getattr(sys, '_MEIPASS', None) or os.path.dirname(os.path.abspath(__file__))
MAPPING = os.path.join(HERE, 'data', 'object_models.json')
FORMAT = 3                   # bump when the output files change shape
TEX = 128
T_G1M, T_G1T, T_KTID, T_KOD = 0x563bdef1, 0xafbec60c, 0x8e39aa37, 0x20a6a0bb
T_DISPLAYSET, T_MODEL, T_TEXSTATE, T_TEXOBJ = 0x7eda1fc0, 0xd40b3c8f, 0x3059b9c3, 0xff7dbfd4
T_PLACEABLE = 0xc4b9b28d     # model placeables: nature, buildings, building parts and props outside the displaysets
KIND_PAINT_MASK = 29          # material texture kind of the paint mask (the shader's sCcrMap)
WANT_TYPES = {T_DISPLAYSET, T_MODEL, T_TEXSTATE, T_TEXOBJ, T_PLACEABLE}


def kth(name):
    h, f = 0, 31
    for c in name.encode():
        h = (h + c * f) & 0xFFFFFFFF
        f = (f * 31) & 0xFFFFFFFF
    return h


P_DISPLAYSET = kth('DisplaysetObjectNameHash')
P_G1M = kth('KTGLModelDataResourceHash')
P_TEXSTATE = kth('TexturesRenderStateObjectHash')
P_KTID = kth('TextureBindTableCSVFileResourceHash')
P_G1T = kth('KTGLTexContextResourceHash')


# ---------------------------------------------------------------------------------------------------- archives
def _inflate(buf, size):
    out, pos = bytearray(), 0
    while len(out) < size:
        i = buf.find(b'\x78', pos)
        if i < 0:
            break
        d = zlib.decompressobj()
        try:
            out += d.decompress(buf[i:])
        except zlib.error:
            pos = i + 1
            continue
        pos = len(buf) - len(d.unused_data)
    if len(out) != size:
        raise ValueError(f'unpacked {len(out)} bytes, expected {size}')
    return bytes(out)


class Archives:
    def __init__(self, romfs):
        self.where = {}
        for path in glob.glob(os.path.join(romfs, 'motor_asset_re', '*', '**', '*.fdata'), recursive=True):
            with open(path, 'rb') as f:
                if f.read(8) != b'PDRK0000':
                    continue
                off = struct.unpack('<Q', f.read(8))[0]
                while True:
                    f.seek(off)
                    h = f.read(0x2c)
                    if len(h) < 0x2c or h[:8] != b'IDRK0000':
                        break
                    esize, packed, size = struct.unpack_from('<QQQ', h, 8)
                    eid, etype = struct.unpack_from('<II', h, 0x24)
                    self.where.setdefault((etype, eid), (path, off + esize - packed, packed, size))
                    off = (off + esize + 15) & ~15

    def has(self, etype, eid):
        return (etype, eid) in self.where

    def load(self, etype, eid):
        path, off, packed, size = self.where[(etype, eid)]
        with open(path, 'rb') as f:
            f.seek(off)
            raw = f.read(packed)
        return raw if packed == size else _inflate(raw, size)


# ---------------------------------------------------------------------------------------------------- objects
_SIZE = {0: 1, 1: 1, 2: 1, 3: 2, 4: 4, 5: 4, 8: 4, 10: 16}


def model_objects(objs, oid, depth=0):
    """The model objects (detailed, then light) of a displayset or placeable: a placeable's DisplaysetObjectNameHash
    names a displayset-like object (whose own list names the model objects) or a model object itself."""
    o = objs.get(oid)
    if not o or depth > 3:
        return []
    if P_G1M in o:
        return [oid]
    kids = o.get(P_DISPLAYSET, [])
    if kids and P_G1M in objs.get(kids[0], {}):
        return kids[:2]
    return model_objects(objs, kids[0], depth + 1) if kids else []


def read_objects(arc):
    """{object id: {property hash: [u32 values]}} for the object types the models need."""
    objs = {}
    for (etype, eid) in list(arc.where):
        if etype != T_KOD:
            continue
        d = arc.load(etype, eid)
        for m in re.finditer(b'IDOK0000', d):
            o = m.start()
            size, oid, otype, n = struct.unpack_from('<IIII', d, o + 8)
            if otype not in WANT_TYPES or n > 4000 or oid in objs:
                continue
            props = [struct.unpack_from('<III', d, o + 0x18 + 12 * j) for j in range(n)]
            pos = o + 0x18 + 12 * n
            vals = {}
            for t, cnt, name in props:
                s = _SIZE.get(t)
                if s is None:
                    break
                if t == 5 and cnt:
                    vals[name] = list(struct.unpack_from(f'<{cnt}I', d, pos))
                pos += s * cnt
            objs[oid] = vals
    return objs


# ---------------------------------------------------------------------------------------------------- G1T
def _deswizzle(src, w, h, bpp):
    """Switch 2 block-linear to linear; w, h in elements of bpp bytes (4, 8 or 16)."""
    rowbytes = w * bpp
    bh = 1
    while bh < 16 and bh * 8 < h:
        bh *= 2
    gobs_w = (rowbytes + 63) // 64
    out = bytearray(w * h * bpp)
    for y in range(h):
        yi = y % 8
        base = (y // (8 * bh)) * 512 * bh * gobs_w + ((y % (8 * bh)) // 8) * 512
        ybits = (yi & 1) | ((yi >> 1 & 1) << 1) | ((yi >> 2 & 1) << 3)
        for xb in range(0, rowbytes, 16):
            xi = (xb // 16) % 4
            a = base + (xb // 64) * 512 * bh + (ybits | ((xi & 1) << 2) | ((xi >> 1 & 1) << 4)) * 16
            n = min(16, rowbytes - xb)
            out[y * rowbytes + xb:y * rowbytes + xb + n] = src[a:a + n]
    return bytes(out)


def g1t_image(d):
    if d[:4] != b'GT1G':
        raise ValueError('not a G1T texture')
    table, count = struct.unpack_from('<II', d, 0x0c)
    offs = [table + struct.unpack_from('<I', d, table + 4 * i)[0] for i in range(count)] + [len(d)]
    o = offs[0]
    fmt, dims = d[o + 1], d[o + 2]
    w, h = 1 << (dims & 15), 1 << (dims >> 4)
    raw = d[o + 8 + struct.unpack_from('<I', d, o + 8)[0]:offs[1]]
    if fmt == 0x60:
        return Image.frombytes('RGBA', (w, h), _deswizzle(raw, w // 4, h // 4, 8), 'bcn', (1,))
    if fmt in (0x62, 0x66):
        return Image.frombytes('RGBA', (w, h), _deswizzle(raw, w // 4, h // 4, 16), 'bcn', (3 if fmt == 0x62 else 7,))
    if fmt == 0x0a:
        return Image.frombytes('RGBA', (w, h), _deswizzle(raw, w, h, 4))
    raise ValueError(f'texture format {fmt:#x}')


# ---------------------------------------------------------------------------------------------------- G1M
def _attr(d, vbs, attr, i):
    buf, off, dt = attr
    base, stride, _ = vbs[buf]
    a = base + stride * i + off
    if dt == 0:
        return struct.unpack_from('<f', d, a)
    if dt == 1:
        return struct.unpack_from('<2f', d, a)
    if dt == 2:
        return struct.unpack_from('<3f', d, a)
    if dt == 3:
        return struct.unpack_from('<4f', d, a)
    if dt == 0x0a:
        return struct.unpack_from('<2e', d, a)
    if dt == 0x0b:
        return struct.unpack_from('<4e', d, a)
    return None


def _paint_parts(d, sub):
    """Per material: how many paint parts its shader takes (the number of ccrMCol, ccrMCol2, ccrMCol3 parameters)."""
    p, cnt = sub
    out = []
    try:
        for _ in range(cnt):
            n = struct.unpack_from('<I', d, p)[0]
            p += 4
            k = 0
            for _ in range(n):
                size, nlen = struct.unpack_from('<II', d, p)
                if d[p + 16:p + 16 + nlen].split(b'\0')[0].startswith(b'ccrMCol'):
                    k += 1
                p += size
            out.append(k)
    except struct.error:
        pass
    return out


def g1m_paint_parts(d):
    """How many paint parts a G1M model takes: its shaders' ccrMCol, ccrMCol2, ccrMCol3 parameters (0 = none)."""
    _, _, hsize, _, nch = struct.unpack_from('<8sIIII', d, 0)
    o = hsize
    for _ in range(nch):
        m, _ver, sz = struct.unpack_from('<4s4sI', d, o)
        if m[::-1] == b'G1MG':
            p = o + 0x30
            for _ in range(struct.unpack_from('<I', d, o + 0x2c)[0]):
                t, ssz, cnt = struct.unpack_from('<III', d, p)
                if t == 0x10003:
                    return max(_paint_parts(d, (p + 12, cnt)) + [0])
                p += ssz
            return 0
        o += sz
    return 0


def g1m_meshes(d):
    """[(positions, normals or None, uvs or None, triangles, colour texture slot or None, paint mask slot or None,
    paint parts)] of a G1M model."""
    _, _, hsize, _, nch = struct.unpack_from('<8sIIII', d, 0)
    o, g, gver = hsize, None, 0
    for _ in range(nch):
        m, ver, sz = struct.unpack_from('<4s4sI', d, o)
        if m[::-1] == b'G1MG':
            g, gver = o, int(ver[::-1])
        o += sz
    if g is None:
        return []
    subs = {}
    o = g + 0x30
    for _ in range(struct.unpack_from('<I', d, g + 0x2c)[0]):
        t, sz, cnt = struct.unpack_from('<III', d, o)
        subs[t] = (o + 12, cnt)
        o += sz
    extra = 4 if gver >= 40 else 0
    vbs = []
    p, cnt = subs[0x10004]
    for _ in range(cnt):
        _, stride, n = struct.unpack_from('<III', d, p)
        p += 12 + extra
        vbs.append((p, stride, n))
        p += stride * n
    layouts = []
    p, cnt = subs[0x10005]
    for _ in range(cnt):
        lc = struct.unpack_from('<I', d, p)[0]
        bufs = struct.unpack_from(f'<{lc}I', d, p + 4)
        p += 4 + 4 * lc
        ac = struct.unpack_from('<I', d, p)[0]
        p += 4
        attrs = {}
        for _ in range(ac):
            bi, off, dt, _, sem, layer = struct.unpack_from('<HHBBBB', d, p)
            p += 8
            if layer == 0 and sem not in attrs:
                attrs[sem] = (bufs[bi], off, dt)
        layouts.append(attrs)
    ibs = []
    p, cnt = subs[0x10007]
    for _ in range(cnt):
        n, typ = struct.unpack_from('<II', d, p)
        p += 8 + extra
        w = {8: 1, 0x10: 2, 0x20: 4}[typ]
        ibs.append((p, w, n))
        p += (w * n + 3) & ~3
    mats = []
    if 0x10002 in subs:
        p, cnt = subs[0x10002]
        for _ in range(cnt):
            n = struct.unpack_from('<4I', d, p)[1]
            p += 16
            texs = [struct.unpack_from('<6H', d, p + 12 * j) for j in range(n)]
            p += 12 * n
            colour = [t[0] for t in texs if t[2] == 1]
            ccr = [t[0] for t in texs if t[2] == KIND_PAINT_MASK and t[1] == 0]
            mats.append((colour[0] if colour else (texs[0][0] if texs else None), ccr[0] if ccr else None))
    parts = _paint_parts(d, subs[0x10003]) if 0x10003 in subs else []
    out = []
    p, cnt = subs[0x10008]
    for i in range(cnt):
        r = struct.unpack_from('<14I', d, p + 56 * i)
        lay = layouts[r[1]]
        if 0 not in lay:
            continue
        vb = lay[0][0]
        nv = vbs[vb][2]
        pos = [_attr(d, vbs, lay[0], k)[:3] for k in range(nv)]
        nrm = [_attr(d, vbs, lay[3], k)[:3] for k in range(nv)] if 3 in lay and lay[3][2] in (2, 3, 0x0b) else None
        uv = [_attr(d, vbs, lay[5], k)[:2] for k in range(nv)] if 5 in lay and lay[5][2] in (1, 0x0a) else None
        base, w, _ = ibs[r[7]]
        idx = struct.unpack_from(f'<{r[13]}{ {1: "B", 2: "H", 4: "I"}[w] }', d, base + w * r[12])
        if r[9] == 3:
            tris = [idx[k:k + 3] for k in range(0, len(idx) - 2, 3)]
        else:
            tris = [(idx[k], idx[k + 1], idx[k + 2]) if k % 2 == 0 else (idx[k + 1], idx[k], idx[k + 2])
                    for k in range(len(idx) - 2) if len({idx[k], idx[k + 1], idx[k + 2]}) == 3]
        colour, mask = mats[r[6]] if r[6] < len(mats) else (None, None)
        nparts = parts[r[6]] if r[6] < len(parts) else 0
        out.append((pos, nrm, uv, tris, colour, mask if nparts >= 2 else None, nparts if mask is not None else 0))
    return out


# ---------------------------------------------------------------------------------------------------- build
def _unorm(v):
    return max(0, min(255, round(v * 127.5 + 127.5)))


class Cancelled(Exception):
    pass


# ---------------------------------------------------------------------------------------------------- game files
def romfs_ok(path):
    """True if path is a romfs folder with the game's assets and tables."""
    return bool(path) and os.path.isdir(os.path.join(path, 'motor_asset_re')) and \
        os.path.isfile(os.path.join(path, 'LI_C0_R.IDX'))


def normalize(path):
    """The romfs folder for a folder the user picked: the romfs itself, a folder holding romfs/, or a dump folder
    with updates/<version>/romfs (the newest update first) or base/romfs. None if there is none."""
    if not path:
        return None
    path = os.path.normpath(path)
    cands = [path, os.path.join(path, 'romfs')]
    for up in (os.path.join(path, 'updates'), os.path.join(os.path.dirname(path), 'updates')):
        try:
            vers = sorted((d for d in os.listdir(up) if d.isdigit()), key=int, reverse=True)
        except OSError:
            vers = []
        cands += [os.path.join(up, v, 'romfs') for v in vers]
    cands.append(os.path.join(path, 'base', 'romfs'))
    return next((c for c in cands if romfs_ok(c)), None)


def recompia_romfs():
    """romfs folders Recompia is set up with: the "romfs =" line of each install's pkp.ini, then the launcher's
    dump folder."""
    out = []
    try:
        import pokopia_extras as px
        dirs = px.recompia_dirs()
        dumps = px.recompia_launcher_info()[1]
    except Exception:
        dirs, dumps = [], []
    for d in dirs:
        ini = os.path.join(d, 'pkp.ini')
        try:
            with open(ini, encoding='utf-8', errors='replace') as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        for line in lines:
            k, _, v = line.partition('=')
            if k.strip().lower() == 'romfs' and v.strip():
                r = normalize(os.path.join(d, v.strip().strip('"')))    # Recompia writes it relative to its own folder
                if r and r not in out:
                    out.append(r)
    for d in dumps:
        r = normalize(d)
        if r and r not in out:
            out.append(r)
    return out


def find_romfs(remembered=None):
    """The game files to build from: the folder the user picked before, else Recompia's. None if neither."""
    r = normalize(remembered)
    if r:
        return r
    found = recompia_romfs()
    return found[0] if found else None


def stamp(romfs):
    """What built models depend on: the file format, the item -> model list and the game files' version."""
    parts = [f'format {FORMAT}']
    try:
        with open(MAPPING, 'rb') as f:
            parts.append('mapping ' + format(zlib.crc32(f.read()), '08x'))
    except OSError:
        parts.append('mapping ?')
    for n in ('LI_C0_R.IDX', os.path.join('motor_asset_re', 'KIDS_PLATFORM_OUNCE', 'root.rdb')):
        try:
            parts.append(f'{os.path.basename(n)} {os.stat(os.path.join(romfs or "", n)).st_size}')
        except OSError:
            parts.append(f'{os.path.basename(n)} ?')
    return ' | '.join(parts)


# ---------------------------------------------------------------------------------------------------- build
def build(romfs, out_dir, progress=None, cancel=None):
    """Build the models from romfs into out_dir. progress(fraction 0..1, text) is called now and then; cancel() returning
    True stops the build (Cancelled). The files are replaced only when the whole build worked. Returns a summary."""
    def step(f, text):
        if cancel and cancel():
            raise Cancelled()
        if progress:
            progress(f, text)
    romfs = normalize(romfs)
    if not romfs:
        raise ValueError('That folder does not hold the game files (no romfs folder with motor_asset_re in it).')
    with open(MAPPING, encoding='utf-8') as f:
        wanted = sorted({int(v[0], 16) for v in json.load(f)['items'].values()})
    step(0.0, 'Looking through the game files')
    arc = Archives(romfs)
    step(0.12, 'Reading the object lists')
    objs = read_objects(arc)
    verts, inds = bytearray(), bytearray()
    layers = [Image.new('RGBA', (TEX, TEX), (215, 210, 200, 255))]
    layer_of = {}
    models = {}
    pack_v = struct.Struct('<3f4B2fI').pack

    def layer_for(slots, slot, data=False):
        """Texture layer of a material's texture slot (0 = plain grey), loading the texture the first time. data: the
        texture is a mask, not a picture, so its channels are scaled one by one (Pillow would weigh colour by alpha)."""
        tex = slots.get(slot) if slot is not None else None
        if tex is None:
            return 0
        t = objs.get(tex, {}).get(P_G1T, [tex])[0]
        if t not in layer_of and arc.has(T_G1T, t):
            try:
                im = g1t_image(arc.load(T_G1T, t))
                if data:
                    im = Image.merge('RGBA', [c.resize((TEX, TEX), Image.LANCZOS) for c in im.split()])
                else:
                    im = im.resize((TEX, TEX), Image.LANCZOS)
                layers.append(im)
                layer_of[t] = len(layers) - 1
            except (ValueError, struct.error, zlib.error):
                layer_of[t] = 0
        return layer_of.get(t, 0)
    nverts = 0
    for n, ds in enumerate(wanted):
        if n % 10 == 0:
            step(0.4 + 0.58 * n / len(wanted), f'Building models ({n} of {len(wanted)})')
        lods = []
        for mid in model_objects(objs, ds):
            mo = objs.get(mid, {})
            g1m = (mo.get(P_G1M) or [0])[0]
            if not arc.has(T_G1M, g1m):
                continue
            slots = {}
            ts = objs.get((mo.get(P_TEXSTATE) or [0])[0], {})
            kt = (ts.get(P_KTID) or [0])[0]
            if arc.has(T_KTID, kt):
                raw = arc.load(T_KTID, kt)
                w = struct.unpack_from(f'<{len(raw) // 4}I', raw)
                slots = dict(zip(w[0::2], w[1::2]))
            try:
                meshes = g1m_meshes(arc.load(T_G1M, g1m))
            except (struct.error, KeyError, IndexError, ValueError, zlib.error):
                continue
            if meshes:
                lods.append((meshes, slots))
        if not lods:
            continue
        pts = [q for m in lods[0][0] for q in m[0]]
        if not pts:
            continue
        lo = [min(q[i] for q in pts) for i in range(3)]
        hi = [max(q[i] for q in pts) for i in range(3)]
        cx, cz = (lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2
        rec = {'size': [round((hi[i] - lo[i]) / 100, 4) for i in range(3)], 'lods': []}
        for meshes, slots in lods:
            first_index, first_vertex = len(inds) // 4, nverts
            for pos, nrm, uv, tris, slot, mslot, nparts in meshes:
                layer = layer_for(slots, slot)
                mask = layer_for(slots, mslot, data=True) if mslot is not None else 0
                if not mask:
                    nparts = 0
                base = nverts - first_vertex
                for k, q in enumerate(pos):
                    nx, ny, nz = nrm[k] if nrm else (0.0, 1.0, 0.0)
                    u, v = uv[k] if uv else (0.0, 0.0)
                    verts += pack_v((q[0] - cx) / 100, (q[1] - lo[1]) / 100, (q[2] - cz) / 100,
                                    _unorm(nx), _unorm(ny), _unorm(nz), nparts, u, v, layer | mask << 16)
                nverts += len(pos)
                for t3 in tris:
                    inds += struct.pack('<3I', *(base + i for i in t3))
            rec['lods'].append([first_index, len(inds) // 4 - first_index, first_vertex])
        models[f'{ds:08x}'] = rec
    if not models:
        raise ValueError('No models found in those game files (Pokopia 2.0.1 or later is needed).')
    step(0.98, 'Saving')
    os.makedirs(out_dir, exist_ok=True)
    files = {
        'models.bin': struct.pack('<4sII', b'PKM1', nverts, len(inds) // 4) + bytes(verts) + bytes(inds),
        'textures.bin': struct.pack('<4sII', b'PKT1', TEX, len(layers)) +
                        zlib.compress(b''.join(im.convert('RGBA').tobytes() for im in layers), 6),
        'models.json': json.dumps({'stamp': stamp(romfs), 'romfs': romfs, 'models': models}).encode('utf-8'),
    }
    for name, data in files.items():          # write everything first, then swap it in (models.json last)
        with open(os.path.join(out_dir, name + '.new'), 'wb') as f:
            f.write(data)
    for name in ('models.bin', 'textures.bin', 'models.json'):
        os.replace(os.path.join(out_dir, name + '.new'), os.path.join(out_dir, name))
    step(1.0, 'Done')
    return f'{len(models)} models, {nverts} vertices, {len(inds) // 12} triangles, {len(layers)} textures'


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit('Usage: py pokopia_models.py ROMFS_DIR [OUT_DIR]')
    out = sys.argv[2] if len(sys.argv) == 3 else None
    if out is None:
        from gui.models3d import models_dir
        out = models_dir()
    last = [-1]

    def show(f, text):
        if int(f * 20) != last[0]:
            last[0] = int(f * 20)
            print(f'{int(f * 100):3}%  {text}')
    try:
        print(build(sys.argv[1], out, show), '->', out)
    except ValueError as ex:
        sys.exit(str(ex))


if __name__ == '__main__':
    main()
