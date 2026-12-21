"""The main color sensor and the color preview image."""

from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_mock_service
from pytest_homeassistant.typing import ClientSessionGenerator

from tests.colors.pictures import close, make

from .conftest import FakePlayer, async_setup

SENSOR = "sensor.tv_main_color"
IMAGE = "image.tv_color_preview"
SWITCH = "switch.tv_sync_lights"

red_picture = make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (230, 30, 40))])
green_picture = make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (30, 200, 60))])

README = Path(__file__).resolve().parents[2] / "README.md"


def readme_automation() -> dict[str, Any]:
    """The example automation, read from the README so the two cannot drift apart."""
    readme = README.read_text("utf-8")
    [block] = re.findall(r"^```yaml\n(.*?)^```", readme, re.DOTALL | re.MULTILINE)
    return yaml.safe_load(block)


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

    template = readme_automation()["actions"][0]["data"]["rgb_color"]
    rendered = Template(template, hass).async_render()

    assert rendered == [255, 132, 3]
    assert tuple(rendered) == coordinator.data.scheme.gradient[-1]


async def test_readme_automation(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "light", {})
    calls = async_mock_service(hass, "light", "turn_on")
    automation = {"alias": "Shelf light", **readme_automation()}
    assert await async_setup_component(hass, "automation", {"automation": [automation]})
    await hass.async_block_till_done()

    hass.states.async_set(SENSOR, "unknown")
    await hass.async_block_till_done()
    assert calls == []

    hass.states.async_set(SENSOR, "#ff1420", {"gradient": ["#ff1420", "#ff8403"]})
    await hass.async_block_till_done()
    assert [call.data["rgb_color"] for call in calls] == [[255, 132, 3]]

    # Only the gradient changes.
    hass.states.async_set(SENSOR, "#ff1420", {"gradient": ["#ff1420", "#0000ff"]})
    await hass.async_block_till_done()
    assert [call.data["rgb_color"] for call in calls] == [[255, 132, 3], [0, 0, 255]]

    hass.states.async_set(SENSOR, "unavailable")
    await hass.async_block_till_done()
    assert len(calls) == 2


async def test_update_entity_service(hass: HomeAssistant, player: FakePlayer) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    coordinator = (await async_setup(hass)).runtime_data

    # The next change of the picture makes the entities write their state again.
    async def update_sensor_and_play(picture: bytes | None, art_hash: str | None) -> None:
        await hass.services.async_call(
            "homeassistant", "update_entity", {ATTR_ENTITY_ID: SENSOR}, blocking=True
        )
        player.set_art(picture, art_hash)
        await settle(hass)

    await update_sensor_and_play(b"bad", "1")
    assert hass.states.get(SENSOR).state == "unknown"
    assert hass.states.get(SWITCH).state == "on"

    await play(hass, player, red_picture, "2")
    colors = coordinator.data
    await update_sensor_and_play(None, None)
    assert hass.states.get(SENSOR).state == "#ff1420"
    assert hass.states.get(SWITCH).state == "on"
    assert coordinator.data is colors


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
