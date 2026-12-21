"""Decode artwork, crop letterbox bars and build a palette. No Home Assistant imports."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

from PIL import Image

from .color_math import RGB, rgb_to_oklab, rgb_to_oklch

_BAR_MAX_CHANNEL = 24
_BAR_MAX_SHARE = 0.5
_WORK_SIZE = (100, 100)
_QUANTIZE_COLORS = 32
_MERGE_DISTANCE = 0.09
_MIN_SHARE = 0.01
_NEUTRAL_CHROMA = 0.04
_NEUTRAL_DARK = 0.18
_NEUTRAL_LIGHT = 0.97
_PALETTE_SIZE = 5


@dataclass(frozen=True)
class Swatch:
    """A palette color and the fraction of the picture it covers."""

    rgb: RGB
    share: float


class ArtworkError(ValueError):
    """The artwork bytes could not be decoded as an image."""


def open_artwork(data: bytes) -> Image.Image:
    """Decode artwork to an RGB image with black letterbox bars cropped off."""
    try:
        with Image.open(io.BytesIO(data)) as source:
            source.load()
            if "A" in source.getbands() or "transparency" in source.info:
                rgba = source.convert("RGBA")
                black = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
                image = Image.alpha_composite(black, rgba).convert("RGB")
            else:
                image = source.convert("RGB")
        return _crop_bars(image)
    except Exception as err:  # Pillow raises many types for broken or hostile files
        raise ArtworkError(f"cannot read artwork: {err}") from err


def _is_bar(image: Image.Image, box: tuple[int, int, int, int]) -> bool:
    return max(high for _, high in image.crop(box).getextrema()) <= _BAR_MAX_CHANNEL


def _bar_run(image: Image.Image, length: int, box_at) -> int:
    """Count bar lines from index 0 inward, stopping at the first line that isn't a bar."""
    count = 0
    while count < length and _is_bar(image, box_at(count)):
        count += 1
    return count


def _crop_bars(image: Image.Image) -> Image.Image:
    width, height = image.size
    top = _bar_run(image, height, lambda i: (0, i, width, i + 1))
    bottom = _bar_run(image, height, lambda i: (0, height - 1 - i, width, height - i))
    left = _bar_run(image, width, lambda i: (i, 0, i + 1, height))
    right = _bar_run(image, width, lambda i: (width - 1 - i, 0, width - i, height))
    if top + bottom >= height * _BAR_MAX_SHARE:
        top = bottom = 0
    if left + right >= width * _BAR_MAX_SHARE:
        left = right = 0
    if not (top or bottom or left or right):
        return image
    return image.crop((left, top, width - right, height - bottom))


def is_neutral(rgb: RGB) -> bool:
    """True for white, black and gray: too little chroma, too dark or too light."""
    lightness, chroma, _ = rgb_to_oklch(rgb)
    return chroma < _NEUTRAL_CHROMA or lightness < _NEUTRAL_DARK or lightness > _NEUTRAL_LIGHT


def score(swatch: Swatch) -> float:
    """How interesting a swatch is: colorful and reasonably large."""
    _, chroma, _ = rgb_to_oklch(swatch.rgb)
    return max(0.0, chroma - _NEUTRAL_CHROMA) * math.sqrt(swatch.share)


def _distance(a: RGB, b: RGB) -> float:
    return math.dist(rgb_to_oklab(a), rgb_to_oklab(b))


def extract_palette(image: Image.Image) -> list[Swatch]:
    """Return up to five swatches, largest share first."""
    small = image.convert("RGB")
    small.thumbnail(_WORK_SIZE)
    quantized = small.quantize(
        colors=_QUANTIZE_COLORS,
        method=Image.Quantize.MEDIANCUT,
        kmeans=2,
        dither=Image.Dither.NONE,
    )
    palette = quantized.getpalette() or []
    total = small.width * small.height
    groups = sorted(quantized.getcolors() or [], reverse=True)

    # Each kept entry is [r, g, b, share] with float channels, averaged by share.
    kept: list[list[float]] = []
    for count, index in groups:
        rgb = tuple(palette[index * 3 : index * 3 + 3])
        share = count / total
        for entry in kept:
            current = (round(entry[0]), round(entry[1]), round(entry[2]))
            if _distance(rgb, current) < _MERGE_DISTANCE:
                combined = entry[3] + share
                for channel in range(3):
                    entry[channel] = (entry[channel] * entry[3] + rgb[channel] * share) / combined
                entry[3] = combined
                break
        else:
            kept.append([*rgb, share])

    swatches = sorted(
        (
            Swatch((round(r), round(g), round(b)), share)
            for r, g, b, share in kept
            if share >= _MIN_SHARE
        ),
        key=lambda s: s.share,
        reverse=True,
    )
    chosen = swatches[:_PALETTE_SIZE]
    colorful = [s for s in swatches if not is_neutral(s.rgb)]
    if colorful:
        best = max(colorful, key=score)
        if best not in chosen:
            chosen[-1] = best
    return chosen
