"""Config flow for Huckleberry integration."""
from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from huckleberry_api import HuckleberryAPI

from . import (
    _async_close_api_firestore_clients,
    _async_load_children,
    _is_auth_error,
    _is_retryable_error,
)
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): str,
        vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
    }
)
STEP_REAUTH_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
    }
)


def _form_errors(err: Exception) -> tuple[dict[str, str], dict[str, str]]:
    """Translate an authentication failure into form errors and details."""
    if _is_auth_error(err):
        error_key = "invalid_auth"
    elif isinstance(err, TimeoutError):
        error_key = "timeout"
    elif _is_retryable_error(err):
        error_key = "cannot_connect"
    else:
        error_key = "unknown"

    if isinstance(err, aiohttp.ClientResponseError):
        detail = f"{err.status} {err.message}"
    elif error_key == "unknown":
        detail = f"{type(err).__name__}: {err}"
    else:
        detail = str(err)

    return {"base": error_key}, {"error_details": f"\n\n**Error:** {detail}"}


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Huckleberry."""

    VERSION = 2

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        description_placeholders: dict[str, str] = {}

        if user_input is not None:
            api: HuckleberryAPI | None = None
            try:
                api = HuckleberryAPI(
                    email=user_input[CONF_EMAIL],
                    password=user_input[CONF_PASSWORD],
                    timezone=str(self.hass.config.time_zone),
                    websession=async_get_clientsession(self.hass),
                )

                await api.authenticate()
                children = await _async_load_children(api)
            except Exception as err:
                _LOGGER.exception("Error during Huckleberry config flow")
                errors, description_placeholders = _form_errors(err)
            else:
                if not children:
                    errors["base"] = "no_children"
                else:
                    assert api is not None
                    await self.async_set_unique_id(api.user_uid)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"Huckleberry ({user_input[CONF_EMAIL]})",
                        data=user_input,
                    )
            finally:
                if api is not None:
                    await _async_close_api_firestore_clients(api)

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
            description_placeholders={
                "error_details": description_placeholders.get("error_details", "")
            },
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle reauthentication when stored credentials stop working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect and verify a new password for the existing account."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        description_placeholders: dict[str, str] = {}

        if user_input is not None:
            api: HuckleberryAPI | None = None
            try:
                api = HuckleberryAPI(
                    email=entry.data[CONF_EMAIL],
                    password=user_input[CONF_PASSWORD],
                    timezone=str(self.hass.config.time_zone),
                    websession=async_get_clientsession(self.hass),
                )

                await api.authenticate()
                children = await _async_load_children(api)
            except Exception as err:
                _LOGGER.exception("Error during Huckleberry reauth flow")
                errors, description_placeholders = _form_errors(err)
            else:
                assert api is not None
                await self.async_set_unique_id(api.user_uid)
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                if not children:
                    errors["base"] = "no_children"
                else:
                    return self.async_update_reload_and_abort(
                        entry,
                        data={
                            **entry.data,
                            CONF_PASSWORD: user_input[CONF_PASSWORD],
                        },
                    )
            finally:
                if api is not None:
                    await _async_close_api_firestore_clients(api)

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_DATA_SCHEMA,
            errors=errors,
            description_placeholders={
                "email": entry.data[CONF_EMAIL],
                "error_details": description_placeholders.get("error_details", ""),
            },
        )
