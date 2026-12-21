"""RGB <-> OKLCH conversion. Pure Python, no Home Assistant imports."""

from __future__ import annotations

import colorsys
import math

type RGB = tuple[int, int, int]

# Björn Ottosson's OKLab matrices (https://bottosson.github.io/posts/oklab/).
_EPSILON = 1e-6
_CHROMA_STEP = 0.97
_LIFT_SATURATION_POWER = 0.6


def _srgb_to_linear(value: int) -> float:
    v = value / 255
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(value: float) -> float:
    return 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055


def rgb_to_oklab(rgb: RGB) -> tuple[float, float, float]:
    """Convert sRGB (0-255) to OKLab."""
    r, g, b = (_srgb_to_linear(v) for v in rgb)
    l_ = math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m_ = math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s_ = math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return (
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    )


def rgb_to_oklch(rgb: RGB) -> tuple[float, float, float]:
    """Convert sRGB (0-255) to OKLCH: lightness 0-1, chroma, hue in degrees 0-360."""
    lightness, a, b = rgb_to_oklab(rgb)
    return lightness, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def _oklab_to_linear_rgb(lightness: float, a: float, b: float) -> tuple[float, float, float]:
    l_ = lightness + 0.3963377774 * a + 0.2158037573 * b
    m_ = lightness - 0.1055613458 * a - 0.0638541728 * b
    s_ = lightness - 0.0894841775 * a - 1.2914855480 * b
    l3, m3, s3 = l_**3, m_**3, s_**3
    return (
        4.0767416621 * l3 - 3.3077115913 * m3 + 0.2309699292 * s3,
        -1.2684380046 * l3 + 2.6097574011 * m3 - 0.3413193965 * s3,
        -0.0041960863 * l3 - 0.7034186147 * m3 + 1.7076147010 * s3,
    )


def oklch_to_rgb(l: float, c: float, h: float) -> RGB:  # noqa: E741
    """Convert OKLCH to sRGB. Out-of-range colors lose chroma but keep their hue."""
    hue = math.radians(h)
    while True:
        linear = _oklab_to_linear_rgb(l, c * math.cos(hue), c * math.sin(hue))
        if c <= _EPSILON or all(-_EPSILON <= v <= 1 + _EPSILON for v in linear):
            break
        c *= _CHROMA_STEP
    r, g, b = (round(min(max(_linear_to_srgb(v), 0.0), 1.0) * 255) for v in linear)
    return r, g, b


def hue_distance(a: float, b: float) -> float:
    """Shortest angular distance between two hues in degrees (0-180)."""
    diff = abs(a - b) % 360
    return min(diff, 360 - diff)


def lift(rgb: RGB) -> RGB:
    """Scale a color so its largest channel is 255, then make it more vivid. Black becomes white."""
    peak = max(rgb)
    if peak == 0:
        return 255, 255, 255
    scaled = (round(v * 255 / peak) for v in rgb)
    hue, saturation, _ = colorsys.rgb_to_hsv(*(v / 255 for v in scaled))
    r, g, b = colorsys.hsv_to_rgb(hue, saturation**_LIFT_SATURATION_POWER, 1.0)
    return round(r * 255), round(g * 255), round(b * 255)
