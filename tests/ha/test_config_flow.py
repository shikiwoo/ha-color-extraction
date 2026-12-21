"""The setup screen and the options screen."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.thumbnail_colors.const import CONF_LIGHTS, CONF_MEDIA_PLAYER, DOMAIN

from .conftest import PLAYER_ID, FakePlayer, async_setup


async def test_user_flow(hass: HomeAssistant, player: FakePlayer) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_MEDIA_PLAYER: PLAYER_ID, CONF_LIGHTS: ["light.a"]}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "TV"
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.options == {CONF_MEDIA_PLAYER: PLAYER_ID, CONF_LIGHTS: ["light.a"]}


async def test_same_player_twice(hass: HomeAssistant, player: FakePlayer) -> None:
    await async_setup(hass)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_MEDIA_PLAYER: PLAYER_ID, CONF_LIGHTS: ["light.a"]}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow(hass: HomeAssistant, player: FakePlayer) -> None:
    entry = await async_setup(hass, ["light.a"])
    first_coordinator = entry.runtime_data

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_LIGHTS: ["light.a", "light.b"]}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_MEDIA_PLAYER: PLAYER_ID, CONF_LIGHTS: ["light.a", "light.b"]}
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not first_coordinator
