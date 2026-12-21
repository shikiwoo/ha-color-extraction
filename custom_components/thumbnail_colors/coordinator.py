"""Watch one media player's thumbnail and hold the colors picked from it."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qs, urlsplit

import aiohttp
from homeassistant.components.media_player import ATTR_ENTITY_PICTURE_LOCAL, DATA_COMPONENT
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_PICTURE
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import CONF_LIGHTS, CONF_MEDIA_PLAYER, DOMAIN
from .extract import ArtworkError
from .lights import LightSync
from .process import Result, process_artwork

_LOGGER = logging.getLogger(__name__)

_PROXY_PREFIX = "/api/media_player_proxy/"

# Everything that can go wrong while fetching or decoding one picture.
_PICTURE_ERRORS = (ArtworkError, HomeAssistantError, OSError, TimeoutError, aiohttp.ClientError)
# The ones whose text is safe to log. Network errors can contain the address with its token.
_LOGGABLE_ERRORS = (ArtworkError, HomeAssistantError)


def picture_key(attributes: Mapping[str, Any]) -> str | None:
    """Return a value that changes exactly when the player shows a new picture.

    The proxy address carries a token that changes, so only its `cache` value counts.
    """
    address = attributes.get(ATTR_ENTITY_PICTURE_LOCAL) or attributes.get(ATTR_ENTITY_PICTURE)
    if not address:
        return None
    if address.startswith(_PROXY_PREFIX):
        cache = parse_qs(urlsplit(address).query).get("cache")
        if cache:
            return cache[0]
    return address


class ThumbnailCoordinator(DataUpdateCoordinator[Result | None]):
    """Process each new picture of a media player and publish the result."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=None)
        self.media_player: str = entry.options[CONF_MEDIA_PLAYER]
        # True while the player has a picture.
        self.active = False
        # Whether the lights follow the thumbnail. The switch changes it.
        self.enabled = True
        self.lights = LightSync(hass, self, list(entry.options.get(CONF_LIGHTS, [])))
        # The picture being or last processed, whether its processing is still running, and
        # whether it failed.
        self._key: str | None = None
        self._processing = False
        self._failed = False
        # Bumped for every new picture, so an older result can tell it is out of date.
        self._generation = 0

    @property
    def processing(self) -> bool:
        """Whether the newest picture is still being processed."""
        return self._processing

    async def _async_update_data(self) -> Result | None:
        """Keep the current colors. New pictures are pushed, so there is nothing to fetch."""
        return self.data

    async def async_start(self) -> None:
        """Follow the player, and look at its picture right away."""
        self.config_entry.async_on_unload(
            async_track_state_change_event(
                self.hass, [self.media_player], self._async_state_changed
            )
        )
        self._async_update_picture(self.hass.states.get(self.media_player))

    @callback
    def _async_state_changed(self, event: Event[EventStateChangedData]) -> None:
        self._async_update_picture(event.data["new_state"])

    @callback
    def _async_update_picture(self, state: State | None) -> None:
        key = picture_key(state.attributes) if state else None
        if key is None:
            self._async_picture_gone()
        elif key != self._key:
            self._generation += 1
            self._key = key
            self._processing = True
            self._failed = False
            self._async_set_active(True)
            self.config_entry.async_create_background_task(
                self.hass,
                self._async_process(self._generation),
                name=f"{DOMAIN} process {self.media_player}",
            )
        else:
            self._async_set_active(True)

    @callback
    def _async_picture_gone(self) -> None:
        """Keep the last colors. Remember a finished picture so it is not processed twice."""
        if self._processing or self._failed:
            # Drop any unfinished result, and forget the key so the picture can start over.
            self._generation += 1
            self._key = None
            self._processing = False
            self._failed = False
        self._async_set_active(False)

    @callback
    def _async_set_active(self, active: bool) -> None:
        if self.active != active:
            self.active = active
            self.async_update_listeners()

    async def _async_process(self, generation: int) -> None:
        try:
            data = await self._async_download()
            if generation != self._generation:
                return
            result = await self.hass.async_add_executor_job(process_artwork, data)
        except _PICTURE_ERRORS as err:
            if generation == self._generation:
                self._processing = False
                self._failed = True
                reason = err if isinstance(err, _LOGGABLE_ERRORS) else type(err).__name__
                _LOGGER.warning("Could not read the artwork of %s: %s", self.media_player, reason)
            return
        except Exception:
            # A bug or an error nobody expected. Keep the colors.
            if generation == self._generation:
                self._processing = False
                self._failed = True
                _LOGGER.exception("Unexpected error reading the artwork of %s", self.media_player)
            return
        if generation == self._generation:
            self._processing = False
            self.async_set_updated_data(result)

    async def _async_download(self) -> bytes:
        player = self.hass.data[DATA_COMPONENT].get_entity(self.media_player)
        if player is None:
            raise HomeAssistantError(f"{self.media_player} does not exist")
        data, _content_type = await player.async_get_media_image()
        if not data:
            raise HomeAssistantError(f"{self.media_player} has no image")
        return data
