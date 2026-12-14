"""Add the names a game update brings to data/*.txt, from a RomFS dump (tools/rom_tables.py knows which tables).

Usage: py tools\\extract_names.py ROMFS_DIR

Writes item.txt (by item ID), and fills in what is missing in villager.txt (resident number = Pokémon table row + 4),
reaction.txt (emotes up to LAST_EMOTE), photoop.txt and photoframe.txt. Lines that already
have a name are never changed. Nothing is downloaded.

data/new_in_3.0.0.json, which the editor uses to keep 3.0.0 things out of a 2.0.x save, was made once from both
versions' files (2026-12-11); a later game version needs its own list.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rom_tables as rt  # noqa: E402
from extract_catalog_tables import names, table, u16  # noqa: E402
from extract_item_tags import read_entry  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
LAST_EMOTE = 130


def text_lines(name):
    with open(os.path.join(DATA, name), encoding='utf-8') as f:
        return f.read().replace('\r', '').split('\n')


def write_lines(name, lines):
    path = os.path.join(DATA, name)
    with open(path, 'rb') as f:
        crlf = b'\r\n' in f.read()
    with open(path, 'w', encoding='utf-8', newline='\r\n' if crlf else '\n') as f:
        f.write('\n'.join(lines))


def string(t, field):
    rel = struct.unpack_from('<I', t, field)[0]
    return t[field + rel:t.index(b'\0', field + rel)].decode('utf-8') if rel else ''


def text_table(romfs, name, stride=8):
    t = read_entry(romfs, rt.entry(romfs, name))
    return [string(t, rt.HEADER + i * stride) for i in range(struct.unpack_from('<I', t)[0])]


def fill(file, new):
    """Put each name of `new` on its line when that line is empty; returns what was added."""
    lines, added = text_lines(file), []
    for i, n in new:
        while len(lines) <= i:
            lines.append('')
        if n.strip() and not lines[i].strip():
            lines[i] = n
            added.append((i, n))
    if added:
        write_lines(file, lines)
    print(f'{file}: {len(added)} added' + (': ' + ', '.join(n for _, n in added[:40]) if added else ''))
    return [i for i, _ in added]


def main():
    if len(sys.argv) != 2 or not os.path.isfile(os.path.join(sys.argv[1], 'LI_C0_R.IDX')):
        sys.exit(__doc__)
    romfs = sys.argv[1]
    recs, _ = rt.items(romfs)
    inames = text_table(romfs, 'item_names', 32)
    by_id = [inames[u16(r, 34)] for r in recs]
    last = max(i for i, n in enumerate(by_id) if n)
    fill('item.txt', [(i, by_id[i]) for i in range(1, last + 1)])
    dex = names(romfs, 'dex_names', 1024, 8)
    fill('villager.txt', [(i + 4, dex[u16(r, 18)]) for i, r in enumerate(table(romfs, 'pokemon', 1024, 48)) if u16(r, 18)])
    fill('reaction.txt', [(i, n) for i, n in enumerate(text_table(romfs, 'emote_names')) if i <= LAST_EMOTE])
    fill('photoop.txt', list(enumerate(text_table(romfs, 'photoop_names'))))
    fill('photoframe.txt', list(enumerate(text_table(romfs, 'frame_names'))))


if __name__ == '__main__':
    main()
