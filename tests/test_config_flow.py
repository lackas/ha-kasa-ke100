"""Tests for the config flow."""

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.kasa_ke100.api import KasaCloudAuthError, KasaCloudError
from custom_components.kasa_ke100.const import (
    CONF_PREFIX,
    CONF_TERMINAL,
    CONF_TOKEN,
    DOMAIN,
)

from .conftest import USERNAME

INPUT = {CONF_USERNAME: USERNAME, CONF_PASSWORD: "secret", CONF_PREFIX: "Test"}


async def test_user_flow(hass: HomeAssistant, mock_cloud) -> None:
    """Login stores the token and a fresh terminal id."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    with patch("custom_components.kasa_ke100.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], INPUT
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Test"
    assert result["data"][CONF_TOKEN] == "new-token"
    assert result["data"][CONF_TERMINAL]
    mock_cloud["login"].assert_awaited_once()


async def test_user_flow_errors(hass: HomeAssistant, mock_cloud, things) -> None:
    """Rejected logins, an unreachable cloud and accounts without KE100."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    for side_effect, error in (
        (KasaCloudAuthError("bad"), "invalid_auth"),
        (KasaCloudError("down"), "cannot_connect"),
    ):
        mock_cloud["login"].side_effect = side_effect
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], INPUT
        )
        assert result["errors"] == {"base": error}

    mock_cloud["login"].side_effect = None
    things[:] = [t for t in things if not t["model"].startswith("KE100")]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], INPUT)
    assert result["errors"] == {"base": "no_devices"}


async def test_duplicate_account(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_cloud
) -> None:
    """The same account is only configured once."""
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], INPUT)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_cloud
) -> None:
    """A new password replaces the old one and the token."""
    config_entry.add_to_hass(hass)
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    with patch(
        "custom_components.kasa_ke100.async_setup_entry",
        AsyncMock(return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: "new"}
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data[CONF_PASSWORD] == "new"
    assert config_entry.data[CONF_TOKEN] == "new-token"


async def test_email_challenge(hass, mock_cloud):
    """Retry a mistyped code without a second password login or email."""
    from custom_components.kasa_ke100.api import EmailCodeRequired, KasaCloud

    challenge = EmailCodeRequired("https://test.tplinkcloud.com", "process")
    mock_cloud["login"].side_effect = challenge
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with (
        patch.object(KasaCloud, "send_email_code", new_callable=AsyncMock) as send,
        patch.object(KasaCloud, "verify_email_code", new_callable=AsyncMock) as verify,
        patch("custom_components.kasa_ke100.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], INPUT
        )
        assert result["step_id"] == "email_code"
        verify.side_effect = [KasaCloudAuthError("invalid"), "verified"]
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"code": "001234"}
        )
        assert result["errors"] == {"base": "invalid_code"}
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"code": "001235"}
        )
        assert result["data"][CONF_TOKEN] == "verified"
        assert "code" not in result["data"]
        verify.assert_awaited_with(challenge, "001235")
        send.assert_awaited_once_with(challenge)
        mock_cloud["login"].assert_awaited_once()
