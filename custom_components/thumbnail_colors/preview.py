"""Draw the preview image. No Home Assistant imports."""

from __future__ import annotations

import io

from PIL import Image

from .scheme import ColorScheme, sample_gradient

PREVIEW_WIDTH = 480
_IMAGE_ROWS = 270
_BAND_ROWS = 60


def render_preview(image: Image.Image, scheme: ColorScheme) -> bytes:
    """PNG with the thumbnail, its palette, the main color and the gradient, top to bottom."""
    height = _IMAGE_ROWS + 3 * _BAND_ROWS
    canvas = Image.new("RGB", (PREVIEW_WIDTH, height), (0, 0, 0))

    fitted = image.convert("RGB")
    fitted.thumbnail((PREVIEW_WIDTH, _IMAGE_ROWS))
    canvas.paste(fitted, ((PREVIEW_WIDTH - fitted.width) // 2, (_IMAGE_ROWS - fitted.height) // 2))

    # Shares may add up to less than 1, so scale them to fill the row exactly.
    top, bottom = _IMAGE_ROWS, _IMAGE_ROWS + _BAND_ROWS
    total = sum(swatch.share for swatch in scheme.palette)
    covered = 0.0
    left = 0
    for swatch in scheme.palette:
        covered += swatch.share
        right = round(covered / total * PREVIEW_WIDTH)
        canvas.paste(swatch.rgb, (left, top, right, bottom))
        left = right

    top, bottom = bottom, bottom + _BAND_ROWS
    canvas.paste(scheme.main, (0, top, PREVIEW_WIDTH, bottom))

    top, bottom = bottom, bottom + _BAND_ROWS
    for x, rgb in enumerate(sample_gradient(scheme.gradient, PREVIEW_WIDTH)):
        canvas.paste(rgb, (x, top, x + 1, bottom))

    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()
