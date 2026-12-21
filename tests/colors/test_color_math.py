import pytest
from pytest import approx

from custom_components.thumbnail_colors.color_math import (
    hue_distance,
    lift,
    oklch_to_rgb,
    rgb_to_oklch,
)


def test_known_red():
    lightness, chroma, hue = rgb_to_oklch((255, 0, 0))
    assert lightness == approx(0.628, abs=0.002)
    assert chroma == approx(0.258, abs=0.002)
    assert hue == approx(29.2, abs=0.3)


@pytest.mark.parametrize(
    "rgb", [(230, 30, 40), (20, 110, 200), (128, 128, 128), (0, 0, 0), (255, 255, 255)]
)
def test_round_trip(rgb):
    assert all(abs(a - b) <= 1 for a, b in zip(oklch_to_rgb(*rgb_to_oklch(rgb)), rgb, strict=True))


def test_out_of_range_color_keeps_hue():
    rgb = oklch_to_rgb(0.7, 0.4, 150)
    assert hue_distance(rgb_to_oklch(rgb)[2], 150) < 3


def test_hue_distance_wraps():
    assert hue_distance(350, 10) == 20


def test_lift():
    assert lift((0, 0, 128)) == (0, 0, 255)
    assert lift((0, 0, 0)) == (255, 255, 255)


def test_lift_raises_saturation():
    assert lift((120, 155, 138)) == (150, 255, 204)
    assert lift((128, 128, 128)) == (255, 255, 255)
