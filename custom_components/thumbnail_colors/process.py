"""One call from artwork bytes to a color scheme and preview. No Home Assistant imports."""

from __future__ import annotations

from dataclasses import dataclass

from .extract import extract_palette, open_artwork
from .preview import render_preview
from .scheme import ColorScheme, build_scheme


@dataclass(frozen=True)
class Result:
    """The scheme picked from one picture and its preview image (PNG)."""

    scheme: ColorScheme
    preview: bytes


def process_artwork(data: bytes) -> Result:
    """Decode artwork and build its scheme and preview. Raises ArtworkError for bad data."""
    image = open_artwork(data)
    scheme = build_scheme(extract_palette(image))
    return Result(scheme, render_preview(image, scheme))
