import io
from unittest.mock import patch

import pytest
from PIL import Image, ImageFile

from custom_components.thumbnail_colors.extract import (
    ArtworkError,
    extract_palette,
    is_neutral,
    open_artwork,
)
from tests.colors.pictures import close, make

W = (480, 270)


def test_crops_letterbox():
    data = make((480, 360), (0, 0, 0), [((0, 45, 479, 314), (30, 140, 90))])
    assert open_artwork(data).size == (480, 270)


def test_dark_blue_is_not_a_bar():
    assert open_artwork(make(W, (0, 0, 255), [((240, 0, 479, 269), (0, 0, 120))])).size == W


def test_all_black_is_not_cropped():
    assert open_artwork(make(W, (0, 0, 0))).size == W


def test_noise_is_dropped():
    data = make(W, (40, 90, 200), [((0, 0, 14, 14), (255, 0, 0))])
    assert len(extract_palette(open_artwork(data))) == 1


def test_small_accent_survives_five_grays():
    grays = [
        ((0, 0, 99, 269), (120, 120, 125)),
        ((100, 0, 199, 269), (150, 150, 150)),
        ((200, 0, 279, 269), (190, 190, 195)),
        ((280, 0, 359, 269), (60, 60, 60)),
        ((360, 0, 419, 269), (225, 225, 225)),
        ((440, 20, 479, 99), (250, 140, 0)),
    ]
    palette = extract_palette(open_artwork(make(W, (90, 90, 90), grays)))
    assert len(palette) == 5
    assert any(close(s.rgb, (250, 140, 0)) for s in palette)


@pytest.mark.parametrize(
    "rgb, expected",
    [((255, 255, 255), True), ((0, 0, 0), True), ((96, 104, 112), True), ((20, 30, 110), False)],
)
def test_neutral(rgb, expected):
    assert is_neutral(rgb) is expected


@pytest.mark.parametrize("mode", ["L", "LA", "P", "CMYK"])
def test_other_image_modes_open(mode):
    image = Image.new("RGB", (64, 64), (30, 140, 90)).convert(mode)
    out = io.BytesIO()
    image.save(out, format="TIFF" if mode == "CMYK" else "PNG")
    assert open_artwork(out.getvalue()).mode == "RGB"


def test_transparent_area_is_not_a_color():
    image = Image.new("RGBA", (64, 64), (255, 0, 0, 0))
    image.paste((20, 110, 200, 255), (32, 0, 64, 64))
    out = io.BytesIO()
    image.save(out, format="PNG")
    palette = extract_palette(open_artwork(out.getvalue()))
    assert not any(close(s.rgb, (255, 0, 0)) for s in palette)


@pytest.mark.parametrize("data", [b"", b"not an image"])
def test_bad_data(data):
    with pytest.raises(ArtworkError):
        open_artwork(data)


def white_picture(width, height):
    out = io.BytesIO()
    Image.new("1", (width, height), 1).save(out, format="PNG")
    return out.getvalue()


def test_huge_picture_is_refused_before_decoding():
    data = white_picture(4000, 4001)
    with (
        patch.object(ImageFile.ImageFile, "load") as load,
        pytest.raises(ArtworkError, match="too large.*4000.*4001"),
    ):
        open_artwork(data)
    load.assert_not_called()


def test_largest_allowed_picture_opens():
    assert open_artwork(white_picture(4000, 4000)).size == (4000, 4000)


def test_different_weak_hues_are_not_averaged():
    data = make(W, (120, 155, 138), [((240, 0, 479, 269), (165, 135, 130))])
    palette = extract_palette(open_artwork(data))
    assert any(close(s.rgb, (120, 155, 138)) for s in palette)
    assert any(close(s.rgb, (165, 135, 130)) for s in palette)
