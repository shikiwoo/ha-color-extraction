# Thumbnail Colors, Stage 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Home Assistant integration that turns a media player's thumbnail into a palette, a main color for static LEDs, and a gradient shown as a preview.

**Architecture:** Color code is plain Python and Pillow with no Home Assistant imports. A coordinator watches one media player, runs the color code in an executor, and publishes the result. Entities and light control read from the coordinator.

**Tech Stack:** Python 3.14, Pillow, Home Assistant, pytest, ruff, GitHub Actions.

**Spec:** [2026-12-21-thumbnail-color-schemes-design.md](../specs/2026-12-21-thumbnail-color-schemes-design.md) (stage 1 only)

## Global Constraints

- All paths are relative to a new repository at `C:\Users\shiki\Workspace\ha-color-extraction`. Do not change `ha-atv-bridge`.
- Integration domain: `thumbnail_colors`. Display name: `Thumbnail Colors`.
- Minimum Home Assistant version: `2026.12.0`, the oldest version the tests cover. `manifest.json` has `"requirements": []` because Pillow ships with Home Assistant.
- `color_math.py`, `extract.py`, `scheme.py`, `preview.py` and `process.py` must not import `homeassistant`.
- Import validation as `import voluptuous as vol`. Home Assistant maps it to its new library.
- White, black and gray are never the main color unless every palette color is neutral.
- Lights that are off stay off. Never send a brightness.
- Home Assistant doesn't run on Windows. Tests in `tests/colors` run on this PC, and tests in `tests/ha` run on Linux in GitHub Actions.
- Real thumbnails never go into the repository.
- `RGB` means `tuple[int, int, int]` with values 0 to 255.

## Review Focus

1. A chosen light is a group with some members off: only members that are on change color. (Task 6)
2. The player reports a new position every few seconds with the same thumbnail: no new light commands, so a color the user set by hand survives. (Task 6)
3. Home Assistant restarts mid-playback, and the player loads after this integration: the thumbnail is still processed. (Task 5)
4. Artwork is a transparent PNG, grayscale or CMYK image: it is processed normally, and transparent areas don't count as a color. (Task 2)
5. A chosen light has no color support: it is skipped, and the other lights still change. (Task 6)

## Files

```text
custom_components/thumbnail_colors/
  color_math.py    RGB <-> OKLCH conversion
  extract.py       decode, crop bars, build palette
  scheme.py        pick main color, build gradient
  preview.py       draw the preview image
  process.py       one call: artwork bytes -> scheme + preview
  const.py         names and option keys
  coordinator.py   watch the player, run processing, hold the result
  lights.py        send the main color to lights
  __init__.py  config_flow.py  sensor.py  image.py  switch.py
  manifest.json  translations/en.json
scripts/preview_folder.py
tests/colors/  tests/ha/  tests/conftest.py
```

---

### Task 1: Repository and color conversion

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `README.md`, `tests/conftest.py`, `docs/` copies of the spec and this plan
- Create: `custom_components/thumbnail_colors/color_math.py`
- Test: `tests/colors/test_color_math.py`

**Interfaces:**
- Produces: `rgb_to_oklab(rgb: RGB) -> tuple[float, float, float]`
- Produces: `rgb_to_oklch(rgb: RGB) -> tuple[float, float, float]` (lightness 0-1, chroma, hue in degrees 0-360)
- Produces: `oklch_to_rgb(l: float, c: float, h: float) -> RGB`, `hue_distance(a: float, b: float) -> float`, `lift(rgb: RGB) -> RGB`

- [ ] **Step 1: Set up the repository**

`git init -b main`. In `pyproject.toml`, define extras `colors = ["pillow>=12", "pytest>=9", "ruff"]` and `ha = ["pytest-homeassistant==2026.12.3", "ruff"]`. Set pytest's `pythonpath = ["."]`, `testpaths = ["tests"]`, `asyncio_mode = "auto"`, `asyncio_default_fixture_loop_scope = "function"` and `addopts = "-p no:respx"`. Use ruff settings from `ha-atv-bridge/pyproject.toml` with `target-version = "py314"`.

In `tests/conftest.py`, when `homeassistant` is not installed, register `custom_components` and `custom_components.thumbnail_colors` as empty modules with `__path__` set, as `_install_ha_free_package_shim` does in `ha-atv-bridge/tests/conftest.py`. Also set `collect_ignore = ["ha"]` in that case.

