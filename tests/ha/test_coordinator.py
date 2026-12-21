"""Watching the player's picture and turning it into colors."""

from __future__ import annotations

import asyncio
import logging
from unittest.mock import patch

import aiohttp
import pytest
from homeassistant.core import HomeAssistant

from custom_components.thumbnail_colors.coordinator import picture_key
from custom_components.thumbnail_colors.extract import ArtworkError
from custom_components.thumbnail_colors.process import process_artwork
from tests.colors.pictures import close, make

from .conftest import FakePlayer, async_setup

PROCESS = "custom_components.thumbnail_colors.coordinator.process_artwork"
COORDINATOR_LOGGER = "custom_components.thumbnail_colors.coordinator"

RED = (255, 20, 32)
GREEN = (24, 255, 64)

red_picture = make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (230, 30, 40))])
green_picture = make((480, 270), (96, 104, 112), [((200, 100, 279, 179), (30, 200, 60))])


async def settle(hass: HomeAssistant) -> None:
    """Wait until every picture that can finish has finished."""
    await hass.async_block_till_done(wait_background_tasks=True)


def is_warning(record: logging.LogRecord) -> bool:
    """Whether the coordinator logged this record as a warning."""
    return record.name == COORDINATOR_LOGGER and record.levelno == logging.WARNING


def test_picture_key() -> None:
    proxy = "/api/media_player_proxy/media_player.tv?token=a&cache=x"
    other_token = "/api/media_player_proxy/media_player.tv?token=b&cache=x"
    assert picture_key({"entity_picture": proxy}) == "x"
    assert picture_key({"entity_picture": other_token}) == "x"
    assert picture_key({"entity_picture": "https://example.com/a.jpg"}) == (
        "https://example.com/a.jpg"
    )
    assert (
        picture_key({"entity_picture_local": proxy, "entity_picture": "https://example.com/a.jpg"})
        == "x"
    )
    assert picture_key({}) is None


async def test_new_art_is_processed(hass: HomeAssistant, player: FakePlayer) -> None:
    coordinator = (await async_setup(hass)).runtime_data
    assert coordinator.data is None
    assert not coordinator.active

    player.set_art(red_picture, "1")
    await settle(hass)

    assert coordinator.active
    assert close(coordinator.data.scheme.main, RED)


async def test_player_loaded_later(hass: HomeAssistant, new_player: FakePlayer) -> None:
    coordinator = (await async_setup(hass)).runtime_data
    new_player.set_art(red_picture, "1")

    await new_player.async_add(hass)
    await settle(hass)

    assert coordinator.active
    assert close(coordinator.data.scheme.main, RED)


async def test_position_updates_do_not_reprocess(hass: HomeAssistant, player: FakePlayer) -> None:
    await async_setup(hass)

    with patch(PROCESS, wraps=process_artwork) as process:
        player.set_art(red_picture, "1")
        await settle(hass)
        for seconds in (10, 20, 30):
            player.set_position(seconds)
            await settle(hass)

    assert process.call_count == 1


async def test_older_result_is_dropped(hass: HomeAssistant, player: FakePlayer) -> None:
    coordinator = (await async_setup(hass)).runtime_data

    first_download = player.delay = asyncio.Event()
    player.set_art(red_picture, "1")
    await hass.async_block_till_done()
    player.delay = None
    player.set_art(green_picture, "2")
    # The first download is still held, so only wait for the second picture.
    async with asyncio.timeout(10):
        while coordinator.data is None:
            await asyncio.sleep(0.01)
    assert close(coordinator.data.scheme.main, GREEN)

    first_download.set()
    await settle(hass)

    assert close(coordinator.data.scheme.main, GREEN)


async def test_outdated_download_is_not_processed(hass: HomeAssistant, player: FakePlayer) -> None:
    coordinator = (await async_setup(hass)).runtime_data

    with patch(PROCESS, wraps=process_artwork) as process:
        first_download = player.delay = asyncio.Event()
        player.set_art(red_picture, "1")
        await hass.async_block_till_done()
        player.set_art(green_picture, "2")
        await hass.async_block_till_done()
        first_download.set()
        await settle(hass)

    assert [call.args[0] for call in process.call_args_list] == [green_picture]
    assert close(coordinator.data.scheme.main, GREEN)


