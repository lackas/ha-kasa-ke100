"""Config flow for Kasa KE100 (cloud)."""

from collections.abc import Mapping
import logging
from typing import Any
import uuid

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import voluptuous as vol

from . import create_cloud, ssl_context
from .api import KasaCloudAuthError, KasaCloudError
from .const import CONF_PREFIX, CONF_TERMINAL, CONF_TOKEN, DOMAIN, MODEL_TRV

_LOGGER = logging.getLogger(__name__)

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class KasaKe100ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Log in once and store the token; the password is kept for an expired token."""

    VERSION = 1

    async def _login(
        self, data: dict[str, Any]
    ) -> tuple[dict[str, str], dict[str, Any]]:
        """Log in and check the account has KE100. Returns (errors, entry data)."""
        ctx = await self.hass.async_add_executor_job(ssl_context)
        cloud = create_cloud(self.hass, {**data, CONF_TOKEN: None}, ctx, None)
        try:
            token = await cloud.login()
            things = await cloud.things()
        except KasaCloudAuthError as err:
            _LOGGER.warning("Kasa login failed: %s", err)
            return {"base": "invalid_auth"}, {}
        except KasaCloudError as err:
            _LOGGER.warning("Kasa cloud unreachable: %s", err)
            return {"base": "cannot_connect"}, {}
        if not any((t.get("model") or "").startswith(MODEL_TRV) for t in things):
            return {"base": "no_devices"}, {}
        return {}, {**data, CONF_TOKEN: token}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the Kasa account."""
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_USERNAME].strip().lower())
            self._abort_if_unique_id_configured()
            data = {
                CONF_USERNAME: user_input[CONF_USERNAME].strip(),
                CONF_PASSWORD: user_input[CONF_PASSWORD],
                CONF_PREFIX: user_input.get(CONF_PREFIX, "").strip(),
                CONF_TERMINAL: str(uuid.uuid4()),
            }
            errors, entry_data = await self._login(data)
            if not errors:
                return self.async_create_entry(
                    title=data[CONF_PREFIX] or data[CONF_USERNAME], data=entry_data
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_USERNAME): str,
                        vol.Required(CONF_PASSWORD): PASSWORD,
                        vol.Optional(CONF_PREFIX, default=""): str,
                    }
                ),
                {k: v for k, v in (user_input or {}).items() if k != CONF_PASSWORD},
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle a rejected login."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the new password."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            errors, entry_data = await self._login(
                {**entry.data, CONF_PASSWORD: user_input[CONF_PASSWORD]}
            )
            if not errors:
                return self.async_update_reload_and_abort(entry, data=entry_data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD}),
            description_placeholders={"username": entry.data[CONF_USERNAME]},
            errors=errors,
        )