- [ ] **Step 2: Write the failing tests**

```python
def test_known_red():
    l, c, h = rgb_to_oklch((255, 0, 0))
    assert (l, c, h) == (approx(0.628, abs=0.002), approx(0.258, abs=0.002), approx(29.2, abs=0.3))

@pytest.mark.parametrize("rgb", [(230, 30, 40), (20, 110, 200), (128, 128, 128), (0, 0, 0), (255, 255, 255)])
def test_round_trip(rgb):
    assert all(abs(a - b) <= 1 for a, b in zip(oklch_to_rgb(*rgb_to_oklch(rgb)), rgb))

def test_out_of_range_color_keeps_hue():
    rgb = oklch_to_rgb(0.7, 0.4, 150)
    assert hue_distance(rgb_to_oklch(rgb)[2], 150) < 3

def test_hue_distance_wraps():
    assert hue_distance(350, 10) == 20

def test_lift():
    assert lift((0, 0, 128)) == (0, 0, 255)
    assert lift((0, 0, 0)) == (255, 255, 255)
```

- [ ] **Step 3: Run them and see them fail**

Run: `uv venv --python 3.14`, `uv pip install -e ".[colors]"`, then `uv run --no-sync pytest tests/colors -v`
Expected: FAIL, `color_math` not found

- [ ] **Step 4: Implement `color_math.py`**

Use Björn Ottosson's published OKLab matrices. When a color is outside RGB, multiply its chroma by 0.97 until it fits. `lift` scales the color so its largest channel is 255, and returns white for black.

- [ ] **Step 5: Run the tests and `ruff check .`**

Expected: PASS, no lint errors

- [ ] **Step 6: Commit** `feat: add repository setup and color conversion`

---

### Task 2: Palette extraction

**Files:**
- Create: `custom_components/thumbnail_colors/extract.py`
- Test: `tests/colors/test_extract.py`, `tests/colors/pictures.py`

**Interfaces:**
- Consumes: Task 1 functions
- Produces: `@dataclass(frozen=True) Swatch(rgb: RGB, share: float)`
- Produces: `class ArtworkError(ValueError)`
- Produces: `open_artwork(data: bytes) -> Image.Image` (RGB, bars cropped), `extract_palette(image: Image.Image) -> list[Swatch]` (largest share first, at most 5)
- Produces: `is_neutral(rgb: RGB) -> bool`, `score(swatch: Swatch) -> float`
- Produces for tests: `pictures.make(size, background, boxes=(), fmt="PNG") -> bytes`, where each box is `((x0, y0, x1, y1), rgb)`, and `pictures.close(a, b, tolerance=6) -> bool`, comparing each channel

- [ ] **Step 1: Write the failing tests**

```python
W = (480, 270)

def test_crops_letterbox():
    assert open_artwork(make((480, 360), (0, 0, 0), [((0, 45, 479, 314), (30, 140, 90))])).size == (480, 270)

def test_dark_blue_is_not_a_bar():
    assert open_artwork(make(W, (0, 0, 255), [((240, 0, 479, 269), (0, 0, 120))])).size == W

def test_all_black_is_not_cropped():
    assert open_artwork(make(W, (0, 0, 0))).size == W

def test_noise_is_dropped():
    assert len(extract_palette(open_artwork(make(W, (40, 90, 200), [((0, 0, 14, 14), (255, 0, 0))])))) == 1

def test_small_accent_survives_five_grays():
    grays = [((0, 0, 99, 269), (120, 120, 125)), ((100, 0, 199, 269), (150, 150, 150)),
             ((200, 0, 279, 269), (190, 190, 195)), ((280, 0, 359, 269), (60, 60, 60)),
             ((360, 0, 419, 269), (225, 225, 225)), ((440, 20, 479, 99), (250, 140, 0))]
    palette = extract_palette(open_artwork(make(W, (90, 90, 90), grays)))
    assert len(palette) == 5
    assert any(close(s.rgb, (250, 140, 0)) for s in palette)

@pytest.mark.parametrize("rgb, expected", [((255, 255, 255), True), ((0, 0, 0), True), ((96, 104, 112), True), ((20, 30, 110), False)])
def test_neutral(rgb, expected):
    assert is_neutral(rgb) is expected

@pytest.mark.parametrize("mode", ["L", "LA", "P", "CMYK"])
def test_other_image_modes_open(mode): ...   # save a 64x64 image (TIFF for CMYK, else PNG); assert open_artwork(...).mode == "RGB"

def test_transparent_area_is_not_a_color(): ...   # RGBA, left half (255, 0, 0, 0), right half (20, 110, 200, 255); assert no palette color is close to red

@pytest.mark.parametrize("data", [b"", b"not an image"])
def test_bad_data(data):
    with pytest.raises(ArtworkError):
        open_artwork(data)
```

