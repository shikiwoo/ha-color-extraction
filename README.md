# Thumbnail Colors

A Home Assistant integration that picks light colors from a media player's
thumbnail: a palette, a main color for static lights, and a gradient preview.

## Running the color tests on Windows

Home Assistant does not run on Windows, so only the pure color tests run here:

```powershell
uv venv --python 3.14
uv pip install -e ".[colors]"
uv run --no-sync pytest tests/colors
```

The tests in `tests/ha` run on Linux in GitHub Actions.

## License

Released under the [MIT License](LICENSE).
