"""Base entity for a KE100."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import decode_nickname
from .const import CONF_PREFIX, DOMAIN
from .coordinator import KasaKe100Coordinator, Ke100State


class HubEntity(CoordinatorEntity[KasaKe100Coordinator]):
    """An entity of the KH100 hub (scenes)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: KasaKe100Coordinator, hub: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._hub = hub
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, hub)})


class Ke100Entity(CoordinatorEntity[KasaKe100Coordinator]):
    """One KE100 thermostat."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: KasaKe100Coordinator, thing_name: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._thing_name = thing_name
        thing = self.trv.thing
        prefix = coordinator.config_entry.data.get(CONF_PREFIX, "")
        room = decode_nickname(thing.get("nickname"), thing.get("model") or "KE100")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, thing_name)},
            manufacturer="TP-Link",
            model=thing.get("model"),
            sw_version=thing.get("fwVer"),
            name=f"{prefix} {room}".strip(),
        )
        if hub := coordinator.hub_device_ids.get(thing["edgeThingName"]):
            self._attr_device_info["via_device_id"] = hub

    @property
    def trv(self) -> Ke100State:
        """Return the current state of this thermostat."""
        return self.coordinator.data.trvs[self._thing_name]

    @property
    def available(self) -> bool:
        """Return whether the thermostat is reachable."""
        return (
            super().available
            and self._thing_name in self.coordinator.data.trvs
            and self.trv.online
        )