- [ ] **Step 2: Run them and see them fail**

Run: `uv run --no-sync pytest tests/colors/test_extract.py -v`
Expected: FAIL, `extract` not found

- [ ] **Step 3: Implement `extract.py`** with these exact rules

- Composite transparent images over black, then convert to RGB. Turn every Pillow open or load error, including `DecompressionBombError`, into `ArtworkError`.
- A bar is an edge row or column whose largest R, G or B value is at most 24. Don't use brightness, which mistakes navy for black. Crop an axis only if its bars total under 50% of it.
- Shrink to fit 100x100. Quantize to 32 colors with `MEDIANCUT`, `kmeans=2` and no dithering.
- Go through groups from largest to smallest. Merge a group into the first kept one closer than 0.09 in OKLab, averaging by share. Then drop groups under 1%.
- Neutral: chroma under 0.04, lightness under 0.18, or lightness over 0.97.
- `score = max(0, chroma - 0.04) * sqrt(share)`.
- Keep the five largest. If the highest-scoring non-neutral isn't among them, it replaces the fifth.

- [ ] **Step 4: Run the tests**

Expected: PASS

- [ ] **Step 5: Commit** `feat: extract a palette from artwork`

---

### Task 3: Main color and gradient

**Files:**
- Create: `custom_components/thumbnail_colors/scheme.py`
- Test: `tests/colors/test_scheme.py`

**Interfaces:**
- Consumes: Task 1 and 2 functions, `Swatch`
- Produces: `@dataclass(frozen=True) ColorScheme(main: RGB, palette: tuple[Swatch, ...], gradient: tuple[RGB, ...], name: str)`. `main` and `gradient` are lifted for LEDs.
- Produces: `build_scheme(palette: Sequence[Swatch]) -> ColorScheme`
- Produces: `sample_gradient(colors: Sequence[RGB], steps: int) -> list[RGB]`
- `name` is one of `analogous`, `complementary`, `split_complementary`, `triadic`, `white`

- [ ] **Step 1: Write the failing tests**

`scheme_of(...)` is a local helper that runs `make`, `open_artwork`, `extract_palette` and `build_scheme` on a 480x270 picture.

```python
RED_BOX = ((200, 100, 279, 179), (230, 30, 40))

@pytest.mark.parametrize("background", [(96, 104, 112), (70, 90, 120)])
def test_small_vivid_accent_beats_dull_background(background):
    assert close(scheme_of(background, [RED_BOX]).main, (255, 33, 43))

def test_vivid_background_beats_small_accent():
    assert close(scheme_of((40, 90, 200), [RED_BOX]).main, (51, 115, 255))

def test_mostly_dark_picture_uses_its_color():
    assert close(scheme_of((8, 8, 10), [((300, 150, 419, 239), (20, 30, 110))]).main, (47, 71, 255), 10)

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
    assert any(close(c, (26, 140, 255)) for c in scheme.gradient)

def test_three_even_colors():
    scheme = scheme_of((220, 40, 40), [((160, 0, 319, 269), (40, 170, 60)), ((320, 0, 479, 269), (50, 70, 220))])
    assert (len(scheme.gradient), scheme.name) == (3, "triadic")

def test_shades_of_one_hue_are_not_repeated():
    gradient = scheme_of((0, 0, 255), [((240, 0, 479, 269), (0, 0, 120))]).gradient
    assert sum(close(c, (0, 0, 255), 12) for c in gradient) == 1

def test_sample_gradient():
    samples = sample_gradient([(255, 0, 0), (0, 0, 255)], 9)
    assert (len(samples), samples[0], samples[-1]) == (9, (255, 0, 0), (0, 0, 255))
    assert not any(is_neutral(c) for c in samples)
```

Also assert for every scheme above that `main in gradient` and `3 <= len(gradient) <= 5`.

- [ ] **Step 2: Run them and see them fail**

