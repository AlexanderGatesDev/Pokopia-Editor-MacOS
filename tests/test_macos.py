import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

import pokopia_extras as px
import pokopia_island as pi
import pokopia_save as ps


class CommonFormatTests(unittest.TestCase):
    def cmndat(self, version, raw):
        header = bytearray(ps.HEADER_SIZE)
        payload = zlib.compress(raw)
        struct.pack_into('<5I', header, 0, ps.MAGIC, version, 0x40001, 1, len(header) + len(payload))
        return bytes(header) + payload + b'padding'

    def test_known_versions_round_trip_and_reject_wrong_sizes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'CMNDAT.BIN')
            for version, size in ((0x0200017D, 0x470CED), (0x02000258, 0x47BAA5)):
                with self.subTest(version=hex(version)):
                    original = self.cmndat(version, bytes(size))
                    path.write_bytes(original)
                    save = ps.CommonSave(path)
                    self.assertEqual(save.to_bytes(), original)
                    path.write_bytes(self.cmndat(version, bytes(size - 1)))
                    with self.assertRaises(ps.FormatError):
                        ps.CommonSave(path)
            path.write_bytes(self.cmndat(0x02000259, bytes(0x47BAA5)))
            with self.assertRaises(ps.FormatError):
                ps.CommonSave(path)

    def test_edit_3_0_folder_preserves_other_bytes_and_2_0_backup(self):
        raw = bytearray(0x47BAA5)
        raw[0x478A9A:0x478A9E] = b'Ada\0'
        struct.pack_into('<IB', raw, 0x479AA2, 91, 9)
        raw[0x40FC18] = 7
        raw[0x40FBA0] = 0xA5
        raw[ps.INV_OFS] = 42
        original = self.cmndat(0x02000258, raw)
        backup = self.cmndat(0x0200017D, bytes(0x470CED))
        with tempfile.TemporaryDirectory() as temp:
            source, output = Path(temp, 'source'), Path(temp, 'output')
            for slot, blob in (('G00', original), ('B00', backup)):
                (source / slot).mkdir(parents=True)
                (source / slot / 'CMNDAT.BIN').write_bytes(blob)
            folder = ps.SaveFolder(source)
            common = folder.common
            self.assertEqual(common.player_name, 'Ada')
            self.assertEqual(common.get_slot(0)[:2], (91, 9))
            self.assertEqual(folder.game_backup().layout.game, '2.0.x')
            common.player_name = 'Sky'
            common.set_count(0, 77)
            common.coins = 12345
            common.set_flag(82, True)
            common.set_quest_state(1, 4)
            common.learn_reaction(6)
            common.unlock_wardrobe([2403])
            self.assertTrue(common.pending_changes())
            common.commit('Edit 3.0.0')
            common.undo()
            self.assertEqual(common.to_bytes(), original)
            common.redo()
            folder.write(out_folder=output)
            raw[0x478A9A:0x478A9E] = b'Sky\0'
            raw[0x479AA6] = 77
            struct.pack_into('<i', raw, 0x477A35, 12345)
            raw[0x227DEA + 10] = 4
            struct.pack_into('<H', raw, 0x228E42 + 2, 4)
            raw[0x40FB19 + 6] = 1
            raw[0x40FC18 + 2] = 6
            raw[0x40D22B + 2403] = 1
            reopened = ps.SaveFolder(output).common
            self.assertEqual(reopened.version, 0x02000258)
            self.assertEqual(reopened.data, raw)
            self.assertEqual((output / 'B00/CMNDAT.BIN').read_bytes(), backup)
            self.assertEqual((source / 'G00/CMNDAT.BIN').read_bytes(), original)


