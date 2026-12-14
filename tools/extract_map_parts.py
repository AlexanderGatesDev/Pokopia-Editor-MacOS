"""Build data/map_parts.bin from a RomFS dump: which item each placed-object variation is, and its size in blocks.

Usage: py tools\\extract_map_parts.py ROMFS_DIR [--check]

Output: 4096 records of 8 bytes by variation (the low 12 bits of an island object's location): u16 part row, u16 item ID,
u8 width, height, depth, u8 flags: bit 0 "can be edited" (kept from the file there is; where the game keeps it is not
known), bit 1 solid (the object has collision).

Own findings (2026-12-11, checked against every record of the 2.0.1 file): the variation table's record holds u16 +0 a
shape row and u16 +4 a part row; the part's u16 +6 is the item ID; the shape's byte +91 is a row of the size table, whose
first three bytes are width, height and depth. Nothing is downloaded.

Solid (2026-12-11, game 2.0.1 main+0x1A57E0 builds a per-variation flag word; bits 11-12 are set when the shape has a
collision: u16 +0x40 or u16 +0x44 in 1..1023, or byte +0x5D above 0). Placing an object copies bit 11 into bit 1 of the
island record's kind (main+0x211DE0); an object without it has no collision. Matches 416 of 419 object types in real
3.0.0 saves (the others are doors and walls whose state changed in play).
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rom_tables as rt  # noqa: E402
from extract_catalog_tables import table, u16  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'map_parts.bin')


def main():
    args = [a for a in sys.argv[1:] if a != '--check']
    if len(args) != 1 or not os.path.isfile(os.path.join(args[0], 'LI_C0_R.IDX')):
        sys.exit(__doc__)
    romfs = args[0]
    var = table(romfs, 'variations', 4096, 16)
    part = table(romfs, 'parts', 4096, rt.PART_SIZE[rt.version(romfs)])
    shape = table(romfs, 'shapes', 4096, 100)
    size = table(romfs, 'sizes', 255, 4)
    with open(OUT, 'rb') as f:
        old = f.read()
    out = bytearray()
    for i in range(4096):
        p = u16(var[i], 4)
        item = u16(part[p], 6) if p < 4096 else 0
        sh = shape[u16(var[i], 0)] if u16(var[i], 0) < 4096 else bytes(100)
        s = sh[91]
        if not item:
            out += old[i * 8:i * 8 + 8]
            continue
        solid = 0 < u16(sh, 0x40) < 0x400 or 0 < u16(sh, 0x44) < 0x400 or 0 < sh[0x5D] < 0x80
        out += struct.pack('<HHBBBB', p, item, *size[s][:3], old[i * 8 + 7] & 1 | solid << 1)
    same = sum(out[i:i + 8] == old[i:i + 8] for i in range(0, len(out), 8))
    print(f'{same} of 4096 records the same as before, {4096 - same} different')
    if '--check' not in sys.argv:
        with open(OUT, 'wb') as f:
            f.write(out)


if __name__ == '__main__':
    main()