Run: `uv run --no-sync pytest tests/colors/test_scheme.py -v`
Expected: FAIL, `scheme` not found

- [ ] **Step 3: Implement `scheme.py`** with these exact rules

- Main color: the highest-scoring non-neutral, lifted. If there is none, return the white scheme from the test.
- Schemes in order, as hue offsets from the main color and tolerance: `analogous` 0 (50 degrees), `complementary` 180 (25), `split_complementary` 150 and 210 (15), `triadic` 120 and 240 (20).
- For each scheme, take the other non-neutrals in score order if they fit and are at least 15 degrees from every color already taken, main color included. The scheme with the highest total score wins. Ties go to the earlier one, and no match means `analogous`.
- Gradient: the main color plus up to four matches, all lifted. With fewer than two matches, add the main color shifted by -28 and +28 degrees, lifted. Skip a shifted color within 15 degrees of one already there.
- Sort by hue, then rotate the list to start after the largest hue gap.
- `sample_gradient` spaces the colors evenly and blends in OKLCH along the shorter way around the hue wheel. Return the first and last colors unchanged.

- [ ] **Step 4: Run all color tests**

Run: `uv run --no-sync pytest tests/colors -v`
Expected: PASS

- [ ] **Step 5: Commit** `feat: pick the main color and build a gradient`

---

### Task 4: Preview, and a look at real thumbnails

**Files:**
- Create: `custom_components/thumbnail_colors/preview.py`, `custom_components/thumbnail_colors/process.py`, `scripts/preview_folder.py`
- Test: `tests/colors/test_process.py`

**Interfaces:**
- Consumes: `open_artwork`, `extract_palette`, `build_scheme`, `sample_gradient`
- Produces: `render_preview(image: Image.Image, scheme: ColorScheme) -> bytes` (PNG)
- Produces: `@dataclass(frozen=True) Result(scheme: ColorScheme, preview: bytes)`, `process_artwork(data: bytes) -> Result` (raises `ArtworkError`)

- [ ] **Step 1: Write the failing test**

```python
def test_process_artwork():
    result = process_artwork(make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (230, 30, 40))]))
    preview = Image.open(io.BytesIO(result.preview))
    assert (preview.format, preview.size) == ("PNG", (480, 450))
    assert preview.getpixel((240, 360)) == result.scheme.main
    assert preview.getpixel((0, 420)) == result.scheme.gradient[0]
```

- [ ] **Step 2: Run it and see it fail**

Run: `uv run --no-sync pytest tests/colors/test_process.py -v`
Expected: FAIL, `process` not found

- [ ] **Step 3: Implement both modules**

The preview is 480 wide. From the top: the cropped thumbnail fitted into 270 rows on black, the palette in 60 rows with widths in proportion to share and filling the row, the main color in 60 rows, and `sample_gradient(gradient, 480)` in 60 rows.

- [ ] **Step 4: Run the test**

Expected: PASS

- [ ] **Step 5: Implement `scripts/preview_folder.py INPUT OUTPUT`**

Load `custom_components.thumbnail_colors` without its `__init__.py`, using the same approach as `tests/conftest.py`. Process every `.jpg`, `.jpeg`, `.png` and `.webp` in INPUT and write one `<name>.preview.png` each to OUTPUT. Print file name, main color as hex and scheme name. Report unreadable files and continue.

- [ ] **Step 6: Commit** `feat: add the preview and a folder preview script`

- [ ] **Step 7: Stop for the user's review**

Ask the user for a folder of about 20 real thumbnails, kept outside the repository. Run the script and show them the previews. Adjust only the numbers in Tasks 2 and 3, keep the tests passing, and commit as `fix: tune color choices`. Continue once the user is happy with the picks.

---

### Task 4b: Keep small colors, and make them vivid

Added after the user reviewed ten real thumbnails and picked "B, more vivid". Three came out white although they contained color: averaging mixed small colors with gray, and shrinking blurred thin details. Where this task differs from Tasks 2 and 3, this task wins.

**Files:**
- Modify: `custom_components/thumbnail_colors/color_math.py` (`lift`), `custom_components/thumbnail_colors/extract.py` (`extract_palette`)
- Test: `tests/colors/test_color_math.py`, `tests/colors/test_extract.py`, `tests/colors/test_scheme.py`

**Interfaces:** no signature changes.

