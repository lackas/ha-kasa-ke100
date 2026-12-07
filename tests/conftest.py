"""Fixtures for the Kasa KE100 tests. All data is made up."""

from unittest.mock import AsyncMock, patch

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kasa_ke100.const import (
    CONF_PREFIX,
    CONF_TERMINAL,
    CONF_TOKEN,
    DOMAIN,
)

SERVER = "https://euw1-app-server.iot.i.tplinkcloud.com"
HUB = "hub-0001"
TRV = "trv-0001"
USERNAME = "user@example.com"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load the integration from custom_components."""
    return


def b64(text: str) -> str:
    """Encode a nickname the way the cloud does."""
    import base64

    return base64.b64encode(text.encode()).decode()


@pytest.fixture
def things() -> list[dict]:
    """Thing list with one hub, one KE100 and an unrelated plug."""
    return [
        {"thingName": HUB, "model": "KH100(EU)", "nickname": b64("Hub"), "status": 1},
        {
            "thingName": TRV,
            "model": "KE100(EU)",
            "nickname": b64("Living Room"),
            "edgeThingName": HUB,
            "appServerUrlV2": SERVER,
            "status": 1,
            "fwVer": "2.8.0",
        },
        {"thingName": "plug-0001", "model": "KP115(EU)", "status": 1},
    ]


@pytest.fixture
def shadows() -> dict[str, dict]:
    """Shadow of the KE100."""
    return {
        TRV: {
            "thingName": TRV,
            "version": 41,
            "state": {
                "reported": {
                    "current_temp": 19.5,
                    "target_temp": 20,
                    "temp_unit": "celsius",
                    "frost_protection_on": False,
                    "min_control_temp": 5,
                    "max_control_temp": 30,
                    "battery_percentage": 80,
                    "trv_states": ["heating"],
                }
            },
        }
    }


def scene(smart_id: str, name: str, thing: str, target, manual: bool = True) -> dict:
    """A Kasa scene that sets one thing."""
    return {
        "id": smart_id,
        "name": name,
        "enabled": True,
        "triggerSetting": {"isManual": True} if manual else {"timeSetting": {}},
        "actionSetting": {
            "things": [
                {
                    "thingName": thing,
                    "stateDesired": {
                        "temp_unit": "celsius",
                        "frost_protection_on": False,
                        "target_temp": target,
                    },
                    "delaySeconds": 0,
                }
            ]
        },
    }


@pytest.fixture
def smarts() -> list[dict]:
    """Two heating scenes, one that switches a plug, one on a schedule."""
    return [
        scene("scene-away", "Away", TRV, 15),
        scene("scene-comfort", "Comfort", TRV, 20),
        scene("scene-plug", "Lights", "plug-0001", 20),
        scene("scene-timed", "Morning", TRV, 21, manual=False),
    ]


@pytest.fixture
def mock_cloud(things, shadows, smarts):
    """Patch the cloud client methods."""
    with (
        patch(
            "custom_components.kasa_ke100.api.KasaCloud.discover",
            AsyncMock(return_value=SERVER),
        ),
        patch(
            "custom_components.kasa_ke100.api.KasaCloud.things",
            AsyncMock(return_value=things),
        ),
        patch(
            "custom_components.kasa_ke100.api.KasaCloud.shadows",
            AsyncMock(return_value=shadows),
        ) as shadow_mock,
        patch(
            "custom_components.kasa_ke100.api.KasaCloud.update_shadow",
            AsyncMock(return_value="req-1"),
        ) as update_mock,
        patch(
            "custom_components.kasa_ke100.api.KasaCloud.login",
            AsyncMock(return_value="new-token"),
        ) as login_mock,
        patch(
            "custom_components.kasa_ke100.api.KasaCloud.smarts",
            AsyncMock(return_value=smarts),
        ),
        patch(
            "custom_components.kasa_ke100.api.KasaCloud.run_smart",
            AsyncMock(return_value="req-2"),
        ) as run_mock,
    ):
        yield {
            "shadows": shadow_mock,
            "update": update_mock,
            "login": login_mock,
            "run": run_mock,
        }


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """A configured account."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=USERNAME,
        title="Test",
        data={
            CONF_USERNAME: USERNAME,
            CONF_PASSWORD: "secret",
            CONF_PREFIX: "Test",
            CONF_TERMINAL: "00000000-0000-0000-0000-000000000000",
            CONF_TOKEN: "token",
        },
    )
