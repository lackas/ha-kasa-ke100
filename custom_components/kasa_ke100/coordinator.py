"""Polling coordinator for the KE100 thermostats of one Kasa account."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HassJob, HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    KasaCloud,
    KasaCloudAuthError,
    KasaCloudError,
    cloud_base,
    decode_nickname,
)
from .const import (
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FIELD_FROST,
    FIELD_TARGET,
    FIELD_UNIT,
    MAX_TEMP_FALLBACK,
    MIN_TEMP_FALLBACK,
    MODEL_HUB,
    MODEL_TRV,
    UNIT_CELSIUS,
)

_LOGGER = logging.getLogger(__name__)

# Seconds after a write: the cloud answers the request after ~10 s, the device reports
# the new setpoint within seconds of accepting it.
CONFIRM_DELAY = 12

type KasaKe100ConfigEntry = ConfigEntry[KasaKe100Coordinator]


@dataclass
class Ke100State:
    """Thing metadata and shadow of one KE100."""

    thing: dict[str, Any]
    server: str
    version: int = 0
    reported: dict[str, Any] = field(default_factory=dict)

    @property
    def online(self) -> bool:
        """Return whether the cloud lists the thermostat as online."""
        return self.thing.get("status") == 1

    @property
    def min_temp(self) -> float:
        """Return the lower control limit."""
        return float(self.reported.get("min_control_temp") or MIN_TEMP_FALLBACK)

    @property
    def max_temp(self) -> float:
        """Return the upper control limit."""
        return float(self.reported.get("max_control_temp") or MAX_TEMP_FALLBACK)

    @property
    def trv_states(self) -> list[str]:
        """Return the device state flags (heating, window_open, ...)."""
        return list(self.reported.get("trv_states") or [])


@dataclass
class KasaScene:
    """A manual Kasa scene that only sets KE100 setpoints."""

    id: str
    name: str
    hub: str
    targets: dict[str, float]


@dataclass
class KasaKe100Data:
    """Everything one poll returns."""

    hubs: dict[str, dict[str, Any]]
    trvs: dict[str, Ke100State]
    scenes: dict[str, KasaScene] = field(default_factory=dict)

    def active_scene(self, hub: str) -> KasaScene | None:
        """Return the scene of this hub whose setpoints all thermostats have."""
        for scene in self.scenes.values():
            if scene.hub == hub and all(
                self.trvs[name].reported.get(FIELD_TARGET) == target
                for name, target in scene.targets.items()
            ):
                return scene
        return None


def heating_scenes(
    smarts: list[dict[str, Any]], trvs: dict[str, Ke100State]
) -> dict[str, KasaScene]:
    """Pick the manual scenes that only change setpoints of known thermostats.

    Scenes that also switch other devices, run delayed, or start on a schedule are
    left to the Kasa app, a button could not show what they do.
    """
    scenes: dict[str, KasaScene] = {}
    for smart in smarts:
        setting = smart.get("actionSetting") or {}
        actions = setting.get("things") or []
        if (
            not smart.get("enabled")
            or not (smart.get("triggerSetting") or {}).get("isManual")
            or set(setting) != {"things"}
            or not actions
        ):
            continue
        targets: dict[str, float] = {}
        for action in actions:
            name = action.get("thingName")
            target = (action.get("stateDesired") or {}).get(FIELD_TARGET)
            if (
                name not in trvs
                or isinstance(target, bool)
                or not isinstance(target, int | float)
                or action.get("delaySeconds")
            ):
                break
            targets[name] = float(target)
        else:
            scenes[smart["id"]] = KasaScene(
                id=smart["id"],
                name=smart.get("name") or smart["id"],
                hub=trvs[actions[0]["thingName"]].thing["edgeThingName"],
                targets=targets,
            )
    return scenes


class KasaKe100Coordinator(DataUpdateCoordinator[KasaKe100Data]):
    """Read all KE100 of the account in one go."""

    config_entry: KasaKe100ConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: KasaKe100ConfigEntry, cloud: KasaCloud
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.cloud = cloud
        self.hub_device_ids: dict[str, str] = {}

    async def _async_update_data(self) -> KasaKe100Data:
        try:
            things = await self.cloud.things()
            base = await self.cloud.discover()
            hubs = {
                t["thingName"]: t
                for t in things
                if (t.get("model") or "").startswith(MODEL_HUB)
            }
            trvs = {
                t["thingName"]: Ke100State(
                    thing=t, server=cloud_base(t.get("appServerUrlV2") or base)
                )
                for t in things
                if (t.get("model") or "").startswith(MODEL_TRV)
                and t.get("edgeThingName") in hubs
            }
            by_server: dict[str, list[str]] = defaultdict(list)
            for name, trv in trvs.items():
                by_server[trv.server].append(name)
            for server, names in by_server.items():
                rows = await self.cloud.shadows(server, names)
                for name in names:
                    row = rows.get(name) or {}
                    trvs[name].version = int(row.get("version") or 0)
                    trvs[name].reported = (row.get("state") or {}).get("reported") or {}
            scenes = heating_scenes(await self.cloud.smarts(), trvs)
        except KasaCloudAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except KasaCloudError as err:
            raise UpdateFailed(str(err)) from err
        return KasaKe100Data(hubs=hubs, trvs=trvs, scenes=scenes)

    async def async_set_target(self, name: str, target: float) -> None:
        """Set an absolute Celsius setpoint on one KE100."""
        trv = self.data.trvs[name]
        try:
            row = (await self.cloud.shadows(trv.server, [name])).get(name)
            if not row:
                raise HomeAssistantError("Thermostat not found in the cloud")
            reported = (row.get("state") or {}).get("reported") or {}
            if reported.get(FIELD_UNIT) != UNIT_CELSIUS:
                raise HomeAssistantError("Thermostat is not set to Celsius")
            low = reported.get("min_control_temp", MIN_TEMP_FALLBACK)
            high = reported.get("max_control_temp", MAX_TEMP_FALLBACK)
            if not low <= target <= high:
                raise HomeAssistantError(f"Setpoint outside {low}–{high} °C")
            # The write always carries frost_protection_on=false (the device ignores a
            # setpoint without it), so refuse rather than switch frost protection off.
            if reported.get(FIELD_FROST) is not False:
                raise HomeAssistantError(
                    "Frost protection is on, change it in the Kasa app"
                )
            request_id = await self.cloud.update_shadow(
                trv.server,
                name,
                int(row.get("version") or 0) + 1,
                {FIELD_TARGET: target, FIELD_UNIT: UNIT_CELSIUS, FIELD_FROST: False},
            )
        except KasaCloudAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(str(err)) from err
        except KasaCloudError as err:
            raise HomeAssistantError(f"Could not set setpoint: {err}") from err

        trv.reported = {**trv.reported, FIELD_TARGET: target}
        self.async_update_listeners()
        self._confirm_later(trv.server, request_id)

    async def async_run_scene(self, scene_id: str) -> None:
        """Run a Kasa scene."""
        scene = self.data.scenes[scene_id]
        try:
            request_id = await self.cloud.run_smart(scene_id)
            server = await self.cloud.discover()
        except KasaCloudAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(str(err)) from err
        except KasaCloudError as err:
            raise HomeAssistantError(f"Could not run scene: {err}") from err

        for name, target in scene.targets.items():
            trv = self.data.trvs[name]
            trv.reported = {**trv.reported, FIELD_TARGET: target}
        self.async_update_listeners()
        self._confirm_later(server, request_id)

    def _confirm_later(self, server: str, request_id: str | None) -> None:
        """Log what the cloud did not apply, then read the real state."""

        async def _confirm(_now: Any) -> None:
            if request_id:
                try:
                    result = await self.cloud.request_result(server, request_id)
                except KasaCloudError as err:
                    _LOGGER.debug("Request %s not checkable: %s", request_id, err)
                else:
                    # A scene run answers with one log entry per thermostat.
                    logs = (result.get("data") or {}).get("logs") or [result]
                    for log in logs:
                        if log.get("code") not in (0, None):
                            thing = (log.get("actionSetting") or {}).get("thing") or {}
                            _LOGGER.warning(
                                "Cloud could not apply the change to %s (code %s)",
                                decode_nickname(
                                    thing.get("nickname"),
                                    thing.get("thingName", "a thermostat"),
                                ),
                                log.get("code"),
                            )
            await self.async_request_refresh()

        async_call_later(
            self.hass, CONFIRM_DELAY, HassJob(_confirm, cancel_on_shutdown=True)
        )
