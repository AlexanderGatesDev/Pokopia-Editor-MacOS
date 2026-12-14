"""Build data/item_paint.bin from a RomFS dump: one byte per item ID.

    0      the item cannot be dyed
    1-3    the item can be dyed and has that many paint parts

Usage: py tools\\extract_item_paint.py ROMFS_DIR

Own finding (2026-12-11): the part table (tools/rom_tables.py; one row per kind of placed object) has a byte that is the
number of paint parts plus one: at +65 in 2.0.1, +70 in 3.0.0. It agrees with what was checked in game (plate 2 parts,
sign none) and with the colour pairs in the game's 3D models (4 -> models with 3 pairs, 3 and 2 -> 2 pairs, 1 -> none).
It replaces an earlier rule that read the paint table through the item record's u16 at +32: that number is not a row of
that table (both versions move it, the table stays), so about half of the old list was wrong.
data/map_parts.bin (tools/extract_map_parts.py) must be current: it links items to part rows. Nothing is downloaded.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rom_tables as rt  # noqa: E402
from extract_catalog_tables import table  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
OUT = os.path.join(DATA, 'item_paint.bin')
PAINT_BYTE = {'2.0.1': 65, '3.0.0': 70}


def main():
    if len(sys.argv) != 2 or not os.path.isfile(os.path.join(sys.argv[1], 'LI_C0_R.IDX')):
        sys.exit(__doc__)
    romfs = sys.argv[1]
    ver = rt.version(romfs)
    parts = table(romfs, 'parts', 4096, rt.PART_SIZE[ver])
    out = bytearray(len(rt.items(romfs)[0]))
    with open(os.path.join(DATA, 'map_parts.bin'), 'rb') as f:
        for row, item, *_ in struct.iter_unpack('<HHBBBB', f.read()):
            if 0 < item < len(out):
                out[item] = max(out[item], min(3, max(0, parts[row][PAINT_BYTE[ver]] - 1)))
    with open(OUT, 'wb') as f:
        f.write(out)
    print(f'{len(out)} items -> {OUT}: {sum(1 for v in out if v)} dyeable; '
          + ', '.join(f'{n} part{"s" if n > 1 else ""}: {sum(v == n for v in out)}' for n in (1, 2, 3)))


if __name__ == '__main__':
    main()
