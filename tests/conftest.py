"""Shared pytest setup."""

from __future__ import annotations

import importlib.util

from scripts.color_package import register_color_package

collect_ignore: list[str] = []

if importlib.util.find_spec("homeassistant") is None:
    # Home Assistant does not run on Windows: import the color modules without the package
    # __init__ and skip the Home Assistant tests.
    register_color_package()
    collect_ignore = ["ha"]
