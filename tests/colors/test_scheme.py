import pytest

from custom_components.thumbnail_colors.color_math import hue_distance, rgb_to_oklch
from custom_components.thumbnail_colors.extract import extract_palette, is_neutral, open_artwork
from custom_components.thumbnail_colors.scheme import build_scheme, sample_gradient
from tests.colors.pictures import close, make

W = (480, 270)
RED_BOX = ((200, 100, 279, 179), (230, 30, 40))


def scheme_of(background, boxes=()):
    scheme = build_scheme(extract_palette(open_artwork(make(W, background, boxes))))
    assert scheme.main in scheme.gradient
    assert 3 <= len(scheme.gradient) <= 5
    return scheme


@pytest.mark.parametrize("background", [(96, 104, 112), (70, 90, 120)])
def test_small_vivid_accent_beats_dull_background(background):
    assert close(scheme_of(background, [RED_BOX]).main, (255, 20, 32))


def test_vivid_background_beats_small_accent():
    assert close(scheme_of((40, 90, 200), [RED_BOX]).main, (32, 102, 255))


def test_mostly_dark_picture_uses_its_color():
    assert close(
        scheme_of((8, 8, 10), [((300, 150, 419, 239), (20, 30, 110))]).main, (29, 55, 255), 10
    )


@pytest.mark.parametrize("boxes", [[], [((240, 0, 479, 269), (255, 255, 255))]])
def test_only_neutrals_gives_white(boxes):
    scheme = scheme_of((0, 0, 0), boxes)
    assert (scheme.main, scheme.name) == ((255, 255, 255), "white")
    assert scheme.gradient == ((255, 244, 229), (255, 255, 255), (235, 243, 255))


def test_one_color_gets_neighbors():
    scheme = scheme_of((40, 90, 200))
    assert (len(scheme.gradient), scheme.name) == (3, "analogous")
    hue = rgb_to_oklch(scheme.main)[2]
    assert all(hue_distance(rgb_to_oklch(c)[2], hue) < 40 for c in scheme.gradient)


def test_opposite_colors():
    scheme = scheme_of((230, 120, 20), [((240, 0, 479, 269), (20, 110, 200))])
    assert scheme.name == "complementary"
    assert any(close(c, (16, 135, 255)) for c in scheme.gradient)


def test_three_even_colors():
    scheme = scheme_of(
        (220, 40, 40),
        [((160, 0, 319, 269), (40, 170, 60)), ((320, 0, 479, 269), (50, 70, 220))],
    )
    assert (len(scheme.gradient), scheme.name) == (3, "triadic")


def test_shades_of_one_hue_are_not_repeated():
    gradient = scheme_of((0, 0, 255), [((240, 0, 479, 269), (0, 0, 120))]).gradient
    assert sum(close(c, (0, 0, 255), 12) for c in gradient) == 1


def test_sample_gradient():
    samples = sample_gradient([(255, 0, 0), (0, 0, 255)], 9)
    assert (len(samples), samples[0], samples[-1]) == (9, (255, 0, 0), (0, 0, 255))
    assert not any(is_neutral(c) for c in samples)


def test_sample_gradient_with_one_color_or_one_step():
    assert sample_gradient([(255, 0, 0)], 3) == [(255, 0, 0)] * 3
    assert sample_gradient([(255, 0, 0), (0, 0, 255)], 1) == [(255, 0, 0)]


def test_weak_color_among_grays_is_found():
    boxes = [((i * 24, 0, i * 24 + 23, 199), (100 + 6 * i,) * 3) for i in range(20)]
    boxes += [((0, 200, 479, 269), (140, 125, 110)), ((40, 60, 119, 159), (120, 155, 138))]
    assert close(scheme_of((110, 110, 110), boxes).main, (150, 255, 204))


@pytest.mark.parametrize(
    "dark, light, expected",
    [
        ((20, 50, 40), (190, 245, 225), (136, 255, 214)),
        ((60, 15, 10), (255, 200, 190), (255, 136, 118)),
        ((15, 25, 70), (190, 205, 255), (116, 146, 255)),
    ],
)
def test_small_shaded_color_is_found(dark, light, expected):
    strips = [
        (
            (200 + round(i * 51 / 24), 100, 200 + round((i + 1) * 51 / 24) - 1, 150),
            tuple(round(d + (b - d) * i / 23) for d, b in zip(dark, light, strict=True)),
        )
        for i in range(24)
    ]
    assert close(scheme_of((110, 110, 110), strips).main, expected)


def test_thin_strokes_keep_their_color():
    boxes = [
        ((x, 20, x + 1, 249), (255, 255, 255) if (x // 12) % 3 else (200, 50, 40))
        for x in range(12, 468, 12)
    ]
    assert close(scheme_of((21, 21, 21), boxes).main, (255, 46, 32))
