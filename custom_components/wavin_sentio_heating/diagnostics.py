"""Diagnostics: the raw controller data, so unsupported fields can be spotted."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .coordinator import WavinConfigEntry

TO_REDACT = {
    CONF_EMAIL,
    CONF_PASSWORD,
    "serialNumber",
    "registrationKey",
    "macAddress",
    "ipAddress",
    "users",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: WavinConfigEntry
) -> dict[str, Any]:
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "device": async_redact_data(entry.runtime_data.data.raw, TO_REDACT),
    }
