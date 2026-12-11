"""Pokopia Editor - the window.

  python pokopia_gui.py [SAVE_FOLDER] [--theme dark|light] [--screenshot DIR]

The interface uses PySide6 and Pillow.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

NEEDS = f'Pokopia Editor needs PySide6. Install it with\n\n    "{sys.executable}" -m pip install PySide6-Essentials pillow'


def main():
    try:
        import PySide6  # noqa: F401
    except ImportError:
        try:
            import tkinter.messagebox as mb
            mb.showerror('Pokopia Editor', NEEDS)
        except Exception:
            print(NEEDS, file=sys.stderr)
        sys.exit(1)
    from gui.app import main as qt_main
    sys.exit(qt_main())


if __name__ == '__main__':
    main()
