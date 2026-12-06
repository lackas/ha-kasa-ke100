"""Tests for the climate and sensor entities."""

from datetime import timedelta
from unittest.mock import AsyncMock

from homeassistant.components.climate import (
    ATTR_HVAC_ACTION,
    ATTR_MAX_TEMP,
    ATTR_MIN_TEMP,
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_TEMPERATURE,
    HVACAction,
)
from homeassistant.const import ATTR_ENTITY_ID, ATTR_TEMPERATURE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.kasa_ke100.const import FIELD_FROST

from .conftest import SERVER, TRV

ENTITY = "climate.test_living_room"


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up the config entry."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_entities(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_cloud
) -> None:
    """One climate entity and two sensors per KE100, nothing for other things."""
    await setup(hass, config_entry)

    state = hass.states.get(ENTITY)
    assert state.state == "heat"
    assert state.attributes["current_temperature"] == 19.5
    assert state.attributes[ATTR_TEMPERATURE] == 20
    assert state.attributes[ATTR_MIN_TEMP] == 5
    assert state.attributes[ATTR_MAX_TEMP] == 30
    assert state.attributes[ATTR_HVAC_ACTION] == HVACAction.HEATING
    assert hass.states.get("sensor.test_living_room_temperature").state == "19.5"
    assert hass.states.get("sensor.test_living_room_battery").state == "80"
    assert len(hass.states.async_entity_ids(CLIMATE_DOMAIN)) == 1


async def test_set_temperature(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_cloud
) -> None:
    """A setpoint is written with all three fields and the next version."""
    await setup(hass, config_entry)

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: ENTITY, ATTR_TEMPERATURE: 16.5},
        blocking=True,
    )

    mock_cloud["update"].assert_awaited_once_with(
        SERVER,
        TRV,
        42,
        {"target_temp": 16.5, "temp_unit": "celsius", "frost_protection_on": False},
    )
    assert hass.states.get(ENTITY).attributes[ATTR_TEMPERATURE] == 16.5

    # The request outcome is checked and the state re-read a few seconds later.
    config_entry.runtime_data.cloud.request_result = AsyncMock(return_value={"code": 0})
    reads = mock_cloud["shadows"].await_count
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=20))
    await hass.async_block_till_done()
    config_entry.runtime_data.cloud.request_result.assert_awaited_once_with(
        SERVER, "req-1"
    )
    assert mock_cloud["shadows"].await_count > reads


async def test_set_temperature_refused_with_frost_protection(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_cloud, shadows
) -> None:
    """The write would switch frost protection off, so it is refused."""
    await setup(hass, config_entry)
    shadows[TRV]["state"]["reported"][FIELD_FROST] = True

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            CLIMATE_DOMAIN,
            SERVICE_SET_TEMPERATURE,
            {ATTR_ENTITY_ID: ENTITY, ATTR_TEMPERATURE: 16},
            blocking=True,
        )
    mock_cloud["update"].assert_not_awaited()


async def test_set_temperature_out_of_range(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_cloud
) -> None:
    """Values outside the reported control range are refused."""
    await setup(hass, config_entry)

    with pytest.raises(HomeAssistantError):
        await config_entry.runtime_data.async_set_target(TRV, 31)
    mock_cloud["update"].assert_not_awaited()


async def test_offline_thermostat_unavailable(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_cloud, things
) -> None:
    """A thermostat the cloud lists as offline is unavailable."""
    things[1]["status"] = 0
    await setup(hass, config_entry)

    assert hass.states.get(ENTITY).state == "unavailable"
