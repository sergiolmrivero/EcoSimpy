# conftest.py — pytest configuration hook
#
# The project root contains a stub __init__.py which causes pytest to treat
# the workspace folder as the EcoSimpy package, shadowing the real package
# installed from src/EcoSimpy.  This file runs before any test collection and
# patches sys.modules so that EcoSimpy always resolves to the installed src
# package (registered via the editable-install .pth file in site-packages).

import sys
import importlib

# Remove stale EcoSimpy entries that pytest may have cached from the root stub.
for _key in list(sys.modules.keys()):
    if _key == "EcoSimpy" or _key.startswith("EcoSimpy."):
        del sys.modules[_key]

# Re-import EcoSimpy via the normal import machinery.  At this point the only
# EcoSimpy visible on sys.path is the editable-install one from src/ (via
# __editable__.ecosimpy-*.pth in site-packages), or src/ itself via the
# pytest pythonpath setting.
import EcoSimpy  # noqa: E402 — must be after the cleanup above
