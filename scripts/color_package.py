"""Make the pure color modules importable without Home Assistant."""

from __future__ import annotations

import sys
import types
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_PACKAGE_DIRS = {
    "custom_components": REPO_ROOT / "custom_components",
    "custom_components.thumbnail_colors": REPO_ROOT / "custom_components" / "thumbnail_colors",
}


def register_color_package() -> None:
    """Register `custom_components` and `custom_components.thumbnail_colors` as stub packages.

    The real package `__init__` imports Home Assistant, which is not available on Windows.
    A stub with `__path__` set lets the Home Assistant-free submodules be imported directly.
    Safe to call repeatedly, with or without Home Assistant installed.
    """
    for name, path in _PACKAGE_DIRS.items():
        if name not in sys.modules:
            module = types.ModuleType(name)
            module.__path__ = [str(path)]
            sys.modules[name] = module
