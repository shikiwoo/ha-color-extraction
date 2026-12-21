"""Build small test images in memory."""

from __future__ import annotations

import io
from collections.abc import Iterable

from PIL import Image, ImageDraw

from custom_components.thumbnail_colors.color_math import RGB

type Box = tuple[tuple[int, int, int, int], RGB]


def make(
    size: tuple[int, int],
    background: RGB,
    boxes: Iterable[Box] = (),
    fmt: str = "PNG",
) -> bytes:
    """Return encoded image bytes: a background with filled boxes (corners inclusive)."""
    image = Image.new("RGB", size, background)
    draw = ImageDraw.Draw(image)
    for corners, rgb in boxes:
        draw.rectangle(corners, fill=rgb)
    out = io.BytesIO()
    image.save(out, format=fmt)
    return out.getvalue()


def close(a: RGB, b: RGB, tolerance: int = 6) -> bool:
    """True when every channel differs by at most the tolerance."""
    return all(abs(x - y) <= tolerance for x, y in zip(a, b, strict=True))
