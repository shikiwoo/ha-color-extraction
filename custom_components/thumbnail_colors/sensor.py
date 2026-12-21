"""The sensor that shows the main color and the palette."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ThumbnailConfigEntry
from .color_math import RGB
from .coordinator import ThumbnailCoordinator
from .entity import ThumbnailEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ThumbnailConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the main color sensor."""
    async_add_entities([MainColorSensor(entry.runtime_data)])


def _hex(rgb: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


class MainColorSensor(ThumbnailEntity, SensorEntity):
    """The main color of the latest thumbnail, with the palette and gradient as attributes."""

    def __init__(self, coordinator: ThumbnailCoordinator) -> None:
        super().__init__(coordinator, "main_color")

    @property
    def native_value(self) -> str | None:
        """The main color as #rrggbb. Unknown until the first thumbnail is read."""
        result = self.coordinator.data
        return _hex(result.scheme.main) if result else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        result = self.coordinator.data
        if result is None:
            return {}
        scheme = result.scheme
        return {
            "rgb_color": list(scheme.main),
            "palette": [
                {"color": _hex(swatch.rgb), "share": round(swatch.share, 2)}
                for swatch in scheme.palette
            ],
            "gradient": [_hex(color) for color in scheme.gradient],
            "scheme": scheme.name,
        }