- [ ] **Step 1: Update and add tests**

New expected colors in `test_scheme.py`, all with the existing tolerance: the red accent on both dull backgrounds gives `(255, 20, 32)`, the vivid blue background gives `(32, 102, 255)`, the mostly dark picture gives `(29, 55, 255)` within 10, and the opposite-colors gradient contains `(16, 135, 255)`.

```python
def test_lift_raises_saturation():
    assert lift((120, 155, 138)) == (150, 255, 204)
    assert lift((128, 128, 128)) == (255, 255, 255)

# test_scheme.py
def test_weak_color_among_grays_is_found():
    boxes = [((i * 24, 0, i * 24 + 23, 199), (100 + 6 * i,) * 3) for i in range(20)]
    boxes += [((0, 200, 479, 269), (140, 125, 110)), ((40, 60, 119, 159), (120, 155, 138))]
    assert close(scheme_of((110, 110, 110), boxes).main, (150, 255, 204))

def test_thin_strokes_keep_their_color():
    boxes = [((x, 20, x + 1, 249), (255, 255, 255) if (x // 12) % 3 else (200, 50, 40)) for x in range(12, 468, 12)]
    assert close(scheme_of((21, 21, 21), boxes).main, (255, 46, 32))
```

In `test_extract.py`, add `test_different_weak_hues_are_not_averaged`: a picture whose left half is `(120, 155, 138)` and right half is `(165, 135, 130)` gives a palette with a color close to each.

- [ ] **Step 2: Run them and see the changed and new tests fail**

Run: `uv run --no-sync pytest tests/colors -v`

- [ ] **Step 3: Implement**

- `lift`: scale so the largest channel is 255, as before, then raise HSV saturation `s` to `s ** 0.6`. Keep hue and value. Black still gives white.
- `extract_palette` shrinks to at most 160 on the long side with `NEAREST`, so thin details keep their real color. It never enlarges.
- Split pixels: colorful means `is_neutral` is false for that pixel. Cache the conversion per distinct color.
- Take hue families from the colorful pixels, repeating while at least 1% of all pixels remain colorful:
  - Add each pixel's `chroma - 0.04 + 0.005` to one of 36 hue bins of 10 degrees.
  - Find the bin with the largest sum over itself and its two neighbors, wrapping around. Its middle is the family's hue.
  - The family is every remaining pixel within 25 degrees of that hue. Remove it from the rest. Discard it if it is under 1% of all pixels.
- Run the existing quantize-and-merge step on each family by itself with 8 colors, and on all neutral pixels together with 32. Never merge across families. Shares stay relative to the whole picture.
- Everything after merging stays the same: drop colors under 1%, sort by share, keep five, and make sure the highest-scoring non-neutral is among them.

- [ ] **Step 4: Run all tests and `ruff check .`**

Expected: PASS

- [ ] **Step 5: Commit** `fix: keep small colors and make them vivid`

---

### Task 5: Integration core, setup screen and thumbnail watching

**Files:**
- Create: `manifest.json`, `const.py`, `__init__.py`, `config_flow.py`, `coordinator.py`, `translations/en.json` in `custom_components/thumbnail_colors/`
- Create: `hacs.json`, `.github/workflows/ci.yml`
- Test: `tests/ha/conftest.py`, `tests/ha/test_config_flow.py`, `tests/ha/test_coordinator.py`

**Interfaces:**
- Consumes: `process_artwork(data) -> Result`, `ArtworkError`
- Produces: `const.py` with `DOMAIN = "thumbnail_colors"`, `CONF_MEDIA_PLAYER = "media_player"`, `CONF_LIGHTS = "lights"`
- Produces: `picture_key(attributes: Mapping[str, Any]) -> str | None`
- Produces: `ThumbnailCoordinator(DataUpdateCoordinator[Result | None])` with `media_player: str`, `active: bool` (the player has a picture now) and `async_start()`. The entry's `runtime_data` holds it.
- Produces for tests: fixture `player`, a test media player entity `media_player.tv` with `set_art(data: bytes | None, art_hash: str | None)`, `delay: asyncio.Event | None` and `set_position(seconds)`; and `async_setup(hass, lights=()) -> MockConfigEntry`

- [ ] **Step 1: Write the failing tests**

