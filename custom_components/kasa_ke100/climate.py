"""Climate entities for the KE100."""

from typing import Any

from homeassistant.components.climate import (
    ATTR_TEMPERATURE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import FIELD_FROST, TEMP_STEP
from .coordinator import KasaKe100ConfigEntry
from .entity import Ke100Entity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KasaKe100ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add one climate entity per KE100."""
    coordinator = entry.runtime_data
    async_add_entities(
        Ke100Climate(coordinator, name) for name in coordinator.data.trvs
    )


class Ke100Climate(Ke100Entity, ClimateEntity):
    """Setpoint control of a KE100. Off and frost protection stay in the Kasa app."""

    _attr_name = None
    _attr_hvac_modes = [HVACMode.HEAT]
    _attr_hvac_mode = HVACMode.HEAT
    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = TEMP_STEP

    def __init__(self, coordinator, thing_name: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, thing_name)
        self._attr_unique_id = thing_name

    @property
    def native_current_temperature(self) -> float | None:
        """Return the measured temperature."""
        return self.trv.reported.get("current_temp")

    @property
    def native_target_temperature(self) -> float | None:
        """Return the setpoint."""
        return self.trv.reported.get("target_temp")

    @property
    def min_temp(self) -> float:
        """Return the lower limit."""
        return self.trv.min_temp

    @property
    def max_temp(self) -> float:
        """Return the upper limit."""
        return self.trv.max_temp

    @property
    def hvac_action(self) -> HVACAction:
        """Return whether the valve is open."""
        return (
            HVACAction.HEATING if "heating" in self.trv.trv_states else HVACAction.IDLE
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return state the climate model has no field for."""
        return {
            "frost_protection": self.trv.reported.get(FIELD_FROST),
            "window_open": "window_open" in self.trv.trv_states,
            "trv_states": self.trv.trv_states,
        }

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set a new setpoint."""
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is None:
            return
        await self.coordinator.async_set_target(self._thing_name, float(temperature))

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Only heat is supported."""
