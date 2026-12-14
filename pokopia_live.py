"""Talk to a running Pokopia in a yuzu-family emulator (Windows only): change the player's form while playing.

The emulator maps the game's memory into its own process in one block ("fastmem"), so a game address is at
host address = arena + game address. This module finds that block, checks that the mod's patch is loaded,
and writes the same few values the mod's button-combo cheat writes. It never touches a save file.

Offsets per game version: BUILDS, the two builds the mods are made for.
"""
import ctypes, hashlib, struct, subprocess, sys

import pokopia_extras as px



class Build:
    """Where things are in one build of the game's main module (recompia/play-as-pokemon/src/layout.h has the same places)."""

    def __init__(self, game, build_id, head, self_ptr, player_ptr, player, form, current, desired, state, anim, go):
        self.game, self.build_id = game, build_id
        self.head = head                # SHA-256 of the first 0x100 bytes of main
        self.self_ptr = self_ptr        # main+a holds the game address of main+b: gives the game-side base of main
        self.player_ptr, self.player = player_ptr, player  # player object = [[main + player_ptr] + player]
        self.form = form                # u16 the patch reads: form to hold (0 = off)
        self.selected = form + 6        # u16 the patch reads: form its button combo turns you into
        self.current, self.desired, self.state, self.anim, self.go = current, desired, state, anim, go  # in the player


BUILDS = [
    Build('3.0.0', '24B7F2793553D9D274609FDD0DB4B90F032C50DB', '938f3297fdc5c843e3b7a7921087365372e2490e36a626a22589c871bfe0a370',
          (0x35FA4C0, 0x36E3E38), 0x36E3E70, 0x38, 0x3E9DC00, 0x6874, 0x6876, 0x39A8, 0x39AA, 0x39AC),
    Build('2.0.x', '76A489F3BD3642FA5E18BD83D32C98BACC5F7D0E', 'a8e03f9572c9688f55057ef2e8d8bd4c1faa36549c9dbe081ea8fdeb1f6effe7',
          (0x3483AB8, 0x35618F0), 0x3561928, 0x30, 0x3D14C00, 0x5A44, 0x5A46, 0x3788, 0x378A, 0x378C),
]
BY_HEAD = {b.head: b for b in BUILDS}
ANIM_TRANSFORM = 0x3B2
HUMAN = 1

PROCESS_ACCESS = 0x400 | 0x10 | 0x20 | 0x8  # query, read, write, operation
MEM_COMMIT, MEM_MAPPED = 0x1000, 0x40000


class LiveError(Exception):
    """A message that can be shown to the user as is."""


class _MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', ctypes.c_uint32), ('PartitionId', ctypes.c_uint16),
                ('RegionSize', ctypes.c_size_t), ('State', ctypes.c_uint32),
                ('Protect', ctypes.c_uint32), ('Type', ctypes.c_uint32)]


def _kernel32():
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    vp, sz = ctypes.c_void_p, ctypes.c_size_t
    k.OpenProcess.restype = vp
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k.CloseHandle.argtypes = [vp]
    k.VirtualQueryEx.restype = sz
    k.VirtualQueryEx.argtypes = [vp, vp, ctypes.POINTER(_MBI), sz]
    k.ReadProcessMemory.argtypes = [vp, vp, vp, sz, ctypes.POINTER(sz)]
    k.WriteProcessMemory.argtypes = [vp, vp, vp, sz, ctypes.POINTER(sz)]
    return k


def emulator_pids():
    """[(pid, exe name)] of running Switch emulators."""
    if sys.platform != 'win32':
        return []
    try:
        r = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True, timeout=8,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except Exception:
        return []
    out = []
    for line in r.stdout.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[1].isdigit():
            exe = parts[0].lower()
            if exe.endswith('.exe') and any(exe.startswith(e) for e in px.EMULATORS):
                out.append((int(parts[1]), exe))
    return out


def ips_records(data):
    """[(offset in main, bytes)] of an .ips or IPS32 patch for an NSO (file offset = main offset + 0x100)."""
    if data[:5] == b'PATCH':
        i, w, eof = 5, 3, b'EOF'
    elif data[:5] == b'IPS32':
        i, w, eof = 5, 4, b'EEOF'
    else:
        raise ValueError('not an IPS patch')
    out = []
    while data[i:i + w] != eof and i + w + 2 <= len(data):
        off = int.from_bytes(data[i:i + w], 'big')
        n = int.from_bytes(data[i + w:i + w + 2], 'big')
        out.append((off - 0x100, data[i + w + 2:i + w + 2 + n]))
        i += w + 2 + n
    return out


