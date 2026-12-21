"""Home Assistant test setup: a fake media player and a way to set up the integration."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable

import pytest
from homeassistant.components.media_player import MediaPlayerEntity, MediaPlayerState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    MockPlatform,
    mock_integration,
    mock_platform,
)

from custom_components.thumbnail_colors.const import CONF_LIGHTS, CONF_MEDIA_PLAYER, DOMAIN

PLAYER_ID = "media_player.tv"


class FakePlayer(MediaPlayerEntity):
    """A media player whose picture the test controls."""

    _attr_name = "TV"
    _attr_should_poll = False
    _attr_state = MediaPlayerState.PLAYING

    def __init__(self) -> None:
        self.entity_id = PLAYER_ID
        # When set, async_get_media_image waits for it, so a test can hold a download.
        self.delay: asyncio.Event | None = None
        self._art: bytes | None = None

    def set_art(self, data: bytes | None, art_hash: str | None) -> None:
        """Show a new picture, or none."""
        self._art = data
        self._attr_media_image_hash = art_hash
        self._write()

    def set_position(self, seconds: float) -> None:
        """Report a new playback position, as players do every few seconds."""
        self._attr_media_position = seconds
        self._attr_media_position_updated_at = dt_util.utcnow()
        self._write()

    def _write(self) -> None:
        if self.hass is not None:
            self.async_write_ha_state()

    async def async_get_media_image(self) -> tuple[bytes | None, str | None]:
        """Return the picture as it was when the download started."""
        data = self._art
        if self.delay is not None:
            await self.delay.wait()
        return (data, "image/png") if data else (None, None)

    async def async_add(self, hass: HomeAssistant) -> None:
        """Add this player to Home Assistant."""

        async def forward(hass: HomeAssistant, entry: MockConfigEntry) -> bool:
            await hass.config_entries.async_forward_entry_setups(entry, ["media_player"])
            return True

        async def add_player(
            hass: HomeAssistant, entry: MockConfigEntry, async_add_entities: AddEntitiesCallback
        ) -> None:
            async_add_entities([self])

        assert await async_setup_component(hass, "media_player", {})
        mock_integration(hass, MockModule("fake_player", async_setup_entry=forward))
        mock_platform(hass, "fake_player.media_player", MockPlatform(async_setup_entry=add_player))
        entry = MockConfigEntry(domain="fake_player")
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant find custom_components/thumbnail_colors."""


@pytest.fixture
def new_player() -> FakePlayer:
    """A player that is not added to Home Assistant yet."""
    return FakePlayer()


@pytest.fixture
async def player(hass: HomeAssistant, new_player: FakePlayer) -> FakePlayer:
    """The player `media_player.tv`, already added to Home Assistant."""
    await new_player.async_add(hass)
    return new_player


async def async_setup(hass: HomeAssistant, lights: Iterable[str] = ()) -> MockConfigEntry:
    """Set up the integration for `media_player.tv`."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="TV",
        options={CONF_MEDIA_PLAYER: PLAYER_ID, CONF_LIGHTS: list(lights)},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
