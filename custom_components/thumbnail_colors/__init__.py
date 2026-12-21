"""Pick light colors from a media player's thumbnail."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .coordinator import ThumbnailCoordinator

type ThumbnailConfigEntry = ConfigEntry[ThumbnailCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: ThumbnailConfigEntry) -> bool:
    """Start watching the chosen media player."""
    coordinator = ThumbnailCoordinator(hass, entry)
    entry.runtime_data = coordinator
    await coordinator.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ThumbnailConfigEntry) -> bool:
    """Stop watching. The coordinator's listener and tasks end with the entry."""
    return True
