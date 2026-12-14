"""Build the emulator / Switch (SD card) version of Play as Pokemon from the Recompia mod's own source.

  py mods\\play-as-pokemon\\src\\build_emulator.py --llvm DIR_WITH_clang_ld.lld_llvm-objcopy_llvm-objdump

Since 1.5 the emulator version is the Recompia mod itself: recompia/play-as-pokemon/src/play_as_pokemon.c compiled for AArch64 with
PAP_SWITCH, plus src/switch/switch_host.c in place of Modtopia (memory, guest calls, the controller through the game's own
nn::hid imports, the clock). It runs inside the game:

  code       two spare functions of main (GAMES: caves; the build checks the bytes it replaces)
  variables  unused memory behind main's own variables (zero at start; the initialised ones are copied there at the first hook)
  hooks      every hook point of the Recompia mod's mod.toml (build.py HOOKS, HOOKS_300) (the same game instructions, checked here): each becomes a branch
             to a trampoline that saves every register, calls the handler, and then either runs the game's own instruction and
             goes on (MT_CONTINUE) or returns from the game's function (MT_HANDLED), as Modtopia's take_over does
  choice     u16 main+form+6 = the Pokemon ZL + L3 turns you into: the cheat sets it, the Pokopia Editor's live controls too
             (u16 main+form = the form held)

Every address in the result is PC-relative, so it runs wherever the system loads main. Writes, for game 2.0.1 and game 3.0.0 each,
files/<build id>.ips (IPS32) and the two cheat files (the chosen Pokemon, and "Any").
"""
import argparse, importlib.util, os, struct, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(MOD))
RECOMPIA = os.path.join(REPO, 'recompia', 'play-as-pokemon')
FILES = os.path.join(MOD, 'files')
MAIN_TEXT = os.path.join(REPO, 're', 'build')   # main's code, unpatched, per game version (GAMES: text)

# One patch per game version; the system picks the one named after the game's build id, so both are installed side by side.
#
# caves: where the mod's code goes, two twin functions of 0x4798 bytes (the same two in both versions): handlers the game's engine
#   registers by a number at start-up but that no known code asks for. The mod's own code goes in the first; the trampolines,
#   switch_host.c, the read-only data and the image of the initialised variables in the second. The live function between them stays.
#   1.5 ran like this in Eden (5 minutes, 2026-11-18). 1.7.14 to 1.7.19 had a third place, main+0x1B0B2E4: that is inside a static
#   initialiser (its address is in main's .init_array), so the game ran the mod's code at start-up. Never use it. The build now checks
#   that no cave is in .init_array.
# ram: 0x1000 bytes behind main's own variables (they end at main+0x3D14B00 / 0x3E9DB00; the memory goes on to 0x3D20000 / 0x3EA0000).
#   form, selected and the test slot (layout.h SLOT) are in the same spare memory.
# hid: the game's nn::hid imports (PLT entries in main): GetNpadStyleSet, GetNpadState for FullKey, Handheld and JoyDual.
GAMES = {
    '2.0.1': dict(build_id='76A489F3BD3642FA5E18BD83D32C98BACC5F7D0E', text='main_text.bin', flags=[],
                  caves=((0x6B32C0, 0x6B7A58), (0x6B8BA0, 0x6BD338)), ram=(0x3D15000, 0x3D16000), form=0x3D14C00,
                  hid=(0x27468A0, 0x27468B0, 0x27468C0, 0x27468D0)),
    '3.0.0': dict(build_id='24B7F2793553D9D274609FDD0DB4B90F032C50DB', text='main_text_300.bin', flags=['-DPAP_GAME_300'],
                  caves=((0x735460, 0x739BF8), (0x73AD40, 0x73F4D8)), ram=(0x3E9F000, 0x3EA0000), form=0x3E9DC00,
                  hid=(0x288CA20, 0x288CA30, 0x288CA40, 0x288CA50)),
}
CAVE_HEAD = bytes.fromhex('7f2303d5eb2bb86d')    # pacibsp; stp d11, d10, [sp, #-0x80]! (both, in both versions)
HID = ('hid_style_set', 'hid_state_fullkey', 'hid_state_handheld', 'hid_state_joydual')
CHEATS = {'.txt': (0x72, 'Play as Pokemon - the chosen Pokemon'), '.any.txt': (0x46, 'Play as Pokemon - Any (Ditto first)')}   # -> the Pokemon it sets (mod.json default_value), its name
PC_RELATIVE = {'R_AARCH64_ADR_PREL_PG_HI21', 'R_AARCH64_ADD_ABS_LO12_NC', 'R_AARCH64_CALL26', 'R_AARCH64_JUMP26',
               'R_AARCH64_CONDBR19', 'R_AARCH64_TSTBR14', 'R_AARCH64_ADR_PREL_LO21', 'R_AARCH64_LD_PREL_LO19',
               'R_AARCH64_PREL32', 'R_AARCH64_PREL64'} | {f'R_AARCH64_LDST{n}_ABS_LO12_NC' for n in (8, 16, 32, 64, 128)}


