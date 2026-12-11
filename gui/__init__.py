"""PySide6 user interface of the Pokopia save editor."""
import os
import sys


def packaged_data_dir():
    if sys.platform == 'darwin':
        return os.path.expanduser('~/Library/Application Support/Pokopia Editor')
    root = os.environ.get('APPDATA') or os.path.expanduser('~')
    folder = os.path.join(root, 'Pokopia Editor')
    old = os.path.join(root, 'Pokopia Save Editor')  # Windows releases before 1.2
    if not os.path.isdir(folder) and os.path.isdir(old):
        try:
            os.rename(old, folder)
        except OSError:
            return old
    return folder
