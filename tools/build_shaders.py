"""Compile the 3D view's shaders (gui/shaders/*.vert, *.frag) into data/shaders/*.qsb.

  .build-venv\\Scripts\\python tools\\build_shaders.py

Needs Qt's shader baker (qsb), which comes with PySide6-Addons. It lives in a separate, development-only venv
(.tools-venv, not shipped):  py -3.14 -m venv .tools-venv  then  .tools-venv\\Scripts\\pip install PySide6-Addons==6.12.0
On macOS use qsb on PATH, or set QSB to its path. The .qsb files are committed, so building the app does not need qsb.
With the Windows SDK's fxc.exe (found by itself, or FXC = its path) the Direct3D 11 bytecode is compiled here too and
stored in the .qsb files, so the editor does not compile its shaders when the 3D view first opens (half a second).
Each shader is compiled as '#version 440' + gui/shaders/common.glsl + its own source (where a line #include "x.glsl"
brings in another file of gui/shaders), into SPIR-V, GLSL 330, HLSL 5.0 (Direct3D 11) and MSL 1.2 (Metal).
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(HERE, 'gui', 'shaders')
OUT = os.path.join(HERE, 'data', 'shaders')
QSB = os.environ.get('QSB') or (shutil.which('qsb') if sys.platform == 'darwin' else
                                os.path.join(HERE, '.tools-venv', 'Lib', 'site-packages', 'PySide6', 'qsb.exe'))


def find_fxc():
    """fxc.exe of the newest Windows 10/11 SDK, or None."""
    if os.environ.get('FXC'):
        return os.environ['FXC'] if os.path.isfile(os.environ['FXC']) else None
    root = os.path.join(os.environ.get('ProgramFiles(x86)') or r'C:\Program Files (x86)', 'Windows Kits', '10', 'bin')
    found = sorted(glob.glob(os.path.join(root, '10.*', 'x64', 'fxc.exe')),
                   key=lambda p: [int(x) for x in os.path.basename(os.path.dirname(os.path.dirname(p))).split('.')])
    return found[-1] if found else None


def main():
    if not QSB or not os.path.isfile(QSB):
        print(f'qsb not found at {QSB}\n{__doc__}')
        return 2
    os.makedirs(OUT, exist_ok=True)
    fxc = find_fxc()
    env = dict(os.environ)
    if fxc:
        env['PATH'] = os.path.dirname(fxc) + os.pathsep + env.get('PATH', '')
        print(f'Direct3D bytecode with {fxc}')
    else:
        print('fxc.exe not found (Windows SDK): HLSL source only, the editor compiles it when the 3D view opens')
    with open(os.path.join(SRC, 'common.glsl'), encoding='utf-8') as f:
        common = f.read()
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        for path in sorted(glob.glob(os.path.join(SRC, '*.vert')) + glob.glob(os.path.join(SRC, '*.frag'))):
            name = os.path.basename(path)
            with open(path, encoding='utf-8') as f:
                body = f.read()
            # '#include "x.glsl"' pulls in another file of gui/shaders
            lines = []
            for line in body.splitlines():
                if line.startswith('#include "'):
                    with open(os.path.join(SRC, line.split('"')[1]), encoding='utf-8') as f:
                        lines.append(f.read())
                else:
                    lines.append(line)
            body = '\n'.join(lines) + '\n'
            # keep line numbers of the shader's own source readable in error messages
            src = f'#version 440\n{common}\n#line 1\n{body}'
            tmp_path = os.path.join(tmp, name)
            with open(tmp_path, 'w', encoding='utf-8', newline='\n') as f:
                f.write(src)
            out = os.path.join(OUT, name + '.qsb')
            r = subprocess.run([QSB, '--glsl', '330', '--hlsl', '50', '--msl', '12'] + (['-c'] if fxc else []) + ['-o', out, tmp_path],
                               capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
            if r.returncode:
                bad += 1
                print(f'{name}: FAILED\n{r.stdout}{r.stderr}')
            else:
                print(f'{name}: {os.path.getsize(out):,} bytes')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
