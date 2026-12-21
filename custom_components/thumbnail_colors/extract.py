"""Decode artwork, crop letterbox bars and build a palette. No Home Assistant imports."""

from __future__ import annotations

import io
import math
from collections import Counter
from dataclasses import dataclass

from PIL import Image

from .color_math import RGB, hue_distance, rgb_to_oklab, rgb_to_oklch

_MAX_PIXELS = 16_000_000
_BAR_MAX_CHANNEL = 24
_BAR_MAX_SHARE = 0.5
_WORK_LONG_SIDE = 160
_FAMILY_COLORS = 8
_NEUTRAL_COLORS = 32
_HUE_BIN_COUNT = 36
_FAMILY_RADIUS = 25
_CHROMA_WEIGHT_BIAS = 0.005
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
    """The artwork bytes could not be decoded as an image, or the image is too large."""


def open_artwork(data: bytes) -> Image.Image:
    """Decode artwork to an RGB image with black letterbox bars cropped off."""
    try:
        with Image.open(io.BytesIO(data)) as source:
            width, height = source.size
            if width * height > _MAX_PIXELS:
                raise ArtworkError(f"the picture is too large: {width} x {height} pixels")
            source.load()
            if "A" in source.getbands() or "transparency" in source.info:
                rgba = source.convert("RGBA")
                black = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
                image = Image.alpha_composite(black, rgba).convert("RGB")
            else:
                image = source.convert("RGB")
    except ArtworkError:
        raise
    except Exception as err:  # Pillow raises many types for broken or hostile files
        raise ArtworkError(f"cannot read artwork: {err}") from err
    return _crop_bars(image)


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


def _merge_close_colors(pixels: list[RGB], colors: int, total: int) -> list[list[float]]:
    """Quantize pixels, then merge colors that look alike.

    Each entry is [r, g, b, share] with float channels averaged by share.
    The share is relative to `total`, the pixel count of the whole picture.
    """
    flat = bytes(channel for pixel in pixels for channel in pixel)
    quantized = Image.frombytes("RGB", (len(pixels), 1), flat).quantize(
        colors=colors,
        method=Image.Quantize.MEDIANCUT,
        kmeans=2,
        dither=Image.Dither.NONE,
    )
    palette = quantized.getpalette() or []
    kept: list[list[float]] = []
    for count, index in sorted(quantized.getcolors() or [], reverse=True):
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
    return kept


def _merge_family(family: list[RGB], total: int) -> list[list[float]]:
    """Merge the shades of one hue family, keeping at least one color that can be used.

    If every shade is too small or gray, the whole family becomes its real color nearest the
    average. The average itself could count as gray, but every pixel of a family is colorful.
    """
    entries = _merge_close_colors(family, _FAMILY_COLORS, total)
    if any(
        share >= _MIN_SHARE and not is_neutral((round(r), round(g), round(b)))
        for r, g, b, share in entries
    ):
        return entries
    average = tuple(sum(channel) / len(family) for channel in zip(*family, strict=True))
    nearest = min(Counter(family), key=lambda rgb: math.dist(rgb, average))
    return [[*nearest, len(family) / total]]


def _next_hue_family(colorful: Counter[RGB], hues: dict[RGB, tuple[float, float]]) -> float:
    """The hue with the most chroma around it, from 10 degree bins and their neighbors."""
    bins = [0.0] * _HUE_BIN_COUNT
    bin_width = 360 / _HUE_BIN_COUNT
    for rgb, count in colorful.items():
        chroma, hue = hues[rgb]
        bins[int(hue // bin_width) % _HUE_BIN_COUNT] += (
            chroma - _NEUTRAL_CHROMA + _CHROMA_WEIGHT_BIAS
        ) * count
    best = max(
        range(_HUE_BIN_COUNT),
        key=lambda i: bins[i - 1] + bins[i] + bins[(i + 1) % _HUE_BIN_COUNT],
    )
    return best * bin_width + bin_width / 2


def _split_pixels(image: Image.Image) -> tuple[list[list[RGB]], list[RGB], int]:
    """Split pixels into hue families of colorful pixels and one list of neutral pixels."""
    pixels = list(image.get_flattened_data())
    total = len(pixels)
    neutral: list[RGB] = []
    colorful: Counter[RGB] = Counter()
    hues: dict[RGB, tuple[float, float]] = {}
    for rgb, count in Counter(pixels).items():
        if is_neutral(rgb):
            neutral.extend([rgb] * count)
        else:
            _, chroma, hue = rgb_to_oklch(rgb)
            hues[rgb] = (chroma, hue)
            colorful[rgb] = count

    families: list[list[RGB]] = []
    while sum(colorful.values()) >= total * _MIN_SHARE:
        center = _next_hue_family(colorful, hues)
        members = [rgb for rgb in colorful if hue_distance(hues[rgb][1], center) <= _FAMILY_RADIUS]
        family = Counter({rgb: colorful.pop(rgb) for rgb in members})
        if family.total() >= total * _MIN_SHARE:
            families.append(list(family.elements()))
    return families, neutral, total


def extract_palette(image: Image.Image) -> list[Swatch]:
    """Return up to five swatches, largest share first."""
    small = image.convert("RGB")
    small.thumbnail((_WORK_LONG_SIDE, _WORK_LONG_SIDE), resample=Image.Resampling.NEAREST)
    families, neutral, total = _split_pixels(small)

    kept: list[list[float]] = []
    for family in families:
        kept += _merge_family(family, total)
    if neutral:
        kept += _merge_close_colors(neutral, _NEUTRAL_COLORS, total)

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
