"""Choose a media player and the lights that follow its thumbnail."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.helpers.schema_config_entry_flow import (
    SchemaCommonFlowHandler,
    SchemaConfigFlowHandler,
    SchemaFlowFormStep,
)
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from .const import CONF_LIGHTS, CONF_MEDIA_PLAYER, DOMAIN

LIGHTS_SELECTOR = EntitySelector(EntitySelectorConfig(domain="light", multiple=True))

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_MEDIA_PLAYER): EntitySelector(
            EntitySelectorConfig(domain="media_player")
        ),
        vol.Required(CONF_LIGHTS, default=[]): LIGHTS_SELECTOR,
    }
)
OPTIONS_SCHEMA = vol.Schema({vol.Required(CONF_LIGHTS, default=[]): LIGHTS_SELECTOR})


async def _validate_user(
    handler: SchemaCommonFlowHandler, user_input: dict[str, Any]
) -> dict[str, Any]:
    """Allow one entry per media player."""
    handler.parent_handler._async_abort_entries_match(
        {CONF_MEDIA_PLAYER: user_input[CONF_MEDIA_PLAYER]}
    )
    return user_input


class ThumbnailColorsConfigFlow(SchemaConfigFlowHandler, domain=DOMAIN):
    """Config flow with a single setup form and an options form for the lights."""

    config_flow = {"user": SchemaFlowFormStep(USER_SCHEMA, validate_user_input=_validate_user)}
    options_flow = {"init": SchemaFlowFormStep(OPTIONS_SCHEMA)}
    options_flow_reloads = True

    def async_config_entry_title(self, options: Mapping[str, Any]) -> str:
        """Name the entry after the media player."""
        player = options[CONF_MEDIA_PLAYER]
        state = self.hass.states.get(player)
        return state.name if state else player
