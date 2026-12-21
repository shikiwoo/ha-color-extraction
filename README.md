# Thumbnail Colors

Thumbnail Colors makes your lights match what is on your TV.

It watches a media player in Home Assistant. When the player shows a new
thumbnail (the cover art or the video picture), it picks the most colorful
color from it. It sets your color lights to that color. It also builds a
palette and a gradient that you can use in your own automations.

This is an early version. It has not been tried with real lights yet.

## What you need

- Home Assistant 2026.12 or newer
- A media player that shows artwork
- Color lights that are already on. Lights that are off stay off.

## Install

### With HACS

1. In HACS, open the three-dot menu and choose **Custom repositories**.
2. Add `https://github.com/shikiwoo/ha-color-extraction`. Set the type to
   **Integration**.
3. Find **Thumbnail Colors** in HACS and download it.
4. Restart Home Assistant.

### By copying the folder

1. Download this repository.
2. Copy the folder `custom_components/thumbnail_colors` into the
   `custom_components` folder in your Home Assistant configuration folder.
   Create `custom_components` if it is not there.
3. Restart Home Assistant.

## Set up

1. Go to **Settings > Devices & services**.
2. Choose **Add integration** and search for **Thumbnail Colors**.
3. Pick the media player to watch.
4. Pick the lights that should follow its thumbnail.

You can add one entry for each media player. To change the lights later, open
the entry and choose **Configure**.

With a universal media player, the artwork may not load. Choose the actual
player behind it instead.

If you rename the media player's entity ID, remove the entry and add it again.

## What you get

Each entry adds one device with three entities. Here the player is called TV.

| Entity | What it shows |
| --- | --- |
| `sensor.tv_main_color` | The main color as `#rrggbb`. It is `unknown` until the first thumbnail is read. |
| `image.tv_color_preview` | A picture of the thumbnail with its palette, the main color and the gradient below it. |
| `switch.tv_sync_lights` | Turns the light changes on or off. The sensor and the preview keep working when it is off. |

The sensor has these attributes:

- `rgb_color`: the main color as red, green and blue numbers
- `palette`: the colors found in the thumbnail, each with its `share` of the
  picture
- `gradient`: a short list of colors that go well together, as `#rrggbb`
- `scheme`: how the gradient was built

When the player has no thumbnail, the sensor and the preview keep showing the
last colors.

## How the lights behave

- Lights that are off stay off. If you turn one on, it gets the current color,
  but only while the player shows a thumbnail and the switch is on.
- The brightness never changes.
- A light that cannot show colors is skipped. The other lights still change.
- The color changes when the thumbnail changes. It does not change when the
  player only moves to a new position.
- If you set a color by hand, it stays. It changes again when the thumbnail
  changes, or after you turn the light or the switch off and on again.
- While the player shows a thumbnail and the switch is on, a color set by hand
  is also replaced when Home Assistant restarts, when you change the lights of
  the entry, and when the light loses its connection and comes back.
- If two entries share a light, it shows the color of whichever thumbnail
  changed last.
- Pausing leaves the lights alone.
- White, black and gray are not picked as the main color, unless the whole
  thumbnail has no other colors.

## Use the gradient in an automation

The `gradient` attribute is a list of colors. This automation sets a second
light, which is not one of the lights you chose in the setup, to the last color
of the gradient. Change `light.shelf` to your light. This example turns the
light on if it is off.

```yaml
triggers:
  - trigger: state
    entity_id: sensor.tv_main_color
conditions:
  - condition: template
    value_template: "{{ has_value('sensor.tv_main_color') }}"
actions:
  - action: light.turn_on
    target:
      entity_id: light.shelf
    data:
      rgb_color: >-
        {% set hex = state_attr('sensor.tv_main_color', 'gradient')[-1].lstrip('#') %}
        {{ [hex[0:2] | int(base=16), hex[2:4] | int(base=16), hex[4:6] | int(base=16)] }}
```

It runs when the main color or the gradient changes. The condition makes it do
nothing while the sensor is `unknown` or `unavailable`.

## Light strips

A SwitchBot strip can be added to Home Assistant as a normal light for now.
It gets one color, the main color.

Gradients on strips are not supported yet.

## Light groups

Some groups do not tell Home Assistant which lights they contain. Philips Hue
rooms and zones are like this. If you pick such a group, Home Assistant may turn
every light in it, even the ones that were off.

Pick the individual lights instead. Groups that do list their lights, such as
groups made in Home Assistant, work fine. Only the members that are on change.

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
