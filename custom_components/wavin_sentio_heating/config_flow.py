"""Config flow: log in, pick a controller; reauth when the password changes."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import Device, WavinAuthError, WavinError, WavinSentioClient
from .const import CONF_DEVICE_NAME, DOMAIN

_LOGGER = logging.getLogger(__name__)

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL)),
        vol.Required(CONF_PASSWORD): PASSWORD,
    }
)


class WavinSentioConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._credentials: dict[str, str] = {}
        self._devices: dict[str, Device] = {}

    async def _async_devices(self, email: str, password: str) -> tuple[list[Device], str | None]:
        client = WavinSentioClient(async_get_clientsession(self.hass), email, password)
        try:
            await client.async_login()
            return await client.async_get_devices(), None
        except WavinAuthError:
            return [], "invalid_auth"
        except WavinError as err:
            _LOGGER.debug("Wavin Sentio unreachable: %s", err)
            return [], "cannot_connect"
        except Exception:
            _LOGGER.exception("Unexpected error talking to Wavin Sentio")
            return [], "unknown"

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            devices, error = await self._async_devices(email, user_input[CONF_PASSWORD])
            if error:
                errors["base"] = error
            else:
                configured = self._async_current_ids(include_ignore=False)
                self._devices = {d.name: d for d in devices if d.name not in configured}
                if not devices:
                    return self.async_abort(reason="no_devices")
                if not self._devices:
                    return self.async_abort(reason="already_configured")
                self._credentials = {CONF_EMAIL: email, CONF_PASSWORD: user_input[CONF_PASSWORD]}
                if len(self._devices) == 1:
                    return await self._async_create(next(iter(self._devices)))
                return await self.async_step_device()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return await self._async_create(user_input[CONF_DEVICE_NAME])
        options = [
            SelectOptionDict(value=name, label=device.title)
            for name, device in self._devices.items()
        ]
        return self.async_show_form(
            step_id="device",
            data_schema=vol.Schema(
                {vol.Required(CONF_DEVICE_NAME): SelectSelector(SelectSelectorConfig(options=options))}
            ),
        )

    async def _async_create(self, device_name: str) -> ConfigFlowResult:
        await self.async_set_unique_id(device_name)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=self._devices[device_name].title,
            data={**self._credentials, CONF_DEVICE_NAME: device_name},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            devices, error = await self._async_devices(email, user_input[CONF_PASSWORD])
            if error:
                errors["base"] = error
            elif entry.data[CONF_DEVICE_NAME] not in {d.name for d in devices}:
                errors["base"] = "device_missing"
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_EMAIL: email, CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                USER_SCHEMA, {CONF_EMAIL: entry.data[CONF_EMAIL]}
            ),
            description_placeholders={"name": entry.title},
            errors=errors,
        )
