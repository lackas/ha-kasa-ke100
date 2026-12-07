"""Tests for the scene buttons and the active scene sensor."""

from datetime import timedelta
import logging
from unittest.mock import AsyncMock

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.const import ATTR_ENTITY_ID, ATTR_TEMPERATURE
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from .conftest import SERVER, TRV, scene
from .test_climate import ENTITY, setup

SENSOR = "sensor.test_hub_heating_scene"


async def test_scene_entities(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_cloud
) -> None:
    """Only manual scenes that set known thermostats get a button."""
    await setup(hass, config_entry)

    assert sorted(hass.states.async_entity_ids(BUTTON_DOMAIN)) == [
        "button.test_hub_away",
        "button.test_hub_comfort",
    ]
    state = hass.states.get(SENSOR)
    assert state.state == "Comfort"
    assert state.attributes["options"] == ["Away", "Comfort", "manual"]


async def test_run_scene(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_cloud,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A button runs its scene, failures per thermostat are logged."""
    await setup(hass, config_entry)

    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: "button.test_hub_away"},
        blocking=True,
    )

    mock_cloud["run"].assert_awaited_once_with("scene-away")
    assert hass.states.get(ENTITY).attributes[ATTR_TEMPERATURE] == 15
    assert hass.states.get(SENSOR).state == "Away"

    config_entry.runtime_data.cloud.request_result = AsyncMock(
        return_value={
            "code": 0,
            "data": {
                "logs": [{"code": 408, "actionSetting": {"thing": {"thingName": TRV}}}]
            },
        }
    )
    with caplog.at_level(logging.WARNING):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=20))
        await hass.async_block_till_done()
    config_entry.runtime_data.cloud.request_result.assert_awaited_once_with(
        SERVER, "req-2"
    )
    assert "code 408" in caplog.text


async def test_manual_and_new_scene(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_cloud,
    shadows,
    smarts,
) -> None:
    """Setpoints matching no scene show manual, new scenes get a button."""
    await setup(hass, config_entry)

    shadows[TRV]["state"]["reported"]["target_temp"] = 18
    smarts.append(scene("scene-new", "Night", TRV, 17))
    await config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(SENSOR).state == "manual"
    assert hass.states.get("button.test_hub_night") is not None
