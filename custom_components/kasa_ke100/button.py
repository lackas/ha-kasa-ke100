"""Buttons that run the manual heating scenes of the Kasa app."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import KasaKe100ConfigEntry, KasaKe100Coordinator, KasaScene
from .entity import HubEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KasaKe100ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a button per scene, also for scenes created later in the app."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new = [s for s in coordinator.data.scenes.values() if s.id not in known]
        known.update(s.id for s in new)
        async_add_entities(SceneButton(coordinator, scene) for scene in new)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


class SceneButton(HubEntity, ButtonEntity):
    """Run one Kasa scene."""

    def __init__(self, coordinator: KasaKe100Coordinator, scene: KasaScene) -> None:
        """Initialize the button."""
        super().__init__(coordinator, scene.hub)
        self._scene_id = scene.id
        self._attr_unique_id = f"scene_{scene.id}"
        self._attr_name = scene.name

    @property
    def available(self) -> bool:
        """Return whether the scene still exists."""
        return super().available and self._scene_id in self.coordinator.data.scenes

    async def async_press(self) -> None:
        """Run the scene."""
        await self.coordinator.async_run_scene(self._scene_id)
