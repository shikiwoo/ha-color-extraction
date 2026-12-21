"""The image that previews the palette and gradient."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import ThumbnailConfigEntry
from .coordinator import ThumbnailCoordinator
from .entity import ThumbnailEntity
from .process import Result


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ThumbnailConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the preview image."""
    async_add_entities([ColorPreviewImage(hass, entry.runtime_data)])


class ColorPreviewImage(ThumbnailEntity, ImageEntity):
    """The preview of the latest thumbnail's colors."""

    _attr_content_type = "image/png"

    def __init__(self, hass: HomeAssistant, coordinator: ThumbnailCoordinator) -> None:
        ThumbnailEntity.__init__(self, coordinator, "color_preview")
        # The coordinator base does not reach ImageEntity.__init__, so call it here.
        ImageEntity.__init__(self, hass)
        # The listeners also fire when only `active` changes, so remember the result shown.
        self._shown: Result | None = None
        self._async_show(coordinator.data)

    def _async_show(self, result: Result | None) -> None:
        if result is not None and result is not self._shown:
            self._shown = result
            self._attr_image_last_updated = dt_util.utcnow()

    async def async_image(self) -> bytes | None:
        """The preview PNG, or nothing before the first thumbnail is read."""
        result = self.coordinator.data
        return result.preview if result else None

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.coordinator.data is not self._shown:
            self._async_show(self.coordinator.data)
            self.async_write_ha_state()
