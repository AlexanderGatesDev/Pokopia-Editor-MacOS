"""Extract the item, Pokémon and emote icons data/icons does not have yet from your own Pokopia RomFS dump.

Usage:  py tools\\extract_icons.py ROMFS_DIR [--all]

Items: every sprite item_NNNN an item uses that has no icon file yet (72 x 72). An item record says which sprite it uses
(mostly its own ID; seeds use their plant's, music discs share a few; SPRITE below, 3.0.0 only). Pokémon: the residents in data/villager.txt
without a portrait, through NEW_PORTRAITS below (156 x 156), which also get a number in data/villager_portrait.bin.
Emotes: the ones in EMOTE_SPRITE. --all writes icons that already exist again. The game files are only read. Needs Pillow.

How an atlas finds its picture (own finding, 2026-12-11): in the .fdata archives the G1T texture of an atlas table is the
texture entry right before it.
"""
import glob
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rom_tables as rt  # noqa: E402
from extract_wardrobe_icons import TYPE_ATLAS, TYPE_TEXTURE, _inflate, g1t_pages, sprites  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
# resident name -> number in the game's sprite names (icon_poke_NNNN), for Pokémon added after the first icon set.
# The numbers follow the National Pokédex up to Lilligant; the later ones are the game's own (matched by order and eye).
NEW_PORTRAITS = {
    'Caterpie': 10, 'Metapod': 11, 'Butterfree': 12, 'Doduo': 84, 'Dodrio': 85, 'Snubbull': 209, 'Granbull': 210,
    'Delibird': 225, 'Skitty': 300, 'Delcatty': 301, 'Turtwig': 387, 'Grotle': 388, 'Torterra': 389, 'Cresselia': 488,
    'Petilil': 548, 'Lilligant': 549, 'Fennekin': 717, 'Braixen': 718, 'Delphox': 719, 'Swirlix': 742, 'Slurpuff': 743,
    'Milcery': 924, 'Alcremie': 925}
# emote number (data/reaction.txt) -> icon_emote_NNN
EMOTE_SPRITE = {97 + n: 62 + n for n in range(10)}
# the poses named after moves, which 3.0.0 gives to everyone
EMOTE_SPRITE.update({119: 48, 117: 49, 121: 50, 120: 51, 118: 52, 122: 53, 125: 54, 129: 55, 123: 56, 127: 57,
                     124: 58, 128: 59, 126: 60, 130: 61})


SPRITE_AT, SPRITE_BASE = 26, 11238      # u16 in a 3.0.0 item record: the sprite's number + SPRITE_BASE


def item_sprites(romfs):
    """{item ID: sprite number} for the items in the game's item list whose sprite is not their own ID."""
    if rt.version(romfs) != '3.0.0':
        return {}
    recs, f = rt.items(romfs)
    out = {}
    for i, r in enumerate(recs):
        n = struct.unpack_from('<H', r, SPRITE_AT)[0] - SPRITE_BASE
        if r[f['group']] and n > 0 and n != i:
            out[i] = n
    return out


def index(romfs):
    """{(type, id): (path, offset, entry size, packed, size)} and the entries of each archive in file order."""
    entries, files = {}, {}
    for path in sorted(glob.glob(os.path.join(romfs, 'motor_asset_re', '*', '**', '*.fdata'), recursive=True)):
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
                entries[(etype, eid)] = (path, off, esize, packed, size)
                files.setdefault(path, []).append((etype, eid))
                off = (off + esize + 15) & ~15
    return entries, files


def load(e):
    path, off, esize, packed, size = e
    with open(path, 'rb') as f:
        f.seek(off + esize - packed)
        raw = f.read(packed)
    return raw if packed == size else _inflate(raw, size)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if len(args) != 1 or not os.path.isdir(os.path.join(args[0], 'motor_asset_re')):
        sys.exit(__doc__)
    every = '--all' in sys.argv
    with open(os.path.join(DATA, 'villager.txt'), encoding='utf-8') as f:
        villagers = f.read().replace('\r', '').split('\n')
    with open(os.path.join(DATA, 'item.txt'), encoding='utf-8') as f:
        items = f.read().replace('\r', '').split('\n')
    port = list(struct.unpack('<1050H', open(os.path.join(DATA, 'villager_portrait.bin'), 'rb').read()))
    for name in NEW_PORTRAITS:                      # give every new resident a portrait number
        i = villagers.index(name)
        if not port[i]:
            port[i] = max(port) + 1
    icons = os.path.join(DATA, 'icons')
    other = item_sprites(args[0])
    want = {}
    for i, n in enumerate(items):
        i = other.get(i, i)
        if i and n.strip():
            want[f'item_{i:04}'] = os.path.join(icons, 'items', f'item_{i:04}.png')
    for name, n in NEW_PORTRAITS.items():
        want[f'icon_poke_{n:04}'] = os.path.join(icons, 'villagers', f'villager_{port[villagers.index(name)]:04}.png')
    for e, n in EMOTE_SPRITE.items():
        want[f'icon_emote_{n:03}'] = os.path.join(icons, 'reactions', f'reaction_{e:04}.png')
    if not every:
        want = {k: p for k, p in want.items() if not os.path.isfile(p)}
    entries, files = index(args[0])
    done = {}
    for (etype, eid), e in entries.items():
        if etype != TYPE_ATLAS:
            continue
        hits = []
        for name, page, uv in sprites(load(e)):
            key = re.sub(r'^(icon_poke_\d{4})(_\d\d){3}(_nh)?$', r'\1', name)
            if key in want and key not in done:
                hits.append((key, page, uv))
        if not hits:
            continue
        order = files[e[0]]
        at = order.index((etype, eid))
        tex = next((k for k in reversed(order[:at]) if k[0] == TYPE_TEXTURE), None)
        pages = g1t_pages(load(entries[tex])) if tex else []
        for key, page, (u0, v0, u1, v1) in hits:
            if page >= len(pages) or pages[page] is None:
                continue
            W, H = pages[page].size
            im = pages[page].crop((round(u0 * W), round(v0 * H), round(u1 * W), round(v1 * H))).convert('RGBA')
            im.quantize(256, method=2).save(want[key], optimize=True)
            done[key] = im.size
    with open(os.path.join(DATA, 'villager_portrait.bin'), 'wb') as f:
        f.write(struct.pack('<1050H', *port))
    menu = [other.get(i, i) for i in range(len(items))]
    menu = [n if os.path.isfile(os.path.join(icons, 'items', f'item_{n:04}.png')) else 0 for n in menu]
    with open(os.path.join(DATA, 'item_menuicon.bin'), 'wb') as f:
        f.write(struct.pack(f'<{len(menu)}H', *menu))
    print(f'{len(done)} icons written; not in the game files: {sum(1 for k in want if k not in done)}')


if __name__ == '__main__':
    main()
