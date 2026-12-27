import os
import sys

# Vercel root directory is frontend/, so expose the sibling backend package.
_HERE = os.path.dirname(os.path.abspath(__file__))
for _candidate in (
    os.path.join(_HERE, '..', '..', 'backend'),
    os.path.join(os.getcwd(), '..', 'backend'),
    os.path.join(os.getcwd(), 'backend'),
):
    _path = os.path.normpath(_candidate)
    if os.path.isfile(os.path.join(_path, 'app.py')) and _path not in sys.path:
        sys.path.insert(0, _path)
        break

from app import app  # noqa: E402,F401
