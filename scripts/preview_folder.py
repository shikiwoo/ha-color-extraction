"""Write a preview image for every picture in a folder.

Usage: python scripts/preview_folder.py INPUT OUTPUT
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

if __package__ in (None, ""):  # run as a file: the repository root is not on sys.path yet
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.color_package import register_color_package

register_color_package()

from custom_components.thumbnail_colors.extract import ArtworkError  # noqa: E402
from custom_components.thumbnail_colors.process import process_artwork  # noqa: E402

_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
_SUFFIX = ".preview.png"


def _pictures(folder: Path) -> list[Path]:
    return sorted(
        path
        for path in folder.iterdir()
        if path.is_file()
        and path.suffix.lower() in _EXTENSIONS
        and not path.name.lower().endswith(_SUFFIX)
    )


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Usage: python scripts/preview_folder.py INPUT OUTPUT")
        return 2
    source, target = Path(argv[0]), Path(argv[1])
    if not source.is_dir():
        print(f"{source} is not a folder")
        return 2
    target.mkdir(parents=True, exist_ok=True)

    pictures = _pictures(source)
    stems = Counter(path.stem.casefold() for path in pictures)
    for path in pictures:
        # Keep the extension when two pictures share a name, so neither is overwritten.
        base = path.name if stems[path.stem.casefold()] > 1 else path.stem
        try:
            result = process_artwork(path.read_bytes())
        except (ArtworkError, OSError) as err:
            print(f"{path.name}: skipped, {err}")
            continue
        (target / f"{base}{_SUFFIX}").write_bytes(result.preview)
        red, green, blue = result.scheme.main
        print(f"{path.name}: #{red:02x}{green:02x}{blue:02x} {result.scheme.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
