"""Where the game's data tables are in a RomFS dump (LD_C0_R.BIN, index in LI_C0_R.IDX), per game version.

Every update adds entries, so the numbers move. The version is told by how many entries the index has: 12298 in
2.0.1, 12897 in 3.0.0. Own findings (2026-12-11): the 3.0.0 numbers come from lining up both versions' entries by
content. Records keep their size except items (68 -> 56 bytes, twelve flag bytes packed into bits) and parts (80 -> 84).
"""
import os

COUNTS = {12298: '2.0.1', 12897: '3.0.0'}
# name: (entry in 2.0.1, entry in 3.0.0)
ENTRIES = {
    'items': (983, 1097), 'item_names': (4646, 4915),
    'dex': (1066, 1186), 'dex_names': (4934, 5212), 'pokemon': (469, 519),
    'recipes': (493, 551), 'cooking': (490, 548), 'habitat_names': (4538, 4798), 'artifacts': (1095, 1215),
    'parts': (40, 44), 'variations': (41, 45), 'sizes': (42, 46), 'shapes': (44, 48),
    'emote_names': (2333, 2539), 'photoop_names': (5060, 5338), 'frame_names': (4871, 5149),
    'outfit_names': (2252, 2431), 'hair_names': (4556, 4816), 'request_titles': (5195, 5482),
    'quests_basin': (1203, 1348), 'quests_dlc2': (None, 1349), 'quests_beach': (1204, 1351),
    'quests_ridges': (1205, 1352), 'quests_wasteland': (1206, 1353), 'quests_other': (1207, 1354),
    'quests_skylands': (1210, 1357),
    'accessories': (None, 1), 'body_parts': (None, 2), 'accessory_kinds': (None, 4), 'models': (None, 1148),
    'body_part_names': (None, 2449), 'habitat_items': (965, 1078),
}
# item record: size and the places of the collection group, category and Expansion Pass bytes
ITEM = {'2.0.1': dict(size=68, group=57, category=58, dlc=60), '3.0.0': dict(size=56, group=45, category=46, dlc=48)}
PART_SIZE = {'2.0.1': 80, '3.0.0': 84}
HEADER = 0x40


def version(romfs):
    n = os.path.getsize(os.path.join(romfs, 'LI_C0_R.IDX')) // 32
    if n not in COUNTS:
        raise SystemExit(f'This dump has {n} data entries; only {", ".join(f"{v} ({k})" for k, v in COUNTS.items())} '
                         'are known. The table numbers need finding again for another game version.')
    return COUNTS[n]


def entry(romfs, name):
    """Entry number of a table in this dump, or None if this version does not have it."""
    return ENTRIES[name][0 if version(romfs) == '2.0.1' else 1]


def items(romfs):
    """(records, field places) of the item table; the record number is the item ID."""
    import struct
    from extract_item_tags import read_entry
    f = ITEM[version(romfs)]
    t, size = read_entry(romfs, entry(romfs, 'items')), f['size']
    n = struct.unpack_from('<I', t)[0]
    return [t[HEADER + i * size:HEADER + (i + 1) * size] for i in range(n)], f
