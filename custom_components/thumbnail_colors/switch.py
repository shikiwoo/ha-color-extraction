"""The switch that turns the light sync on and off."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import ThumbnailConfigEntry
from .coordinator import ThumbnailCoordinator
from .entity import ThumbnailEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ThumbnailConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sync switch."""
    async_add_entities([SyncLightsSwitch(entry.runtime_data)])


class SyncLightsSwitch(ThumbnailEntity, SwitchEntity, RestoreEntity):
    """Whether the lights follow the thumbnail."""

    def __init__(self, coordinator: ThumbnailCoordinator) -> None:
        super().__init__(coordinator, "sync_lights")

    @property
    def is_on(self) -> bool:
        return self.coordinator.enabled

    async def async_added_to_hass(self) -> None:
        """Restore the last choice before the first color is sent."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state == STATE_OFF:
            self.coordinator.enabled = False

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Follow the thumbnail again, starting with the current color."""
        self.coordinator.enabled = True
        self.async_write_ha_state()
        await self.coordinator.lights.async_apply()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Leave the lights alone."""
        self.coordinator.enabled = False
        self.async_write_ha_state()
