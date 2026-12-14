"""Build the emulator / Switch (SD card) version of Unlimited Crafting Storage Range from crafting.s: one IPS32 patch per game version.

  py mods\\unlimited-crafting-storage-range\\src\\build_emulator.py --llvm DIR_WITH_clang_ld.lld_llvm-objcopy_llvm-nm

The code goes into the unused end of main's last code page; four places of the game branch to it. The addresses are the Recompia mod's
(recompia/unlimited-crafting-storage-range/src/layout.h and build.py). Writes files/<build id>.ips; the system picks the one for its game.
"""
import argparse, importlib.util, os, re, struct, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(MOD))
RECOMPIA = os.path.join(REPO, 'recompia', 'unlimited-crafting-storage-range')
MAIN_TEXT = os.path.join(REPO, 're', 'build')   # main's code, unpatched
BASE = 0x7100000000          # link base for main (any page-aligned base gives the same bytes)
# cave: unused, behind main's code (it ends at main+0x2749480 / 0x288F600, its last page at 0x274A000 / 0x2890000)
GAMES = {
    '2.0.1': dict(build_id='76A489F3BD3642FA5E18BD83D32C98BACC5F7D0E', text='main_text.bin', cave=(0x2749C00, 0x274A000), after_a=0x257E44),
    '3.0.0': dict(build_id='24B7F2793553D9D274609FDD0DB4B90F032C50DB', text='main_text_300.bin', cave=(0x288FC00, 0x2890000), after_a=0x276C88),
}
SITES = {'scan_local': ('bl', 'site_a'), 'scan_shared': ('bl', 'site_b'), 'range_count': ('b', 'wrap_count'), 'range_take': ('b', 'wrap_take')}


def recompia_build():
    spec = importlib.util.spec_from_file_location('recompia_build', os.path.join(RECOMPIA, 'build.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def layout(game):
    with open(os.path.join(RECOMPIA, 'src', 'layout.h'), encoding='utf-8') as f:
        rows = re.findall(r'X\((\w+),\s*(0x\w+),\s*(0x\w+)\)', f.read())
    return {n: int(b if game == '3.0.0' else a, 0) for n, a, b in rows}


def branch(at, to, kind):
    d = (to - at) // 4
    assert -(1 << 25) <= d < (1 << 25)
    return (0x94000000 if kind == 'bl' else 0x14000000) | (d & 0x3FFFFFF)


def split(v):   # the two immediates of add #hi, lsl #12 / add #lo
    return v >> 12, v & 0xFFF


def build(tool, game, g, hooks):
    L = layout(game)
    text = open(os.path.join(MAIN_TEXT, g['text']), 'rb').read()
    cave, cave_end = g['cave']
    assert len(text) <= cave or not any(text[cave:cave_end]), 'the cave is in use'
    for name, off, word in hooks:
        assert struct.unpack_from('<I', text, off)[0] == word, f'{name}: main+{off:#x} is not {word:#x}'
    at = {name: off for name, off, _ in hooks}
    (lh, ll), (rh, rl), (mh, ml) = split(L['LIST']), split(L['REGISTRY']), split(L['GIMMICK_MAP'])
    consts = {'P0': L['H_PLAYER'], 'LIST_HI': lh, 'LIST_LO': ll, 'REG_HI': rh, 'REG_LO': rl, 'MAP_HI': mh, 'MAP_LO': ml, 'VF_KIND': L['VF_KIND']}
    syms = {k: L[k] for k in ('G_HOLDER', 'G_SAVE', 'G_MGR', 'T_SIZE', 'T_NINST', 'T_REGBASE', 'F_IS_GUEST', 'F_PLAYER_BY_IDX', 'F_ADD_BOX')}
    syms.update(SCR=L['SCRATCH'], F_AFTER_A=g['after_a'], F_COUNT_BODY=at['range_count'] + 4, F_TAKE_BODY=at['range_take'] + 4)
    with tempfile.TemporaryDirectory() as tmp:
        src, obj, elf, blob = (os.path.join(tmp, n) for n in ('c.s', 'c.o', 'c.elf', 'c.bin'))
        with open(os.path.join(HERE, 'crafting.s'), encoding='utf-8') as f, open(src, 'w', encoding='utf-8') as o:
            o.write('.arch armv8.3-a\n' + ''.join(f'.set {k}, {v:#x}\n' for k, v in consts.items()) + f.read())
        subprocess.run([tool('clang'), '--target=aarch64-none-elf', '-c', src, '-o', obj], check=True)
        subprocess.run([tool('ld.lld'), '-o', elf, f'-Ttext=0x{BASE + cave:x}', '-e', 'post', '--no-relax',
                        *[f'--defsym={k}=0x{BASE + v:x}' for k, v in syms.items()], obj], check=True)
        out = subprocess.run([tool('llvm-nm'), elf], capture_output=True, text=True, check=True).stdout
        have = {p[2]: int(p[0], 16) - BASE for p in (l.split() for l in out.splitlines()) if len(p) == 3}
        subprocess.run([tool('llvm-objcopy'), '-O', 'binary', '-j', '.text', elf, blob], check=True)
        code = open(blob, 'rb').read()
    assert cave + len(code) <= cave_end, 'cave too small'
    first = struct.unpack_from('<I', text, at['scan_local'])[0] & 0x3FFFFFF   # the call site_a ends with is the one it replaces
    assert at['scan_local'] + 4 * (first - (1 << 26) if first >> 25 else first) == g['after_a']
    recs = [(cave, code)] + [(off, struct.pack('<I', branch(off, have[SITES[name][1]], SITES[name][0]))) for name, off, _ in hooks]
    o = bytearray(b'IPS32')
    for off, data in recs:
        o += struct.pack('>IH', off + 0x100, len(data)) + data
    with open(os.path.join(MOD, 'files', g['build_id'] + '.ips'), 'wb') as f:
        f.write(o + b'EEOF')
    print(f'game {game}: {len(code)} of {cave_end - cave} bytes at main+{cave:#x}; {len(hooks)} places')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--llvm', required=True, help='folder with clang, ld.lld, llvm-objcopy, llvm-nm (llvm-mingw has them)')
    a = ap.parse_args()
    tool = lambda n: os.path.join(a.llvm, n + ('.exe' if os.name == 'nt' else ''))
    rb = recompia_build()
    for game, g in GAMES.items():
        build(tool, game, g, [(h[0], *(h[1:3] if game == '2.0.1' else rb.HOOKS_300[h[0]])) for h in rb.HOOKS])


if __name__ == '__main__':
    main()
