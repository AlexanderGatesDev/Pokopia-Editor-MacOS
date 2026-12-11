import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import pokopia_extras as px
import pokopia_save as ps


@unittest.skipUnless(sys.platform == 'darwin', 'macOS save locations')
class SaveDiscoveryTests(unittest.TestCase):
    def test_discovers_nxnative_save_without_a_manual_search(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, HOME=home, XDG_CONFIG_HOME=home):
            slot = Path(home, 'Library/Application Support/nxnative', px.TITLE_ID, 'save/G00')
            slot.mkdir(parents=True)
            (slot / 'CMNDAT.BIN').write_bytes(struct.pack('<II', ps.MAGIC, ps.VERSION))
            self.assertEqual(px.default_save(), str(slot.parent))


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
