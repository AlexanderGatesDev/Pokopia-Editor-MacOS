# Run on the target OS: python -m PyInstaller PokopiaEditor.spec --noconfirm
import sys
sys.path.insert(0, SPECPATH)
from version import VERSION, VERSION_STR

a = Analysis(
    ['pokopia_gui.py'],
    pathex=['.'],
    datas=[('data', 'data'), ('mods', 'mods'), ('LICENSE', '.')],
    hiddenimports=[
        'gui.pages.overview', 'gui.pages.bag', 'gui.pages.residents', 'gui.pages.moves',
        'gui.pages.wardrobe', 'gui.pages.collection', 'gui.pages.map', 'gui.pages.photos', 'gui.pages.backups', 'gui.pages.advanced', 'gui.pages.mods', 'gui.pages.quests', 'gui.pages.welcome', 'gui.pages.settings',
        'gui.view3d', 'gui.mesh3d', 'gui.models3d', 'gui.modelbuild', 'gui.tour3d', 'pokopia_models',
    ],
    excludes=['tkinter', 'unittest', 'pydoc', 'test'],
)
pyz = PYZ(a.pure)
if sys.platform == 'darwin':
    from PyInstaller.utils.osx import macosx_version_min

    min_os = max(macosx_version_min(path) for _, path, kind in a.binaries if kind in ('BINARY', 'EXTENSION'))
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='PokopiaEditor', console=False, upx=False)
    app = BUNDLE(
        exe, a.binaries, a.datas,
        name='Pokopia Editor.app',
        icon='data/app.png',
        bundle_identifier='io.github.alexandergatesdev.pokopia-editor',
        version=VERSION_STR,
        info_plist={'CFBundleVersion': VERSION_STR, 'LSMinimumSystemVersion': '.'.join(map(str, min_os))},
    )
else:
    from PyInstaller.utils.win32.versioninfo import (VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable,
                                                     StringStruct, VarFileInfo, VarStruct)

    file_version = VERSION + (0,)
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=file_version, prodvers=file_version),
        kids=[
            StringFileInfo([StringTable('040904B0', [
                StringStruct('FileDescription', 'Pokopia Editor'),
                StringStruct('ProductName', 'Pokopia Editor'),
                StringStruct('FileVersion', VERSION_STR),
                StringStruct('ProductVersion', VERSION_STR),
                StringStruct('OriginalFilename', 'PokopiaEditor.exe'),
            ])]),
            VarFileInfo([VarStruct('Translation', [1033, 1200])]),
        ],
    )
    exe = EXE(
        pyz, a.scripts, a.binaries, a.datas, [],
        name='PokopiaEditor',
        icon='data/app.ico',
        version=version_info,
        console=False,
        upx=False,
    )
