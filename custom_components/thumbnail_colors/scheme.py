"""Pick the main color and build a gradient. No Home Assistant imports."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .color_math import RGB, hue_distance, lift, oklch_to_rgb, rgb_to_oklch
from .extract import Swatch, is_neutral, score

_MIN_SPACING = 15
_MAX_MATCHES = 4
_NEIGHBOR_SHIFT = 28
_WHITE_GRADIENT: tuple[RGB, ...] = ((255, 244, 229), (255, 255, 255), (235, 243, 255))

# (name, hue offsets from the main color, tolerance in degrees), in priority order.
_SCHEMES: tuple[tuple[str, tuple[int, ...], int], ...] = (
    ("analogous", (0,), 50),
    ("complementary", (180,), 25),
    ("split_complementary", (150, 210), 15),
    ("triadic", (120, 240), 20),
)


@dataclass(frozen=True)
class ColorScheme:
    """The main color for static LEDs and a gradient for addressable strips."""

    main: RGB
    palette: tuple[Swatch, ...]
    gradient: tuple[RGB, ...]
    name: str


def _hue(rgb: RGB) -> float:
    return rgb_to_oklch(rgb)[2]


def _match(
    main: Swatch, others: Sequence[Swatch], offsets: tuple[int, ...], tolerance: int
) -> list[Swatch]:
    """Others that fit the scheme and keep their distance from every color taken."""
    main_hue = _hue(main.rgb)
    taken = [main_hue]
    matches: list[Swatch] = []
    for swatch in others:
        if len(matches) == _MAX_MATCHES:
            break
        hue = _hue(swatch.rgb)
        fits = any(hue_distance(hue, main_hue + offset) <= tolerance for offset in offsets)
        if fits and all(hue_distance(hue, t) >= _MIN_SPACING for t in taken):
            matches.append(swatch)
            taken.append(hue)
    return matches


def _order_gradient(colors: list[RGB]) -> tuple[RGB, ...]:
    """Sort by hue, then start just after the largest hue gap."""
    ordered = sorted(colors, key=_hue)
    hues = [_hue(c) for c in ordered]
    gaps = [(hues[(i + 1) % len(hues)] - hues[i]) % 360 for i in range(len(hues))]
    start = (gaps.index(max(gaps)) + 1) % len(ordered)
    return tuple(ordered[start:] + ordered[:start])


def build_scheme(palette: Sequence[Swatch]) -> ColorScheme:
    """Pick the most interesting non-neutral color and a gradient around it."""
    colorful = sorted((s for s in palette if not is_neutral(s.rgb)), key=score, reverse=True)
    if not colorful:
        return ColorScheme((255, 255, 255), tuple(palette), _WHITE_GRADIENT, "white")

    main, others = colorful[0], colorful[1:]
    best_name, best_matches, best_total = "analogous", [], -1.0
    for name, offsets, tolerance in _SCHEMES:
        matches = _match(main, others, offsets, tolerance)
        total = sum(score(s) for s in matches)
        if matches and total > best_total:
            best_name, best_matches, best_total = name, matches, total
    if best_total < 0:
        best_matches = []

    main_rgb = lift(main.rgb)
    colors = [main_rgb, *(lift(s.rgb) for s in best_matches)]
    if len(best_matches) < 2:
        lightness, chroma, hue = rgb_to_oklch(main_rgb)
        for shift in (-_NEIGHBOR_SHIFT, _NEIGHBOR_SHIFT):
            neighbor = lift(oklch_to_rgb(lightness, chroma, (hue + shift) % 360))
            if all(hue_distance(_hue(neighbor), _hue(c)) >= _MIN_SPACING for c in colors):
                colors.append(neighbor)
    return ColorScheme(main_rgb, tuple(palette), _order_gradient(colors), best_name)


def sample_gradient(colors: Sequence[RGB], steps: int) -> list[RGB]:
    """Spread colors evenly over `steps` samples, blending in OKLCH the short way round."""
    if steps <= 1:
        return [colors[0]]
    if len(colors) == 1:
        return [colors[0]] * steps
    samples: list[RGB] = []
    for i in range(steps):
        position = i * (len(colors) - 1) / (steps - 1)
        index = min(int(position), len(colors) - 2)
        t = position - index
        if t == 0:
            samples.append(colors[index])
        elif t == 1:
            samples.append(colors[index + 1])
        else:
            samples.append(_blend(colors[index], colors[index + 1], t))
    samples[-1] = colors[-1]
    return samples


def _blend(a: RGB, b: RGB, t: float) -> RGB:
    la, ca, ha = rgb_to_oklch(a)
    lb, cb, hb = rgb_to_oklch(b)
    delta = (hb - ha + 180) % 360 - 180
    return oklch_to_rgb(la + (lb - la) * t, ca + (cb - ca) * t, (ha + delta * t) % 360)
