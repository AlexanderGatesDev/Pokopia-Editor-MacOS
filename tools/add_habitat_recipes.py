"""Add the habitats data/habitat_recipes.json does not have yet, from your own Pokopia RomFS dump.

Usage: py tools\\add_habitat_recipes.py ROMFS_DIR

The game's habitat dex draws every habitat from a table (own finding, 2026-12-11; 2048 x 16 bytes): u16 piece, u16 0,
u16 habitat, u16 size in the picture, u16 what the piece is (high byte 1 = an object variation, 3 = a group such as
"Table (any)"), ..., u16 2 when the piece is on the page. Those rows are what the habitat needs. A habitat's liquids
are not in that table: EXTRA below. Nothing is downloaded, and habitats already in the file are left alone.
"""
import json
import os
import struct
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rom_tables as rt  # noqa: E402
from build_habitat_recipes import OUT, placeable, ps, px, resolve  # noqa: E402
from extract_item_tags import read_entry  # noqa: E402

# group number -> what the game calls it (or the item it stands for)
GROUPS = {1: 'Seat (any)', 2: 'Table (any)', 10: 'Seat (wide)', 19: 'Exhibition Stand', 22: 'Berry Tree (any)',
          26: 'Dresser (any)', 34: 'Table (large)', 35: 'Toy blocks', 38: 'Seashore flowers', 41: 'Table (any)',
          42: 'Doll (any)', 70: 'café latte', 74: 'lovely flowers', 75: 'balloon art'}
EXTRA = {324: [('Water', 2)]}
NOTES = {318: 'turn both Stantler so they pull the sleigh', 334: 'hang the scroll on a wall',
         336: 'put an accessory on each display (in the game)'}
EVENT, DAZZLING = range(313, 322), range(322, 339)


def main():
    if len(sys.argv) != 2 or not os.path.isfile(os.path.join(sys.argv[1], 'LI_C0_R.IDX')):
        sys.exit(__doc__)
    t = read_entry(sys.argv[1], rt.entry(sys.argv[1], 'habitat_items'))
    need = {}
    for i in range(2048):
        piece, _, habitat, _, kind, _, _, shown = struct.unpack_from('<8H', t, rt.HEADER + 16 * i)
        if piece and habitat and shown:
            need.setdefault(habitat, []).append((kind >> 8, piece))
    with open(OUT, encoding='utf-8') as f:
        recipes = json.load(f)
    have = {r['type'] for r in recipes}
    table = placeable()
    for h, n0, first in ((EVENT, 'E-', 8), (DAZZLING, 'D2-', 1)):
        for n, habitat in enumerate(x for x in h if x in need):
            if habitat in have:
                continue
            name = ps.HABITAT_NAMES[habitat]
            parts = []
            for (kind, piece), count in Counter(need[habitat]).items():
                if kind == 1:
                    item = px._MAP_PARTS[piece][1]
                    parts.append(dict(kind='item', label=ps.item_name(item), count=count, item=item, var=piece))
                else:
                    parts.append(resolve(GROUPS[piece], count, table))
            parts += [resolve(label, count, table) for label, count in EXTRA.get(habitat, ())]
            if habitat in NOTES:
                parts.append(dict(kind='note', label='', count=1, note=NOTES[habitat]))
            recipes.append(dict(name=name[0].upper() + name[1:], dex=f'{n0}{first + n:03}', type=habitat, parts=parts))
            print(recipes[-1]['dex'], recipes[-1]['name'], '|',
                  '; '.join(f'{p["count"]} x {ps.item_name(p["item"]) if "item" in p else p.get("note", p["label"])}'
                            for p in parts))
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(recipes, f, ensure_ascii=False, indent=0)


if __name__ == '__main__':
    main()