def recompia_build():
    spec = importlib.util.spec_from_file_location('recompia_build', os.path.join(RECOMPIA, 'build.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(' '.join(cmd) + '\n' + r.stdout + r.stderr)
    return r.stdout


MID = {'char_setup', 'player_tick', 'face', 'air_menu', 'place_motion', 'emote', 'air_act', 'undress'}   # hook points inside a function: everything may be live there


# Hook points answered by a few instructions instead of the mod's C (the two spare functions are full).
# undress = h_undress: w0 = "is the player transformed" counts as no while the mod's Pokemon is on; x0 is free from there on.
SMALL = {'undress': ['  cbz w0, 1f', '  adrp x0, pap_form', '  ldrh w0, [x0, :lo12:pap_form]', '  cbnz w0, 1f', '  b ret_undress', '1: b tgt_undress']}


def test_branch(off, word):
    """tbz / tbnz / cbz / cbnz at main+off -> (test, target), else None. The trampoline cannot run such an instruction where
    it is (its target is relative to it), so it runs the same test with a branch to the game's target instead."""
    if word & 0x7E000000 == 0x34000000:
        imm = (word >> 5) & 0x7FFFF
        imm -= (1 << 19) if imm & (1 << 18) else 0
        return f"{'cbnz' if word & (1 << 24) else 'cbz'} {'x' if word >> 31 else 'w'}{word & 31}", off + 4 * imm
    if word & 0x7E000000 != 0x36000000:
        return None
    imm = (word >> 5) & 0x3FFF
    imm -= (1 << 14) if imm & (1 << 13) else 0
    b5 = word >> 31
    return f"{'tbnz' if word & (1 << 24) else 'tbz'} {'x' if b5 else 'w'}{word & 31}, #{(b5 << 5) | ((word >> 19) & 31)}", off + 4 * imm


def save_restore(name, frame, xs, qs, mid):
    """The shared halves of a trampoline (since 1.9.0; each trampoline had its own copy, 3.5 KB more). save: x30 is already on the stack
    (it holds the way back here). restore: x0 = the answer, kept in x16."""
    save = [f'  stp x{i}, x{i + 1}, [sp, #{i * 8:#x}]' for i in xs] + ([] if mid else ['  str x18, [sp, #0x90]'])
    save += ['  mrs x9, nzcv', '  str x9, [sp, #0xf8]'] if mid else []
    save += [f'  stp q{i}, q{i + 1}, [sp, #{0x100 + i * 16:#x}]' for i in qs] + ['  mov x0, sp', '  ret']
    restore = ['  mov x16, x0'] + [f'  ldp q{i}, q{i + 1}, [sp, #{0x100 + i * 16:#x}]' for i in qs]
    restore += ['  ldr x9, [sp, #0xf8]', '  msr nzcv, x9'] if mid else []
    restore += [f'  ldp x{i}, x{i + 1}, [sp, #{i * 8:#x}]' for i in xs if i != 16]   # x16 holds the answer
    restore += ['  ldr x17, [sp, #0x88]'] + ([] if mid else ['  ldr x18, [sp, #0x90]']) + ['  ret']
    return [f'save_{name}:'] + save + [f'restore_{name}:'] + restore


def trampolines(hooks):
    """One trampoline a hook point. It saves the registers into an MtHookCtx (x[r] at r * 8), calls pap_hook_<name>(it), restores
    them, and then for MT_CONTINUE runs the game's own instruction and goes back to the next one, for MT_HANDLED returns from the
    game's function. At a function's entry only x0..x18, x30 and q0..q7 can hold anything; inside a function (MID) all of x0..x30,
    nzcv and q0..q31 are kept. x16 carries the answer past the restore: nothing at these points uses it (main() checks that the
    functions around the MID points never name x16 or x17 but at a call)."""
    out = ['.section .text.tramp, "ax", %progbits', '.p2align 2']
    frames = {True: ('mid', 0x320, range(0, 30, 2), range(0, 32, 2)), False: ('entry', 0x180, range(0, 18, 2), range(0, 8, 2))}
    for mid, (kind, frame, xs, qs) in frames.items():
        out += save_restore(kind, frame, xs, qs, mid)
    out += ['handled:', '  ret', '']   # MT_HANDLED: back from the game's function
    for name, off, word, _ in hooks:
        if name in SMALL:
            out += [f'.global tramp_{name}', f'tramp_{name}:', *SMALL[name], '']
            continue
        kind, frame, _, _ = frames[name in MID]
        out += [f'.global tramp_{name}', f'tramp_{name}:', f'  sub sp, sp, #{frame:#x}', '  str x30, [sp, #0xf0]', f'  bl save_{kind}',
                f'  bl pap_hook_{name}', f'  bl restore_{kind}', '  ldr x30, [sp, #0xf0]', f'  add sp, sp, #{frame:#x}']
        tb = test_branch(off, word)
        game = ([f'  {tb[0]}, 2f   // the test of the game at main+{off:#x}', f'  b ret_{name}', f'2: b tgt_{name}']
                if tb else [f'  .inst {word:#010x}   // the instruction of the game at main+{off:#x}', f'  b ret_{name}'])
        out += ['  cbnz w16, handled'] + game + ['']
    return '\n'.join(out) + '\n'


def read_ips(d):
    i, w, eof = (5, 3, b'EOF') if d[:5] == b'PATCH' else (5, 4, b'EEOF')
    out = []
    while d[i:i + w] != eof:
        off, n = int.from_bytes(d[i:i + w], 'big'), int.from_bytes(d[i + w:i + w + 2], 'big')
        out.append((off - 0x100, d[i + w + 2:i + w + 2 + n]))
        i += w + 2 + n
    return out


def write_ips32(recs):
    o = bytearray(b'IPS32')
    for off, data in sorted(recs):
        for k in range(0, len(data), 0xF000):   # a record holds at most 0xFFFF bytes
            part = data[k:k + 0xF000]
            o += (off + k + 0x100).to_bytes(4, 'big') + len(part).to_bytes(2, 'big') + part
    return bytes(o + b'EEOF')


def branch(at, to):
    d = (to - at) >> 2
    assert -(1 << 25) <= d < (1 << 25)
    return 0x14000000 | (d & 0x3FFFFFF)


def cheat(kind, selected):
    v, name = CHEATS[kind]
    return '\r\n'.join([
        f'[{name}]',
        '400F0000 00000000 00000000',
        f'12050000 {selected:08X} 00000000',   # once, while nothing is chosen (the editor's live controls may choose later)
        f'020F0000 {selected:08X} {v:08X}',
        '20000000', '']) + '\r\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--llvm', required=True, help='folder with clang, ld.lld, llvm-objcopy, llvm-objdump (llvm-mingw has them)')
    a = ap.parse_args()
    tool = lambda n: os.path.join(a.llvm, n + ('.exe' if os.name == 'nt' else ''))
    rb = recompia_build()
    pokemon, experimental, names, a_l, m_z, exp, new_ids = rb.load_lists()
    rb.write_forms_h(pokemon, experimental, names, exp, new_ids)
    for game, g in GAMES.items():
        hooks = rb.HOOKS if game == '2.0.1' else [(n, *rb.HOOKS_300[n], what) for n, _, _, what in rb.HOOKS] + rb.HOOKS_300_ONLY
        build_game(tool, game, g, hooks)


def build_game(tool, game, g, hooks):
    (CAVE, CAVE_END), (CAVE2, CAVE2_END) = g['caves']
    RAM, RAM_END = g['ram']
    FORM, SELECTED = g['form'], g['form'] + 6
    text = open(os.path.join(MAIN_TEXT, g['text']), 'rb').read()
    for name, off, word, _ in hooks:   # the game instructions the hooks replace must be the ones the Recompia mod expects
        assert struct.unpack_from('<I', text, off)[0] == word, f'{name}: main+{off:#x} is not {word:#x}'
    with open(os.path.join(MAIN_TEXT, f'init_array_{game}.txt')) as f:   # the functions main runs at start-up
        starts = [int(l, 16) for l in f]
    for at, end in g['caves']:
        assert len(starts) > 200 and not any(at <= s < end for s in starts), f'main+{at:#x} runs at start-up'
        assert text[at:at + len(CAVE_HEAD)] == CAVE_HEAD, f'the spare function at main+{at:#x} is not where it should be'

    build = os.path.join(HERE, 'build', game)
    os.makedirs(build, exist_ok=True)
    with open(os.path.join(build, 'trampolines.S'), 'w', newline='\n') as f:
        f.write(trampolines(hooks))
    # -Oz since 1.7.3: at -Os the two caves were full (36,672 bytes for 36,656); -Oz needs about 28,000
    flags = ['-target', 'aarch64-none-elf', '-Oz', '-std=gnu11', '-ffreestanding', '-fno-builtin', '-fno-pic', '-fno-pie',
             '-fno-jump-tables', '-fno-stack-protector', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
             '-mno-outline-atomics', '-mbranch-protection=bti', '-ffunction-sections', '-fdata-sections', '-fno-common', '-DPAP_SWITCH', *g['flags'],
             '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-Wno-unused-function', '-Wno-unused-variable',
             '-Wno-unused-but-set-variable', '-Wno-unused-const-variable',
             '-I', os.path.join(HERE, 'switch'), '-I', os.path.join(RECOMPIA, 'src')]
    objs = []
    for src in (os.path.join(RECOMPIA, 'src', 'play_as_pokemon.c'), os.path.join(HERE, 'switch', 'switch_host.c'),
                os.path.join(build, 'trampolines.S')):
        obj = os.path.join(build, os.path.splitext(os.path.basename(src))[0] + '.o')
        run([tool('clang'), *flags, '-c', src, '-o', obj])
        bad = [l for l in run([tool('llvm-objdump'), '-r', obj]).splitlines()
               if 'R_AARCH64' in l and l.split()[1] not in PC_RELATIVE]
        assert not bad, f'{src}: relocations that depend on where main is loaded (a table of addresses?):\n' + '\n'.join(bad)
        objs.append(obj)

    script = os.path.join(build, 'play_as_pokemon.ld')
    syms = {'pap_main_base': 0, 'pap_form': FORM, 'pap_selected': SELECTED, **dict(zip(HID, g['hid'])),
            **{f'ret_{name}': off + 4 for name, off, _, _ in hooks},
            **{f'tgt_{name}': test_branch(off, word)[1] for name, off, word, _ in hooks if test_branch(off, word)}}
    with open(script, 'w', newline='\n') as f:
        for k, v in syms.items():
            f.write(f'{k} = {v:#x};\n')
        f.write(f'SECTIONS {{\n  . = {CAVE:#x};\n'
                '  .text : { *play_as_pokemon.o(.text .text.*) }\n'
                f'  . = {CAVE2:#x};\n'
                '  .text2 : { KEEP(*(.text.tramp)) *(.text .text.* .text2.*) *(.rodata .rodata.*) }\n'   # .text2.*: mod code marked CAVE2_FN / CAVE3_FN
                '  pap_data_load = ALIGN(16);\n'
                f'  .data {RAM:#x} : AT(pap_data_load) {{ pap_data_start = .; *(.data .data.*) . = ALIGN(16); pap_data_end = .; }}\n'
                '  .bss (NOLOAD) : { *(.bss .bss.*) *(COMMON) pap_bss_end = .; }\n'
                '  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.ARM.attributes) *(.llvm_addrsig) }\n}\n')
    elf = os.path.join(build, 'play_as_pokemon.elf')
    run([tool('ld.lld'), '-T', script, '-nostdlib', '--no-undefined', '--gc-sections', '-o', elf, *objs])
    heads = run([tool('llvm-objdump'), '-h', elf])
    for bad in ('.got', '.rela', '.dynamic'):
        assert bad not in heads, f'{bad} in the result: it must be position independent without a loader'
    table = {}
    for l in run([tool('llvm-objdump'), '-t', elf]).splitlines():
        p = l.split()
        if len(p) >= 2 and len(p[0]) == 16 and all(ch in '0123456789abcdef' for ch in p[0]):
            table[p[-1]] = int(p[0], 16)
    blobs = []
    for secs, at, end in ((('.text',), CAVE, CAVE_END), (('.text2', '.data'), CAVE2, CAVE2_END)):
        binf = os.path.join(build, f'cave_{at:x}.bin')
        run([tool('llvm-objcopy'), '-O', 'binary', *[x for sec in secs for x in ('-j', sec)], elf, binf])
        blob = open(binf, 'rb').read()
        assert at + len(blob) <= end, f'{len(blob)} bytes for main+{at:#x}, {end - at} fit'
        blobs.append((at, blob))
    data_size, bss_end = table['pap_data_end'] - table['pap_data_start'], table['pap_bss_end']
    assert CAVE2 + len(blobs[1][1]) == table['pap_data_load'] + data_size, 'the second part is not code + data image'
    assert bss_end <= RAM_END, f'the variables end at main+{bss_end:#x}, past main+{RAM_END:#x}'

    recs = blobs + [(off, struct.pack('<I', branch(off, table[f'tramp_{name}']))) for name, off, _, _ in hooks]
    for off, data in recs:   # nothing else in the game is touched
        assert off in (CAVE, CAVE2) or len(data) == 4
    ips = os.path.join(FILES, g['build_id'] + '.ips')
    with open(ips, 'wb') as f:
        f.write(write_ips32(recs))
    assert read_ips(open(ips, 'rb').read()) == sorted(recs)   # it reads back
    for kind in CHEATS:
        with open(os.path.join(FILES, g['build_id'][:16] + kind), 'w', newline='') as f:
            f.write(cheat(kind, SELECTED))
    print(f'game {game}: mod {len(blobs[0][1])} of {CAVE_END - CAVE} bytes at main+{CAVE:#x}; trampolines, host, read-only data and data image '
          f'{len(blobs[1][1])} of {CAVE2_END - CAVE2} at main+{CAVE2:#x}; variables main+{RAM:#x}..main+{bss_end:#x} '
          f'({data_size} initialised); {len(hooks)} hook points')
    for name, off, _, _ in hooks:
        print(f'  main+{off:#x} {name} -> main+{table[f"tramp_{name}"]:#x}')


if __name__ == '__main__':
    main()
