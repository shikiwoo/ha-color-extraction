"""Pick light colors from a media player's thumbnail."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import ThumbnailCoordinator

type ThumbnailConfigEntry = ConfigEntry[ThumbnailCoordinator]

PLATFORMS = [Platform.IMAGE, Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: ThumbnailConfigEntry) -> bool:
    """Start watching the chosen media player."""
    coordinator = ThumbnailCoordinator(hass, entry)
    entry.runtime_data = coordinator
    await coordinator.async_start()
    # The switch restores its state while the platforms are set up, before any color is sent.
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await coordinator.lights.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ThumbnailConfigEntry) -> bool:
    """Remove the entities and stop sending colors."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        entry.runtime_data.lights.async_stop()
    return unloaded