class Game:
    """A running, supported Pokopia inside one emulator process."""

    def __init__(self, k, handle, pid, exe, arena, main, build):
        self.k, self.handle, self.pid, self.exe, self.arena, self.main = k, handle, pid, exe, arena, main
        self.build = build

    def close(self):
        if self.handle:
            self.k.CloseHandle(self.handle)
            self.handle = None

    # ---- raw access (game addresses) ----
    def read(self, addr, n):
        buf, got = ctypes.create_string_buffer(n), ctypes.c_size_t()
        if not self.k.ReadProcessMemory(self.handle, self.arena + addr, buf, n, ctypes.byref(got)) or got.value != n:
            raise LiveError('Lost contact with the game. Is it still running?')
        return buf.raw

    def write(self, addr, data):
        got = ctypes.c_size_t()
        if not self.k.WriteProcessMemory(self.handle, self.arena + addr, data, len(data), ctypes.byref(got)) \
                or got.value != len(data):
            raise LiveError('Could not write to the game. Is it still running?')

    def u16(self, addr):
        return struct.unpack('<H', self.read(addr, 2))[0]

    def u64(self, addr):
        return struct.unpack('<Q', self.read(addr, 8))[0]

    # ---- state ----
    def alive(self):
        try:
            return hashlib.sha256(self.read(self.main, 0x100)).hexdigest() == self.build.head
        except LiveError:
            return False

    def patch_loaded(self, ips):
        """True if every record of the mod's .ips patch is present in the game's code."""
        return all(self.read(self.main + off, len(data)) == data for off, data in ips_records(ips))

    def player(self):
        """Game address of the player object, or 0 before you are in the world."""
        holder = self.u64(self.main + self.build.player_ptr)
        return self.u64(holder + self.build.player) if holder else 0

    def form(self):
        """(form the mod is holding or 0, form the player is in right now or 0)."""
        p = self.player()
        return self.u16(self.main + self.build.form), (self.u16(p + self.build.current) if p else 0)

    def select(self, form):
        """Set the form the button combo turns you into; ZL + D-pad Left / Right go on from its place in the A-Z list."""
        self.write(self.main + self.build.selected, struct.pack('<H', form))

    def transform(self, form):
        """Turn the player into `form` now (0 = back to your character). Same writes as the button combos."""
        p = self.player()
        if not p:
            raise LiveError('Load into the world first, then try again.')
        target = struct.pack('<H', form or HUMAN)
        self.write(self.main + self.build.form, struct.pack('<H', form))
        self.write(p + self.build.desired, target)
        self.write(p + self.build.anim, struct.pack('<H', ANIM_TRANSFORM))
        self.write(p + self.build.state, target)
        self.write(p + self.build.go, b'\x01')


def _attach(k, pid, exe):
    handle = k.OpenProcess(PROCESS_ACCESS, False, pid)
    if not handle:
        return None
    mbi, addr = _MBI(), 0
    head, got = ctypes.create_string_buffer(0x100), ctypes.c_size_t()
    while k.VirtualQueryEx(handle, addr, ctypes.byref(mbi), ctypes.sizeof(mbi)):
        base, size = mbi.BaseAddress or 0, mbi.RegionSize
        if mbi.State == MEM_COMMIT and mbi.Type == MEM_MAPPED and size >= 0x100 \
                and k.ReadProcessMemory(handle, base, head, 0x100, ctypes.byref(got)) and got.value == 0x100 \
                and head.raw[:4] == b'\x01\0\0\0' and hashlib.sha256(head.raw).hexdigest() in BY_HEAD:
            build = BY_HEAD[hashlib.sha256(head.raw).hexdigest()]
            ptr = ctypes.create_string_buffer(8)
            if k.ReadProcessMemory(handle, base + build.self_ptr[0], ptr, 8, ctypes.byref(got)) and got.value == 8:
                main = struct.unpack('<Q', ptr.raw)[0] - build.self_ptr[1]
                game = Game(k, handle, pid, exe, base - main, main, build)
                if main > 0 and game.alive():
                    return game
        addr = base + size
        if addr >= 0x7FFFFFFF0000:
            break
    k.CloseHandle(handle)
    return None


def connect():
    """Find the running game. Raises LiveError with the reason when it can't."""
    if sys.platform != 'win32':
        raise LiveError('Changing form while playing only works on Windows.')
    pids = emulator_pids()
    if not pids:
        raise LiveError('No emulator is running.')
    k = _kernel32()
    for pid, exe in pids:
        game = _attach(k, pid, exe)
        if game:
            return game
    raise LiveError('An emulator is running, but Pokopia 2.0.x (update 655360) or 3.0.0 was not found in it. '
                    'Start the game first. Emulators other than the Yuzu family are not supported.')
