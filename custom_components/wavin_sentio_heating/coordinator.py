"""Polling coordinator: one GetDevice call per interval for one Sentio controller."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Device, WavinAuthError, WavinError, WavinSentioClient
from .const import CONF_DEVICE_NAME, DOMAIN, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)

type WavinConfigEntry = ConfigEntry[WavinCoordinator]


class WavinCoordinator(DataUpdateCoordinator[Device]):
    """Holds the latest state of the controller."""

    config_entry: WavinConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: WavinConfigEntry, client: WavinSentioClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.device_name: str = entry.data[CONF_DEVICE_NAME]

    async def _async_update_data(self) -> Device:
        try:
            return await self.client.async_get_device(self.device_name)
        except WavinAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except WavinError as err:
            raise UpdateFailed(str(err)) from err

    async def async_send(self, sentio: dict[str, Any]) -> None:
        """Send a config change and show it right away.

        The cloud takes a while to reflect a change in GetDevice, so an immediate
        refresh would flip the entity back (the "press the switch twice" bug). The
        change is applied locally instead and the poll timer restarts from now.
        """
        try:
            await self.client.async_send_config(self.device_name, sentio)
        except WavinAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(f"Wavin Sentio rejected the login: {err}") from err
        except WavinError as err:
            raise HomeAssistantError(f"Could not update Wavin Sentio: {err}") from err
        self.async_set_updated_data(self.data.with_config(sentio))