class IslandFormatTests(unittest.TestCase):
    def test_3_0_island_uses_its_own_tables_and_rejects_mixed_layouts(self):
        raw = bytearray(0x83FFDB8)
        raw[0x5907F2:0x5907F2 + 8192] = b'\xff' * 8192
        struct.pack_into('<H', raw, 0x5907F2, 0)
        struct.pack_into('<i', raw, 0x5927F6, 2)
        struct.pack_into('<4I', raw, 0x5927FA + 16, 0xFFFFFFFF, 1, 16, 0)
        struct.pack_into('<I', raw, 0x12127FA + 4, 1 << 12)
        struct.pack_into('<9hI', raw, 0x4C90C5, 0, 0, 0, 3, 2, 3, 1, 1, 1, 5)
        struct.pack_into('<H', raw, 0x23FFEDC, 0x7FF)
        payload = zlib.compress(raw, 1)
        del raw
        header = bytearray(0x124)
        struct.pack_into('<5I', header, 0, ps.MAGIC, 0x0300025D, 0x40001, 1, len(header) + len(payload))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, 'STGDAT03.BIN')
            path.write_bytes(header + payload)
            island = pi.Island(path, 3)
            self.assertEqual((island.chunks, island.count(), len(island.objects)), (1, 2, 1))
            self.assertEqual([(h.uid, h.type) for h in island.habitats], [(101, 5)])
            self.assertEqual(island.get_cell(0, 0, 0), 0x7FF)
            struct.pack_into('<I', header, 4, 0x0300018B)
            with self.assertRaisesRegex(pi.EditError, 'different save format'):
                island.load_layout(header + payload)
            struct.pack_into('<I', header, 4, 0x0300025E)
            with self.assertRaisesRegex(ps.FormatError, 'Unsupported island version'):
                pi.decode(header + payload)
            island.set_cell(0, 1, 0, 1)
            self.assertEqual(island.set_paint([1], 0, 2), 1)
            self.assertEqual(struct.unpack_from('<I', island.d, 0x5927FA + 16 + 12)[0], 2)
            island.commit('Edit island')
            blob = island.to_bytes()
            self.assertEqual(struct.unpack_from('<I', blob, 4)[0], 0x0300025D)
            island.validate(blob)
            island.undo()
            self.assertEqual(island.get_cell(0, 1, 0), 0)
            self.assertEqual(island.by_handle[1].extra, 0)
            self.assertEqual(island.to_bytes(), path.read_bytes())


@unittest.skipUnless(sys.platform == 'darwin', 'macOS save locations')
class SaveDiscoveryTests(unittest.TestCase):
    def test_discovers_nxnative_save_without_a_manual_search(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, HOME=home, XDG_CONFIG_HOME=home):
            slot = Path(home, 'Library/Application Support/nxnative', px.TITLE_ID, 'save/G00')
            slot.mkdir(parents=True)
            for version in (0x0200017D, 0x02000258, 0x02000259):
                with self.subTest(version=hex(version)):
                    (slot / 'CMNDAT.BIN').write_bytes(struct.pack('<II', ps.MAGIC, version))
                    expected = str(slot.parent) if version != 0x02000259 else None
                    self.assertEqual(px.default_save(), expected)


@unittest.skipUnless(sys.platform == 'darwin', 'macOS process check')
class EmulatorCheckTests(unittest.TestCase):
    def test_detects_app_executables_not_directory_names(self):
        processes = ('/Applications/My Games/Ryujinx.app/Contents/MacOS/Ryujinx\n'
                     '/Applications/NXNative.app/Contents/MacOS/nxnative\n/Users/test/eden/unrelated\n')
        with patch.object(px.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, processes)):
            self.assertEqual(px.running_emulators(), ['nxnative', 'ryujinx'])

    def test_failed_check_is_not_reported_as_safe(self):
        with patch.object(px.subprocess, 'run', side_effect=subprocess.TimeoutExpired('ps', 8)):
            with self.assertLogs('pokopia_extras', level='WARNING'):
                self.assertIsNone(px.running_emulators())


@unittest.skipUnless(sys.platform == 'darwin', 'requires macOS graphics')
class MacGraphicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != 'cocoa':
            raise unittest.SkipTest('requires the Cocoa platform plugin')

    def test_toolbar_icons_have_visible_pixels(self):
        from gui import theme
        for action, glyph in theme.G.items():
            with self.subTest(action=action):
                image = theme.glyph_pixmap(glyph, 18, 'white', dpr=2).toImage()
                self.assertTrue(any(image.pixelColor(x, y).alpha()
                                    for y in range(image.height()) for x in range(image.width())))

    def test_island_view_creates_metal_pipelines(self):
        from gui.view3d import View3D
        view = View3D()
        self.addCleanup(view.close)
        view.resize(320, 240)
        view.show()
        self.app.processEvents()
        frame = view.grabFramebuffer()
        self.assertEqual(view.api(), view.Api.Metal)
        self.assertIsNone(view.error)
        self.assertFalse(frame.isNull())
