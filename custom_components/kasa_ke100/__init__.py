"""Kasa KE100 radiator thermostats through the TP-Link cloud."""

from pathlib import Path
import ssl

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import KasaCloud, decode_nickname
from .const import CONF_PREFIX, CONF_TERMINAL, CONF_TOKEN, DOMAIN
from .coordinator import KasaKe100ConfigEntry, KasaKe100Coordinator

PLATFORMS = [Platform.BUTTON, Platform.CLIMATE, Platform.SENSOR]

# TP-Link's private CA chain from the Kasa APK, the app servers are not publicly signed.
CA_FILE = Path(__file__).parent / "tplink_ca.pem"


def ssl_context() -> ssl.SSLContext:
    """Build the TLS context (blocking, run in the executor)."""
    return ssl.create_default_context(cafile=str(CA_FILE))


def create_cloud(
    hass: HomeAssistant,
    data: dict,
    ctx: ssl.SSLContext,
    entry: KasaKe100ConfigEntry | None,
) -> KasaCloud:
    """Create a cloud client that stores renewed tokens in the config entry."""

    def store_token(token: str) -> None:
        if entry is not None:
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_TOKEN: token}
            )

    return KasaCloud(
        async_get_clientsession(hass),
        ctx,
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
        data[CONF_TERMINAL],
        data.get(CONF_TOKEN),
        store_token,
    )


async def async_setup_entry(hass: HomeAssistant, entry: KasaKe100ConfigEntry) -> bool:
    """Set up the account."""
    ctx = await hass.async_add_executor_job(ssl_context)
    coordinator = KasaKe100Coordinator(
        hass, entry, create_cloud(hass, entry.data, ctx, entry)
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    prefix = entry.data.get(CONF_PREFIX, "")
    registry = dr.async_get(hass)
    for name, hub in coordinator.data.hubs.items():
        device = registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, name)},
            manufacturer="TP-Link",
            model=hub.get("model"),
            sw_version=hub.get("fwVer"),
            name=f"{prefix} {decode_nickname(hub.get('nickname'), 'Hub')}".strip(),
        )
        coordinator.hub_device_ids[name] = device.id

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: KasaKe100ConfigEntry) -> bool:
    """Unload the account."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