`test_config_flow.py`:
- `test_user_flow`: submitting `media_player.tv` and `["light.a"]` creates an entry titled with the player's name, with both values in `entry.options`
- `test_same_player_twice`: the second flow aborts with `already_configured`
- `test_options_flow`: changing `lights` updates `entry.options` and reloads the entry

`test_coordinator.py`:
- `test_picture_key`: `/api/media_player_proxy/media_player.tv?token=a&cache=x` and the same address with `token=b` both give `x`. An `https://` address gives itself. `entity_picture_local` wins over `entity_picture`. No picture gives `None`.
- `test_new_art_is_processed`: `red_picture` is `make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (230, 30, 40))])`. After `set_art(red_picture, "1")`, `close(coordinator.data.scheme.main, (255, 20, 32))`
- `test_player_loaded_later`: set up the entry first, then add the player with art already set; the art is processed
- `test_position_updates_do_not_reprocess`: patch `process_artwork`, call `set_position` three times, assert one call
- `test_older_result_is_dropped`: hold picture 1 with `delay`, set picture 2, release picture 1; the result is from picture 2
- `test_failure_keeps_colors`: after a good picture, `set_art(b"bad", "2")` leaves `data` unchanged and logs exactly one warning, even after `set_position`
- `test_art_removed`: `set_art(None, None)` makes `active` false and leaves `data` unchanged
- `test_same_art_returns`: after a finished picture, `set_art(None, None)` and then the same picture again makes `active` true with no second `process_artwork` call
- `test_art_removed_during_processing`: hold picture 1 with `delay`, remove the art, release it; `data` stays `None`. Setting picture 1 again processes it.

- [ ] **Step 2: Add CI**

Three jobs on `ubuntu-latest`: `ruff check .`; color tests with `.[colors]` on Python 3.14; Home Assistant tests with `.[ha]` on Python 3.14 (`pytest tests -v`). Add `home-assistant/actions/hassfest@master` as a fourth. Follow the uv steps in `ha-atv-bridge/.github/workflows/ci.yml`.

**Ask the user before creating a GitHub repository or pushing.** These tests can't run on this PC without it, unless they install WSL.

- [ ] **Step 3: Commit, push the branch and see the new tests fail**

Expected: `tests/ha` FAIL because the integration doesn't exist; color tests PASS

- [ ] **Step 4: Implement**

- `manifest.json`: `config_flow: true`, `dependencies: ["light", "media_player"]`, `integration_type: "service"`, `iot_class: "calculated"`, `requirements: []`, `version: "0.1.0"`, `codeowners: []`. Take `documentation` and `issue_tracker` from the repository address.
- `config_flow.py`: `SchemaConfigFlowHandler` with `options_flow_reloads = True`. The player uses an entity selector for `media_player`; lights use one for `light` with `multiple=True`. Only lights are in the options. Abort duplicates with `_async_abort_entries_match`.
- `picture_key`: for addresses starting with `/api/media_player_proxy/`, return the `cache` query value. Otherwise return the whole address.
- Coordinator: `update_interval=None`. Follow the player with `async_track_state_change_event` and also check its current state in `async_start`. Do nothing if the key hasn't changed. For a new key, increase a generation number, then start a background task owned by the entry.
- When the picture goes away, set `active` to false and keep the last key, so the same picture coming back is not processed again. If processing was still running, drop that result and forget the key. Notify listeners whenever `active` changes.
- The task gets bytes with `hass.data[DATA_COMPONENT].get_entity(media_player).async_get_media_image()` and runs `process_artwork` in the executor. It publishes with `async_set_updated_data` only if its generation is still current. No image, a missing entity, `ArtworkError` and download errors all count as a failure for that key.

- [ ] **Step 5: Push and check CI**

Expected: all jobs PASS

- [ ] **Step 6: Commit** `feat: watch a media player's artwork`

---

### Task 6: Static LEDs and the on/off switch

**Files:**
- Create: `custom_components/thumbnail_colors/lights.py`, `custom_components/thumbnail_colors/switch.py`
- Modify: `custom_components/thumbnail_colors/__init__.py`, `coordinator.py`, `translations/en.json`
- Test: `tests/ha/test_lights.py`

**Interfaces:**
- Consumes: `ThumbnailCoordinator.data`, `.active`
- Produces: `LightSync(hass, coordinator, light_ids: list[str])` with `async_start()`, `async_stop()`, `async_apply(only: set[str] | None = None)`
- Produces: `ThumbnailCoordinator.enabled: bool` (default `True`) and `coordinator.lights: LightSync`
- Produces: `switch.<player>_sync_lights`