async def test_failure_keeps_colors(
    hass: HomeAssistant, player: FakePlayer, caplog: pytest.LogCaptureFixture
) -> None:
    coordinator = (await async_setup(hass)).runtime_data
    player.set_art(red_picture, "1")
    await settle(hass)
    colors = coordinator.data

    player.set_art(b"bad", "2")
    await settle(hass)
    player.set_position(5)
    await settle(hass)

    assert coordinator.data is colors
    warnings = [record for record in caplog.records if is_warning(record)]
    assert len(warnings) == 1


@pytest.mark.parametrize("error", [aiohttp.ClientError, OSError])
async def test_network_error_text_is_not_logged(
    hass: HomeAssistant,
    player: FakePlayer,
    caplog: pytest.LogCaptureFixture,
    error: type[Exception],
) -> None:
    await async_setup(hass)
    address = "https://example.com/cover.jpg?token=secret"

    with patch.object(player, "async_get_media_image", side_effect=error(address)):
        player.set_art(red_picture, "1")
        await settle(hass)

    warnings = [record.getMessage() for record in caplog.records if is_warning(record)]
    assert len(warnings) == 1
    assert error.__name__ in warnings[0]
    assert address not in caplog.text


@pytest.mark.parametrize("error", [ArtworkError("bad picture"), RuntimeError("bad picture")])
async def test_failed_art_is_tried_again_when_it_returns(
    hass: HomeAssistant,
    player: FakePlayer,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
) -> None:
    coordinator = (await async_setup(hass)).runtime_data

    with patch(PROCESS, side_effect=error) as process:
        player.set_art(red_picture, "1")
        await settle(hass)
        player.set_position(5)
        await settle(hass)
    assert process.call_count == 1
    assert caplog.text.count("bad picture") == 1
    assert coordinator.data is None

    with patch(PROCESS, wraps=process_artwork) as process:
        for _ in range(2):
            player.set_art(None, None)
            await settle(hass)
            player.set_art(red_picture, "1")
            await settle(hass)

    # The second return finds a finished picture, so it is not processed again.
    assert process.call_count == 1
    assert close(coordinator.data.scheme.main, RED)


async def test_unexpected_error_keeps_colors(
    hass: HomeAssistant, player: FakePlayer, caplog: pytest.LogCaptureFixture
) -> None:
    coordinator = (await async_setup(hass)).runtime_data
    player.set_art(red_picture, "1")
    await settle(hass)
    colors = coordinator.data

    with patch(PROCESS, side_effect=RuntimeError("boom")):
        player.set_art(green_picture, "2")
        await settle(hass)
        player.set_position(5)
        await settle(hass)

    assert coordinator.data is colors
    errors = [
        record
        for record in caplog.records
        if record.name == COORDINATOR_LOGGER and record.levelno == logging.ERROR
    ]
    assert len(errors) == 1
    assert errors[0].exc_info is not None

    player.set_art(green_picture, "3")
    await settle(hass)

    assert close(coordinator.data.scheme.main, GREEN)


async def test_art_removed(hass: HomeAssistant, player: FakePlayer) -> None:
    coordinator = (await async_setup(hass)).runtime_data
    heard: list[bool] = []
    coordinator.async_add_listener(lambda: heard.append(coordinator.active))
    player.set_art(red_picture, "1")
    await settle(hass)
    colors = coordinator.data

    player.set_art(None, None)
    await settle(hass)

    assert not coordinator.active
    assert coordinator.data is colors
    assert heard[-1] is False


async def test_same_art_returns(hass: HomeAssistant, player: FakePlayer) -> None:
    coordinator = (await async_setup(hass)).runtime_data

    with patch(PROCESS, wraps=process_artwork) as process:
        player.set_art(red_picture, "1")
        await settle(hass)
        player.set_art(None, None)
        await settle(hass)
        assert not coordinator.active

        player.set_art(red_picture, "1")
        await settle(hass)

    assert coordinator.active
    assert process.call_count == 1


async def test_art_removed_during_processing(hass: HomeAssistant, player: FakePlayer) -> None:
    coordinator = (await async_setup(hass)).runtime_data

    download = player.delay = asyncio.Event()
    player.set_art(red_picture, "1")
    await hass.async_block_till_done()
    player.set_art(None, None)
    await hass.async_block_till_done()
    download.set()
    await settle(hass)

    assert coordinator.data is None
    assert not coordinator.active

    player.delay = None
    player.set_art(red_picture, "1")
    await settle(hass)

    assert close(coordinator.data.scheme.main, RED)
