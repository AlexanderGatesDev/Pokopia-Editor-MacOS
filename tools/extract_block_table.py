"""Build data/blocks.bin from a RomFS dump: which item each terrain block id is, so the map can name and colour it.

Usage: py tools\\extract_block_table.py ROMFS_DIR

Own finding (2026-11-18): in the item table (tools/rom_tables.py, records indexed by item ID) the u16 at
+12 is the block id the item places when its sort code (u16 at +16) is 3000-3999 (terrain, floors, liquids), or when its
category byte is 1 (walls and floors). Island cells (STGDAT) store that block id in their low 11 bits.

Output: 2048 records of 4 bytes, indexed by block id: u16 item ID (0 = none), u8 kind, u8 flags.
Kinds: 1 natural terrain, 2 building block (floor / wall / road), 3 liquid.
Flags: 1 = natural ground (soil, grass, sand, rock and their dry or barren forms), which the game does not paint
(checked in game 2026-12-10: paint bits on field grass show nothing; walls, floors, pillars and iron plating show it).
Natural ground = sort codes 3000-3199 and 3800-3810, and the few such blocks with low sort codes (NATURAL_SORTS).
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rom_tables as rt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'blocks.bin')
NONE, TERRAIN, BUILD, LIQUID = 0, 1, 2, 3
F_NATURAL = 1
NATURAL_SORTS = {495, 500, 501, 698, 705, 706}   # farm soil, seafloor algae, star-spotted rock, mossy ocean soil, blue rocks


def natural(sort):
    return 3000 <= sort < 3200 or 3800 <= sort <= 3810 or sort in NATURAL_SORTS
SEA_SURFACE, SEAWATER = 349, 389   # 349 is the top layer of the sea; it shares seawater's texture


def main():
    if len(sys.argv) != 2:
        sys.exit('Usage: py tools\\extract_block_table.py ROMFS_DIR')
    romfs = sys.argv[1]
    if not os.path.isfile(os.path.join(romfs, 'LI_C0_R.IDX')):
        sys.exit(f'No LI_C0_R.IDX in {romfs}; point this at the dumped romfs folder.')
    recs, f = rt.items(romfs)
    best = {}
    for item, rec in enumerate(recs):
        r = struct.unpack_from('<10H', rec)
        kind_code, block, sort, group = r[4], r[6], r[8], rec[f['category']]
        if not block or block >= 2048:
            continue
        if 3900 <= sort < 4000 and kind_code == 1:
            kind = LIQUID
        elif 3000 <= sort < 3900:
            kind = TERRAIN if kind_code == 10 else BUILD
        elif group == 1 and kind_code in (10, 20, 25, 30, 50, 500):
            kind = BUILD
        else:
            continue
        # several items can share a block (recipes, variants): keep the lowest sort code, then the lowest item ID
        key = (sort if sort >= 1000 else 9999, item)
        if block not in best or key < best[block][0]:
            best[block] = (key, item, kind, F_NATURAL if kind == TERRAIN and natural(sort) else 0)
    out = bytearray(2048 * 4)
    for block, (_, item, kind, flags) in best.items():
        struct.pack_into('<HBB', out, block * 4, item, kind, flags)
    if SEAWATER in best and SEA_SURFACE not in best:
        struct.pack_into('<HBB', out, SEA_SURFACE * 4, best[SEAWATER][1], LIQUID, 0)
    with open(OUT, 'wb') as f:
        f.write(out)
    kinds = [best[b][2] for b in best]
    print(f'{len(best)} blocks -> {OUT}: {kinds.count(TERRAIN)} terrain, {kinds.count(BUILD)} building, '
          f'{kinds.count(LIQUID)} liquid, {sum(1 for b in best if best[b][3])} natural ground')


if __name__ == '__main__':
    main()
