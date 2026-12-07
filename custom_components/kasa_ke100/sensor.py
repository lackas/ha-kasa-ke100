"""Sensors for the KE100 (temperature for statistics, battery)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import KasaKe100ConfigEntry, KasaKe100Coordinator
from .entity import HubEntity, Ke100Entity

STATE_MANUAL = "manual"

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class Ke100SensorDescription(SensorEntityDescription):
    """Sensor reading one reported shadow field."""

    value_fn: Callable[[dict[str, Any]], Any]


SENSORS = (
    Ke100SensorDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda r: r.get("current_temp"),
    ),
    Ke100SensorDescription(
        key="battery",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda r: r.get("battery_percentage"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KasaKe100ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of every KE100."""
    coordinator = entry.runtime_data
    async_add_entities(
        Ke100Sensor(coordinator, name, description)
        for name in coordinator.data.trvs
        for description in SENSORS
    )
    async_add_entities(
        ActiveSceneSensor(coordinator, hub) for hub in coordinator.data.hubs
    )


class Ke100Sensor(Ke100Entity, SensorEntity):
    """A reported value of a KE100."""

    entity_description: Ke100SensorDescription

    def __init__(
        self,
        coordinator: KasaKe100Coordinator,
        thing_name: str,
        description: Ke100SensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, thing_name)
        self.entity_description = description
        self._attr_unique_id = f"{thing_name}_{description.key}"

    @property
    def native_value(self) -> Any:
        """Return the reported value."""
        return self.entity_description.value_fn(self.trv.reported)


class ActiveSceneSensor(HubEntity, SensorEntity):
    """The scene whose setpoints all thermostats of the hub currently have."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_translation_key = "active_scene"

    def __init__(self, coordinator: KasaKe100Coordinator, hub: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, hub)
        self._attr_unique_id = f"{hub}_active_scene"

    @property
    def options(self) -> list[str]:
        """Return the scene names of the hub plus manual."""
        scenes = self.coordinator.data.scenes.values()
        return [s.name for s in scenes if s.hub == self._hub] + [STATE_MANUAL]

    @property
    def native_value(self) -> str:
        """Return the matching scene, or manual."""
        scene = self.coordinator.data.active_scene(self._hub)
        return scene.name if scene else STATE_MANUAL