- [ ] **Step 1: Write the failing tests**

Record calls with `async_mock_service(hass, "light", "turn_on")` and set light states directly.

- `test_only_lit_lights_change`: with `light.a` on and `light.b` off, there is one call. Its data is `entity_id: light.a`, `rgb_color` equal to the main color and `transition: 2`, with no brightness.
- `test_group_changes_only_lit_members`: `light.group` is on with attribute `entity_id: ["light.a", "light.b"]`, and only `light.a` is on; only `light.a` is called
- `test_light_without_color_is_skipped`: `supported_color_modes: ["color_temp"]` gets no call, and an `["hs"]` light still does
- `test_one_failure_does_not_stop_others`: the service raises `HomeAssistantError` for `light.a`; `light.b` still gets its call
- `test_position_updates_send_nothing`: three `set_position` calls add no calls
- `test_light_turned_on_while_playing`: `light.b` going from off to on gets one call, for `light.b` only
- `test_light_turned_on_after_playback`: after `set_art(None, None)`, turning on a light adds no call
- `test_switch_off`: with the switch off, new art updates `coordinator.data` but adds no calls. Turning it on again applies the current color once.
- `test_switch_state_is_restored`: a restored `off` state leaves `enabled` false before any color is sent

- [ ] **Step 2: Push and see them fail**

Expected: `tests/ha/test_lights.py` FAIL, `lights` not found

- [ ] **Step 3: Implement**

- Expand groups through the `entity_id` attribute on light states, including nested groups, and guard against loops. Repeat this on every apply and whenever a chosen light changes, and follow the members' states too.
- Use `light.color_supported(supported_color_modes)` to check color support.
- Make one `light.turn_on` call per light, run together. Log each failure and continue.
- Apply on each new result if `enabled` and `active`. Apply to a single light when it changes from anything else to `on`.
- The switch is a `RestoreEntity`. Hold off the first apply until its state is restored.

- [ ] **Step 4: Push and check CI**

Expected: all jobs PASS

- [ ] **Step 5: Commit** `feat: send the main color to lights`

---

### Task 7: Sensor, preview image and first real run

**Files:**
- Create: `custom_components/thumbnail_colors/sensor.py`, `custom_components/thumbnail_colors/image.py`
- Modify: `custom_components/thumbnail_colors/__init__.py`, `translations/en.json`, `README.md`
- Test: `tests/ha/test_entities.py`

**Interfaces:**
- Consumes: `ThumbnailCoordinator.data: Result | None`
- Produces: `sensor.<player>_main_color`, `image.<player>_color_preview`

- [ ] **Step 1: Write the failing tests**

- `test_sensor`: the state is the main color as lowercase `#rrggbb`. Attributes are `rgb_color: [r, g, b]`, `palette: [{"color": "#rrggbb", "share": 0.95}]` with shares rounded to 2 places, `gradient: ["#rrggbb", ...]` and `scheme`.
- `test_sensor_before_any_art`: the state is `unknown`
- `test_image`: `GET /api/image_proxy/image.<player>_color_preview` with `hass_client` returns the exact `Result.preview` bytes as `image/png`, and the state changes when new art arrives
- `test_unload`: unloading the entry succeeds, and a later art change does nothing

- [ ] **Step 2: Push and see them fail**

Expected: `tests/ha/test_entities.py` FAIL, entities not found

- [ ] **Step 3: Implement both platforms**

Both are `CoordinatorEntity` classes under one service device named after the player. The image updates `_attr_image_last_updated` with each new result.

- [ ] **Step 4: Write the README**

Cover installing, setup, what each entity shows, that lights that are off stay off, and an automation that uses the `gradient` attribute. Say that the SwitchBot strip can be added as a normal light for now and that strip gradients aren't supported yet.

- [ ] **Step 5: Push, check CI and commit** `feat: show the colors in Home Assistant`

Expected: all jobs PASS

- [ ] **Step 6: Check it with the user in their Home Assistant**

The user copies `custom_components/thumbnail_colors` into their config folder, restarts, and adds the bridge's media player with one color light. Confirm that:

- a new video changes the preview and the light
- a light that is off stays off
- pausing leaves the color alone
- the switch stops updates

Stage 1 is finished when these work for them.
