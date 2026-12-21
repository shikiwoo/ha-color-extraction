"""Sending the main color to lights, and the switch that turns it on and off."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import replace
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_mock_service, mock_restore_cache

from custom_components.thumbnail_colors.coordinator import ThumbnailCoordinator
from tests.colors.pictures import close, make

from .conftest import FakePlayer, async_setup

LIGHTS_LOGGER = "custom_components.thumbnail_colors.lights"
SWITCH = "switch.tv_sync_lights"

RED = (255, 20, 32)
GREEN = (24, 255, 64)

red_picture = make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (230, 30, 40))])
green_picture = make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (30, 200, 60))])
blue_picture = make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (30, 60, 220))])


async def settle(hass: HomeAssistant) -> None:
    await hass.async_block_till_done(wait_background_tasks=True)


def set_light(hass: HomeAssistant, light_id: str, state: str = "on", **attributes: object) -> None:
    attributes.setdefault("supported_color_modes", ["rgb"])
    hass.states.async_set(light_id, state, attributes)


async def mock_turn_on(hass: HomeAssistant) -> list[ServiceCall]:
    """Record light.turn_on calls. The light integration is set up first so it cannot replace it."""
    assert await async_setup_component(hass, "light", {})
    return async_mock_service(hass, "light", "turn_on")


async def play(hass: HomeAssistant, player: FakePlayer, picture: bytes, art_hash: str) -> None:
    player.set_art(picture, art_hash)
    await settle(hass)


def calls_for(calls: list[ServiceCall], light_id: str) -> list[ServiceCall]:
    return [call for call in calls if call.data[ATTR_ENTITY_ID] == light_id]


def called_lights(calls: list[ServiceCall]) -> list[str]:
    return [call.data[ATTR_ENTITY_ID] for call in calls]


async def test_only_lit_lights_change(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    set_light(hass, "light.b", "off")
    calls = await mock_turn_on(hass)
    coordinator = (await async_setup(hass, ["light.a", "light.b"])).runtime_data

    await play(hass, player, red_picture, "1")

    assert len(calls) == 1
    assert calls[0].data[ATTR_ENTITY_ID] == "light.a"
    assert tuple(calls[0].data["rgb_color"]) == coordinator.data.scheme.main
    assert close(coordinator.data.scheme.main, RED)
    assert calls[0].data["transition"] == 2
    assert set(calls[0].data) == {ATTR_ENTITY_ID, "rgb_color", "transition"}


async def test_group_changes_only_lit_members(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    set_light(hass, "light.b", "off")
    set_light(hass, "light.group", entity_id=["light.a", "light.b"])
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.group"])

    await play(hass, player, red_picture, "1")

    assert called_lights(calls) == ["light.a"]


async def test_light_reached_twice_is_called_once(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    set_light(hass, "light.inner", entity_id=["light.a"])
    set_light(hass, "light.outer", entity_id=["light.inner", "light.outer"])
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.a", "light.outer"])

    await play(hass, player, red_picture, "1")

    assert called_lights(calls) == ["light.a"]


async def test_light_without_color_is_skipped(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a", supported_color_modes=["color_temp"])
    set_light(hass, "light.b", supported_color_modes=["hs"])
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.a", "light.b"])

    await play(hass, player, red_picture, "1")

    assert called_lights(calls) == ["light.b"]


async def test_one_failure_does_not_stop_others(
    hass: HomeAssistant, player: FakePlayer, caplog: pytest.LogCaptureFixture
) -> None:
    set_light(hass, "light.a")
    set_light(hass, "light.b")
    assert await async_setup_component(hass, "light", {})
    calls: list[ServiceCall] = []

    async def turn_on(call: ServiceCall) -> None:
        calls.append(call)
        if call.data[ATTR_ENTITY_ID] == "light.a":
            raise HomeAssistantError("unreachable")

    hass.services.async_register("light", "turn_on", turn_on)
    await async_setup(hass, ["light.a", "light.b"])

    await play(hass, player, red_picture, "1")

    assert sorted(called_lights(calls)) == ["light.a", "light.b"]
    warnings = [
        record
        for record in caplog.records
        if record.name == LIGHTS_LOGGER and record.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert "light.a" in warnings[0].getMessage()


async def test_position_updates_send_nothing(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.a"])
    await play(hass, player, red_picture, "1")
    assert len(calls) == 1

    for seconds in (10, 20, 30):
        player.set_position(seconds)
        await settle(hass)

    assert len(calls) == 1


async def test_no_old_color_before_new_result(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    calls = await mock_turn_on(hass)
    coordinator = (await async_setup(hass, ["light.a"])).runtime_data
    await play(hass, player, red_picture, "1")
    player.set_art(None, None)
    await settle(hass)
    assert len(calls) == 1

    download = player.delay = asyncio.Event()
    player.set_art(green_picture, "2")
    await hass.async_block_till_done()
    assert coordinator.active
    assert len(calls) == 1

    download.set()
    await settle(hass)

    assert len(calls) == 2
    assert close(tuple(calls[1].data["rgb_color"]), GREEN)


async def test_same_art_returning_sends_nothing(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.a"])
    await play(hass, player, red_picture, "1")
    player.set_art(None, None)
    await settle(hass)

    await play(hass, player, red_picture, "1")

    assert len(calls) == 1


async def test_light_turned_on_while_playing(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    set_light(hass, "light.b", "off")
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.a", "light.b"])
    await play(hass, player, red_picture, "1")
    assert called_lights(calls) == ["light.a"]

    set_light(hass, "light.b")
    await settle(hass)

    assert called_lights(calls) == ["light.a", "light.b"]

    # A light that is already on and only changes its color gets no call.
    set_light(hass, "light.b", rgb_color=(1, 2, 3))
    await settle(hass)

    assert len(calls) == 2


async def test_light_turned_on_after_playback(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a", "off")
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.a"])
    await play(hass, player, red_picture, "1")
    player.set_art(None, None)
    await settle(hass)

    set_light(hass, "light.a")
    await settle(hass)

    assert calls == []


async def test_group_member_turned_on(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    set_light(hass, "light.b", "off")
    set_light(hass, "light.group", entity_id=["light.a", "light.b"])
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.group"])
    await play(hass, player, red_picture, "1")

    set_light(hass, "light.b")
    await settle(hass)

    assert called_lights(calls) == ["light.a", "light.b"]


async def test_switch_off(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    calls = await mock_turn_on(hass)
    coordinator = (await async_setup(hass, ["light.a"])).runtime_data
    assert hass.states.get(SWITCH).state == "on"

    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SWITCH}, blocking=True)
    await play(hass, player, red_picture, "1")

    assert not coordinator.enabled
    assert close(coordinator.data.scheme.main, RED)
    assert calls == []

    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SWITCH}, blocking=True)
    await settle(hass)

    assert coordinator.enabled
    assert called_lights(calls) == ["light.a"]
    assert close(tuple(calls[0].data["rgb_color"]), RED)


async def test_switch_state_is_restored(hass: HomeAssistant, player: FakePlayer) -> None:
    mock_restore_cache(hass, [State(SWITCH, "off")])
    set_light(hass, "light.a")
    calls = await mock_turn_on(hass)
    player.set_art(red_picture, "1")
    forward = hass.config_entries.async_forward_entry_setups

    async def forward_when_color_is_ready(entry: ConfigEntry, platforms: list[str]) -> None:
        # Hold the platforms until the color exists, so lights that started too early would send it.
        async with asyncio.timeout(10):
            while entry.runtime_data.data is None:
                await asyncio.sleep(0.01)
        await forward(entry, platforms)

    with patch.object(
        hass.config_entries, "async_forward_entry_setups", forward_when_color_is_ready
    ):
        coordinator: ThumbnailCoordinator = (await async_setup(hass, ["light.a"])).runtime_data
    await settle(hass)

    assert not coordinator.enabled
    assert hass.states.get(SWITCH).state == "off"
    assert coordinator.data is not None
    assert calls == []


async def test_unload_stops_sending(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    calls = await mock_turn_on(hass)
    entry = await async_setup(hass, ["light.a"])
    coordinator = entry.runtime_data
    await play(hass, player, red_picture, "1")
    assert len(calls) == 1

    assert await hass.config_entries.async_unload(entry.entry_id)
    coordinator.async_set_updated_data(replace(coordinator.data))
    set_light(hass, "light.a", "off")
    set_light(hass, "light.a")
    await settle(hass)

    assert len(calls) == 1


async def test_light_turned_on_while_processing(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    set_light(hass, "light.b", "off")
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.a", "light.b"])
    await play(hass, player, red_picture, "1")
    assert called_lights(calls) == ["light.a"]

    download = player.delay = asyncio.Event()
    player.set_art(green_picture, "2")
    await hass.async_block_till_done()
    set_light(hass, "light.b")
    await hass.async_block_till_done()
    assert len(calls) == 1

    download.set()
    await settle(hass)

    assert sorted(called_lights(calls[1:])) == ["light.a", "light.b"]
    for call in calls[1:]:
        assert close(tuple(call.data["rgb_color"]), GREEN)


async def test_switch_on_while_processing(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.a"])
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SWITCH}, blocking=True)
    await play(hass, player, red_picture, "1")
    assert calls == []

    download = player.delay = asyncio.Event()
    player.set_art(green_picture, "2")
    await hass.async_block_till_done()
    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: SWITCH}, blocking=True)
    await hass.async_block_till_done()
    assert calls == []

    download.set()
    await settle(hass)

    assert called_lights(calls) == ["light.a"]
    assert close(tuple(calls[0].data["rgb_color"]), GREEN)


async def wait_for(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.01)


async def test_slow_light_ends_on_newest_color(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    set_light(hass, "light.b")
    assert await async_setup_component(hass, "light", {})
    calls: list[ServiceCall] = []
    release = asyncio.Event()

    async def turn_on(call: ServiceCall) -> None:
        calls.append(call)
        if call.data[ATTR_ENTITY_ID] == "light.a" and len(calls_for(calls, "light.a")) == 1:
            await release.wait()

    hass.services.async_register("light", "turn_on", turn_on)
    coordinator = (await async_setup(hass, ["light.a", "light.b"])).runtime_data

    mains = []
    for art_hash, picture in (("1", red_picture), ("2", green_picture), ("3", blue_picture)):
        previous = coordinator.data
        player.set_art(picture, art_hash)
        # Light a is held, so do not wait for every task: wait for the picture and for light b.
        await wait_for(lambda previous=previous: coordinator.data is not previous)
        mains.append(coordinator.data.scheme.main)
        await wait_for(lambda: len(calls_for(calls, "light.b")) == len(mains))

    assert [tuple(c.data["rgb_color"]) for c in calls_for(calls, "light.b")] == mains

    release.set()
    await settle(hass)

    assert [tuple(c.data["rgb_color"]) for c in calls_for(calls, "light.a")] == [mains[0], mains[2]]
    assert calls[-1].data[ATTR_ENTITY_ID] == "light.a"


async def test_hung_light_times_out(
    hass: HomeAssistant, player: FakePlayer, caplog: pytest.LogCaptureFixture
) -> None:
    set_light(hass, "light.a")
    assert await async_setup_component(hass, "light", {})
    calls: list[ServiceCall] = []

    async def turn_on(call: ServiceCall) -> None:
        calls.append(call)
        if len(calls) == 1:
            await asyncio.Event().wait()

    hass.services.async_register("light", "turn_on", turn_on)
    await async_setup(hass, ["light.a"])

    with patch("custom_components.thumbnail_colors.lights.SERVICE_TIMEOUT", 0.05):
        await play(hass, player, red_picture, "1")
        await play(hass, player, green_picture, "2")

    assert len(calls) == 2
    assert close(tuple(calls[1].data["rgb_color"]), GREEN)
    warnings = [
        record
        for record in caplog.records
        if record.name == LIGHTS_LOGGER and record.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert "light.a" in warnings[0].getMessage()


async def test_group_members_change(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    set_light(hass, "light.c", "off")
    set_light(hass, "light.group", entity_id=["light.a"])
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.group"])
    await play(hass, player, red_picture, "1")
    assert called_lights(calls) == ["light.a"]

    set_light(hass, "light.group", entity_id=["light.a", "light.c"])
    await settle(hass)
    set_light(hass, "light.c")
    await settle(hass)

    assert called_lights(calls) == ["light.a", "light.c"]


async def test_nested_group_member_turned_on(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a")
    set_light(hass, "light.b", "off")
    set_light(hass, "light.inner", entity_id=["light.a", "light.b"])
    set_light(hass, "light.outer", entity_id=["light.inner"])
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.outer"])
    await play(hass, player, red_picture, "1")

    set_light(hass, "light.b")
    await settle(hass)

    assert called_lights(calls) == ["light.a", "light.b"]


async def test_switch_off_light_turned_on(hass: HomeAssistant, player: FakePlayer) -> None:
    set_light(hass, "light.a", "off")
    calls = await mock_turn_on(hass)
    await async_setup(hass, ["light.a"])
    await play(hass, player, red_picture, "1")
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: SWITCH}, blocking=True)

    set_light(hass, "light.a")
    await settle(hass)

    assert calls == []
