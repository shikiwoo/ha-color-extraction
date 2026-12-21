import io
import subprocess
import sys
from pathlib import Path

from PIL import Image

from custom_components.thumbnail_colors.process import process_artwork
from tests.colors.pictures import make

ROOT = Path(__file__).resolve().parents[2]


def test_process_artwork():
    result = process_artwork(
        make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (230, 30, 40))])
    )
    preview = Image.open(io.BytesIO(result.preview))
    assert (preview.format, preview.size) == ("PNG", (480, 450))
    assert preview.getpixel((240, 360)) == result.scheme.main
    assert preview.getpixel((0, 420)) == result.scheme.gradient[0]


def test_palette_row_fills_the_width():
    result = process_artwork(make((100, 100), (20, 120, 200), [((0, 0, 9, 99), (230, 30, 40))]))
    preview = Image.open(io.BytesIO(result.preview))
    assert all(preview.getpixel((x, 300)) != (0, 0, 0) for x in range(480))


def test_preview_folder_script(tmp_path):
    source, target = tmp_path / "in", tmp_path / "out"
    source.mkdir()
    (source / "good.PNG").write_bytes(make((120, 120), (20, 120, 200)))
    (source / "broken.jpg").write_bytes(b"not an image")
    (source / "old.preview.png").write_bytes(b"ignored")
    for command in (
        [sys.executable, "scripts/preview_folder.py"],
        [sys.executable, "-m", "scripts.preview_folder"],
    ):
        done = subprocess.run(
            [*command, str(source), str(target)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        assert "good.PNG" in done.stdout
        assert "broken.jpg" in done.stdout
        assert sorted(p.name for p in target.iterdir()) == ["good.preview.png"]
