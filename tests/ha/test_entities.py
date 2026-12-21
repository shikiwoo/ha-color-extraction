"""The main color sensor and the color preview image."""

from __future__ import annotations

import asyncio
import logging

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template
from pytest_homeassistant.typing import ClientSessionGenerator

from tests.colors.pictures import close, make

from .conftest import FakePlayer, async_setup

SENSOR = "sensor.tv_main_color"
IMAGE = "image.tv_color_preview"

red_picture = make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (230, 30, 40))])
green_picture = make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (30, 200, 60))])

# The template shown in the README. It turns the last gradient color into an rgb_color list.
LAST_GRADIENT_COLOR = (
    "{% set hex = state_attr('sensor.tv_main_color', 'gradient')[-1].lstrip('#') %}"
    "{{ [hex[0:2] | int(base=16), hex[2:4] | int(base=16), hex[4:6] | int(base=16)] }}"
)


async def settle(hass: HomeAssistant) -> None:
    await hass.async_block_till_done(wait_background_tasks=True)


async def play(hass: HomeAssistant, player: FakePlayer, picture: bytes, art_hash: str) -> None:
    player.set_art(picture, art_hash)
    await settle(hass)


async def test_sensor(hass: HomeAssistant, player: FakePlayer) -> None:
    coordinator = (await async_setup(hass)).runtime_data

    await play(hass, player, red_picture, "1")

    state = hass.states.get(SENSOR)
    assert state.state == "#ff1420"
    assert close(coordinator.data.scheme.main, (255, 20, 32))
    assert state.attributes["rgb_color"] == [255, 20, 32]
    assert state.attributes["palette"] == [
        {"color": "#606870", "share": 0.95},
        {"color": "#e61e28", "share": 0.05},
    ]
    assert state.attributes["gradient"] == ["#ff0a88", "#ff1420", "#ff8403"]
    assert state.attributes["scheme"] == "analogous"
    assert state.name == "TV Main color"
    assert hass.states.get(IMAGE).name == "TV Color preview"


async def test_sensor_before_any_art(hass: HomeAssistant, player: FakePlayer) -> None:
    await async_setup(hass)

    state = hass.states.get(SENSOR)
    assert state.state == "unknown"
    assert "gradient" not in state.attributes


async def test_sensor_keeps_the_last_colors(hass: HomeAssistant, player: FakePlayer) -> None:
    await async_setup(hass)
    await play(hass, player, red_picture, "1")

    player.set_art(None, None)
    await settle(hass)

    state = hass.states.get(SENSOR)
    assert state.state == "#ff1420"
    assert state.attributes["gradient"] == ["#ff0a88", "#ff1420", "#ff8403"]


async def test_sensor_follows_new_art(hass: HomeAssistant, player: FakePlayer) -> None:
    await async_setup(hass)
    await play(hass, player, red_picture, "1")

    await play(hass, player, green_picture, "2")

    assert hass.states.get(SENSOR).state != "#ff1420"
    assert close(tuple(hass.states.get(SENSOR).attributes["rgb_color"]), (24, 255, 64))


async def test_gradient_template(hass: HomeAssistant, player: FakePlayer) -> None:
    coordinator = (await async_setup(hass)).runtime_data
    await play(hass, player, red_picture, "1")

    rendered = Template(LAST_GRADIENT_COLOR, hass).async_render()

    assert rendered == [255, 132, 3]
    assert tuple(rendered) == coordinator.data.scheme.gradient[-1]


async def test_image(
    hass: HomeAssistant,
    player: FakePlayer,
    hass_client: ClientSessionGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    coordinator = (await async_setup(hass)).runtime_data
    client = await hass_client()
    await play(hass, player, red_picture, "1")

    response = await client.get(f"/api/image_proxy/{IMAGE}")

    assert response.status == 200
    assert response.content_type == "image/png"
    assert await response.read() == coordinator.data.preview
    first_state = hass.states.get(IMAGE).state

    freezer.tick(5)
    await play(hass, player, green_picture, "2")

    response = await client.get(f"/api/image_proxy/{IMAGE}")
    assert await response.read() == coordinator.data.preview
    assert hass.states.get(IMAGE).state != first_state


async def test_image_before_any_art(
    hass: HomeAssistant, player: FakePlayer, hass_client: ClientSessionGenerator
) -> None:
    await async_setup(hass)
    client = await hass_client()

    response = await client.get(f"/api/image_proxy/{IMAGE}")

    assert hass.states.get(IMAGE).state == "unknown"
    assert response.status == 500


async def test_image_state_changes_only_with_a_new_result(
    hass: HomeAssistant, player: FakePlayer, freezer: FrozenDateTimeFactory
) -> None:
    await async_setup(hass)
    await play(hass, player, red_picture, "1")
    state = hass.states.get(IMAGE)

    freezer.tick(5)
    player.set_art(None, None)
    await settle(hass)
    assert hass.states.get(IMAGE).state == state.state
    assert hass.states.get(IMAGE).last_changed == state.last_changed

    freezer.tick(5)
    await play(hass, player, red_picture, "1")
    assert hass.states.get(IMAGE).state == state.state
    assert hass.states.get(IMAGE).last_changed == state.last_changed


async def test_unload(hass: HomeAssistant, player: FakePlayer) -> None:
    entry = await async_setup(hass)
    coordinator = entry.runtime_data
    await play(hass, player, red_picture, "1")
    result = coordinator.data

    assert await hass.config_entries.async_unload(entry.entry_id)
    await play(hass, player, green_picture, "2")

    assert coordinator.data is result
    assert hass.states.get(SENSOR).state == "unavailable"
    assert hass.states.get(IMAGE).state == "unavailable"


async def test_unload_while_processing(
    hass: HomeAssistant, player: FakePlayer, caplog: pytest.LogCaptureFixture
) -> None:
    entry = await async_setup(hass)
    coordinator = entry.runtime_data
    download = player.delay = asyncio.Event()
    player.set_art(red_picture, "1")
    await hass.async_block_till_done()
    assert coordinator.processing

    assert await hass.config_entries.async_unload(entry.entry_id)
    download.set()
    await settle(hass)

    assert coordinator.data is None
    assert hass.states.get(SENSOR).state == "unavailable"
    problems = [
        record
        for record in caplog.records
        if record.levelno >= logging.ERROR
        or (record.name.startswith("custom_components") and record.levelno >= logging.WARNING)
    ]
    assert problems == []
