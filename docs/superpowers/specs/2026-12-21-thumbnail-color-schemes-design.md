# Thumbnail color schemes for lights: design

Date: 2026-12-21
Status: approved 2026-12-21; color rules updated the same day after a review of ten real thumbnails

## Intent

When something plays, the room's lights should match its thumbnail. Static LEDs show the most
interesting color. Addressable strips show a gradient loosely based on that color.

My reading of the purpose, not yet confirmed: ambient mood lighting that changes with the
thumbnail, not live syncing with the video.

## Decided by the user

- Extract a palette (a color scheme), not just one color.
- Pick the most interesting color and send it to the static LEDs.
- Never pick white or black unless there is genuinely no other color.
- Build a gradient loosely based on that color for addressable strips.
- The strip is a SwitchBot RGBICWW strip connected over Matter. It is not on hand yet.
- Work in two stages, with strip support waiting for the hardware.

## Not in scope

- Live screen or video syncing.
- Changes to the TV app, the bridge protocol or the `ha_atv_bridge` integration.
- Animated effects.

It has failed, even if it technically works, if lights often turn a muddy, gray or background
color, or switch on when nobody asked them to.

## Approaches

**Where it lives**

| Approach | Trade-off |
|---|---|
| **Separate Home Assistant integration (picked)** | Works with any media player that shows artwork. A second thing to install. |
| Built into `ha_atv_bridge` | One install, but tied to this TV, and it mixes light control into a connection-focused project. |
| Automation using Home Assistant's color extractor | Almost no code, but it returns only one predominant color. |

**How the gradient reaches the strip (stage 2)**

| Approach | Trade-off |
|---|---|
| **Our integration sends it over Bluetooth (preferred)** | A gradient along the strip. Unproven on this model, and needs Bluetooth in range. |
| Install SwitchBot Zones and color its zones | Less to build, but relies on a new project tested only on SwitchBot's floor lamp. |
| Matter only (fallback) | Works, but gives one color per strip. |

## Stage 1: colors, static LEDs and preview

Needs no strip. Everything below is a proposed default unless listed under "Decided by the user".

### Setup

One entry per media player. The user picks the player and any number of color lights. Lights can be
changed later in the options. A switch turns the syncing on and off.

### Getting the thumbnail

- Watch the player's `entity_picture_local` attribute, or `entity_picture` if that is missing. Both
  change when the artwork changes.
- For Home Assistant's own artwork address, compare the `cache` value rather than the whole address,
  so a new access token alone doesn't trigger work.
- If the artwork changes during extraction, discard the older result.
- If a download or decode fails, keep the current colors and log it once each time the picture appears.
- A picture over 16 million pixels counts as a failed decode.

### Extracting the palette

1. Crop near-black bars from the edges. The bridge uses YouTube's `hqdefault.jpg`, which adds bars to
   widescreen videos. Limit the crop, so a dark picture isn't cropped away.
2. Shrink to about 160 pixels on the long side, without blurring thin details into their surroundings.
3. Sort pixels by hue first, with grays apart, so small colors aren't averaged away. Then group similar
   pixels and merge near-duplicates. Keep up to five colors, each with its share of
   the picture. Measure similarity in OKLab, where distances match what people see.
4. Set aside groups under about 1% of the picture as noise. If a hue is only found in many small
   shades, treat them as one color.

Image work runs outside Home Assistant's main loop. Pillow already ships with Home Assistant, so no
new image library is needed.

### Picking the most interesting color

- White, black and gray are neutrals: too little color, too dark or too light.
- Score every other color by its vividness above the gray cutoff, times the square root of its share.
  A small bright accent can
  then beat a large dull background, while a few stray pixels can't.
- If only neutrals remain, use white. Black on an LED just means off.
- Keep the chosen hue, but lift dark colors to a level that LEDs show clearly, and raise the
  saturation so pale colors don't look white. The user chose this over staying closer to the thumbnail.

### Building the gradient

- Use three to five colors and always include the main color.
- Prefer colors that are really in the thumbnail. Compare their hues with the main color and use the
  best-fitting scheme: neighboring, opposite, split-opposite or evenly spaced thirds.
- If fewer than two other colors fit, add neighboring shades about 25 to 30 degrees either side of the
  main hue.
- If the thumbnail has only neutrals, the gradient is shades of white.
- Order the colors by hue, so neighboring colors blend cleanly.
- Store the result as a plain list of colors, with nothing specific to a brand of light.

### Sending the main color

- Send a normal Home Assistant light command with a transition of about two seconds.
- Change only lights that are already on, and never change brightness.
- If a chosen light is turned on while something is playing, give it the current color then.
- When playback pauses or stops, leave the lights as they are. The user's own automations can react.
- One light failing must not stop the others.

Until stage 2, the SwitchBot strip can be added here as a normal light and will show the main color.

### Showing the result

- A sensor holds the main color as a hex value, with the palette, shares, gradient and scheme name as
  attributes, so automations can use them.
- An image shows the thumbnail, palette, main color and gradient together:

```text
+----------------------+
|      thumbnail       |
+----+----+----+---+---+
| p1 | p2 | p3 |p4 |p5 |   palette, sized by share
+----+----+----+---+---+
|  main color          |
+----------------------+
|  gradient ~~~~~~~~~~ |
+----------------------+
```

### Checks

- Generated test pictures with known answers: a small vivid accent on a large dull background, black
  bars, a mostly dark picture, only black and white, one color only, and opposite colors.
- Home Assistant tests: lights that are off stay off, an outdated result is dropped, and a failed
  download changes nothing.
- The user looks at the preview for about 20 real thumbnails and says which picks look wrong. The
  thresholds above are starting points to adjust from that. Real thumbnails stay out of the repository.

## Stage 2: gradient on the strip

Starts when the user has the strip.

**First, a throwaway test.** Paint a three-color gradient over Bluetooth and record:

- whether the strip accepts per-segment colors
- how many segments it has
- how long an update takes
- whether Matter control still works afterwards

It needs a Bluetooth adapter or proxy in range of the strip, and the strip's encryption key. Whether
Bluetooth is available there is still unknown.

**If it works:** add a gradient sender that spreads the color list across the segments. Use the main
color over Matter whenever Bluetooth is unavailable.

**If it doesn't:** the strip stays a normal light showing the main color.

What is known today:

- Home Assistant's Matter support and SwitchBot's cloud commands set one color for the whole strip.
- [SwitchBot Zones](https://github.com/koshisan/switchbot-zones) sets segments over Bluetooth on the
  RGBICWW Floor Lamp. Its author has not tested other lights.
- [pySwitchbot](https://github.com/sblibs/pySwitchbot) lists a segmented mode for this strip, but has
  no command for setting it.

If the strip hasn't been bought yet, a WLED strip is the safer choice, because WLED documents
[individual LED control](https://kno.wled.ge/interfaces/json-api/).

## Left to the builder

- The exact grouping method and threshold values, as long as the checks pass.
- The integration's name. The empty sibling folder `ha-color-extraction` is the suggested repository.
- File layout. Keep the color work free of Home Assistant code so it can be tested alone.
