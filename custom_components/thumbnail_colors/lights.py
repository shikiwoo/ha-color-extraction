"""Send the main color to the chosen lights."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from homeassistant.components.light import (
    ATTR_RGB_COLOR,
    ATTR_SUPPORTED_COLOR_MODES,
    ATTR_TRANSITION,
    SERVICE_TURN_ON,
    color_supported,
)
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID, STATE_ON
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event

from .process import Result

if TYPE_CHECKING:
    from .coordinator import ThumbnailCoordinator

_LOGGER = logging.getLogger(__name__)

# Seconds a light takes to fade to the new color.
TRANSITION = 2
# Seconds to wait for one light, so a light that hangs cannot hold back later colors.
SERVICE_TIMEOUT = 10


class LightSync:
    """Apply the main color of each new picture to the chosen lights that are on."""

    def __init__(
        self, hass: HomeAssistant, coordinator: ThumbnailCoordinator, light_ids: list[str]
    ) -> None:
        self._hass = hass
        self._coordinator = coordinator
        self._light_ids = light_ids
        self._started = False
        # Calls to one light run one at a time, so an older color cannot finish last.
        self._locks: dict[str, asyncio.Lock] = {}
        # The last result seen, so a listener call without a new result does nothing.
        self._seen: Result | None = None
        self._watched: frozenset[str] = frozenset()
        self._unsub_coordinator: Callable[[], None] | None = None
        self._unsub_states: Callable[[], None] | None = None

    async def async_start(self) -> None:
        """Follow the coordinator and the lights, and apply the current color if there is one."""
        self._started = True
        self._seen = self._coordinator.data
        self._unsub_coordinator = self._coordinator.async_add_listener(self._async_updated)
        self._async_watch(self._resolve()[1])
        await self.async_apply()

    @callback
    def async_stop(self) -> None:
        """Stop following. Nothing is sent afterwards."""
        self._started = False
        if self._unsub_coordinator:
            self._unsub_coordinator()
            self._unsub_coordinator = None
        if self._unsub_states:
            self._unsub_states()
            self._unsub_states = None
        self._watched = frozenset()

    def _ready(self, result: Result | None) -> bool:
        """Whether this result is the current one and may be sent right now."""
        coordinator = self._coordinator
        return bool(
            self._started
            and result is not None
            and coordinator.data is result
            and coordinator.enabled
            and coordinator.active
            and not coordinator.processing
        )

    async def async_apply(self, only: set[str] | None = None) -> None:
        """Send the main color to the lights that are on, if it should be sent now.

        With `only`, only those lights are considered. Nothing is sent while a new picture is
        still being processed: its result will reach every light that is on.
        """
        result = self._coordinator.data
        if not self._ready(result):
            return
        targets = [
            light_id
            for light_id in self._resolve()[0]
            if (only is None or light_id in only) and self._can_change_color(light_id)
        ]
        await asyncio.gather(*(self._async_send(light_id, result) for light_id in targets))

    def _can_change_color(self, light_id: str) -> bool:
        state = self._hass.states.get(light_id)
        return (
            state is not None
            and state.state == STATE_ON
            and color_supported(state.attributes.get(ATTR_SUPPORTED_COLOR_MODES))
        )

    async def _async_send(self, light_id: str, result: Result) -> None:
        """Send one color to one light, after any earlier call to that light has finished."""
        async with self._locks.setdefault(light_id, asyncio.Lock()):
            # Things may have changed while waiting for the turn.
            if not self._ready(result) or not self._can_change_color(light_id):
                return
            try:
                async with asyncio.timeout(SERVICE_TIMEOUT):
                    await self._hass.services.async_call(
                        LIGHT_DOMAIN,
                        SERVICE_TURN_ON,
                        {
                            ATTR_ENTITY_ID: light_id,
                            ATTR_RGB_COLOR: result.scheme.main,
                            ATTR_TRANSITION: TRANSITION,
                        },
                        blocking=True,
                    )
            except TimeoutError:
                _LOGGER.warning(
                    "Setting the color of %s took longer than %s s", light_id, SERVICE_TIMEOUT
                )
            except Exception as err:  # one light must not stop the others
                _LOGGER.warning("Could not set the color of %s: %s", light_id, err)

    def _resolve(self) -> tuple[list[str], set[str]]:
        """Return the single lights behind the chosen ones, and every entity looked at.

        Groups are expanded through their `entity_id` attribute, nested groups included.
        A light reached more than once is listed once.
        """
        lights: dict[str, None] = {}
        seen: set[str] = set()

        def visit(entity_id: str) -> None:
            if entity_id in seen:
                return
            seen.add(entity_id)
            state = self._hass.states.get(entity_id)
            members = state.attributes.get(ATTR_ENTITY_ID) if state else None
            if isinstance(members, str):
                members = [members]
            if members:
                for member in members:
                    visit(member)
            else:
                lights[entity_id] = None

        for light_id in self._light_ids:
            visit(light_id)
        return list(lights), seen

    def _async_watch(self, entity_ids: Iterable[str]) -> None:
        """Follow the state of these entities, if that is not already the case."""
        watched = frozenset(entity_ids)
        if watched == self._watched:
            return
        if self._unsub_states:
            self._unsub_states()
        self._watched = watched
        self._unsub_states = async_track_state_change_event(
            self._hass, list(watched), self._async_light_changed
        )

    @callback
    def _async_updated(self) -> None:
        """Apply a new result. Calls that only report another `active` state are ignored."""
        result = self._coordinator.data
        if result is self._seen:
            return
        self._seen = result
        self._create_apply_task(None)

    @callback
    def _async_light_changed(self, event: Event[EventStateChangedData]) -> None:
        # A group may have new members, and a member may have a new group.
        lights, seen = self._resolve()
        self._async_watch(seen)
        entity_id = event.data["entity_id"]
        new_state = event.data["new_state"]
        old_state = event.data["old_state"]
        if (
            entity_id in lights
            and new_state is not None
            and new_state.state == STATE_ON
            and (old_state is None or old_state.state != STATE_ON)
        ):
            self._create_apply_task({entity_id})

    def _create_apply_task(self, only: set[str] | None) -> None:
        self._coordinator.config_entry.async_create_task(
            self._hass, self.async_apply(only), name=f"{LIGHT_DOMAIN} sync"
        )
