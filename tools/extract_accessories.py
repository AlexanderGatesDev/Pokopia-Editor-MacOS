"""Build data/accessories.json: the accessories Pokémon can wear (game 3.0.0) and where each Pokémon can wear them.

Usage: py tools\\extract_accessories.py ROMFS_DIR

Own findings (2026-12-11). The game stores what a resident wears in eight slots. Which body part a slot is depends on
the Pokémon (bytes 40-47 of its model's row). A body part has a group (head, face, neck...), and an accessory has a kind
that lists the groups it fits (the game's own check: main+0x3E3380). Nothing is downloaded.

Output: {"parts": {part: [group, name]}, "items": {accessory number: [item ID, [groups it fits]]},
         "residents": {resident: [part of each slot, 0 = no such slot]}}
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rom_tables as rt  # noqa: E402
from extract_catalog_tables import table, u16  # noqa: E402
from extract_item_tags import read_entry  # noqa: E402
from extract_names import text_table  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'accessories.json')
CATEGORY = 5                        # item category "accessory"
KIND_AT, NUMBER_AT = 56, 12         # the kind byte of an accessory's row; the accessory number of an item's record


def main():
    if len(sys.argv) != 2 or not os.path.isfile(os.path.join(sys.argv[1], 'LI_C0_R.IDX')):
        sys.exit(__doc__)
    romfs = sys.argv[1]
    if rt.version(romfs) == '2.0.1':
        sys.exit('Game 2.0.1 has no accessories.')
    names = text_table(romfs, 'body_part_names')
    parts = {}
    for i, r in enumerate(table(romfs, 'body_parts', 30, 12)):
        if r[6]:
            parts[i] = [r[6], names[u16(r, 4)] or names[u16(r, 2)]]
    kinds = [[g for g in r[:5] if g] for r in table(romfs, 'accessory_kinds', 20, 16)]
    rows = table(romfs, 'accessories', 100, 68)
    recs, f = rt.items(romfs)
    items = {r[NUMBER_AT]: [i, kinds[rows[r[NUMBER_AT]][KIND_AT]]] for i, r in enumerate(recs)
             if r[f['category']] == CATEGORY}
    models = table(romfs, 'models', 1001, 48)
    residents = {}
    for i, r in enumerate(table(romfs, 'pokemon', 1024, 48)):
        model = u16(r, 6)
        if not model:
            continue
        slots = [p if p in parts else 0 for p in models[model][40:48]]
        if any(slots):
            residents[i + 4] = slots
    with open(OUT, 'w', encoding='utf-8', newline='\n') as out:
        out.write('{\n"parts": ' + json.dumps(parts, ensure_ascii=False)
                  + ',\n"items": ' + json.dumps(dict(sorted(items.items())))
                  + ',\n"residents": ' + json.dumps(residents) + '\n}\n')
    print(f'{len(items)} accessories, {len(parts)} body parts, {len(residents)} Pokémon -> {OUT}')


if __name__ == '__main__':
    main()
