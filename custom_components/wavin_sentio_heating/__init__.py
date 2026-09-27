"""The Wavin Sentio Heating integration (underfloor heating via the Wavin Sentio cloud)."""

from __future__ import annotations

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import WavinSentioClient
from .coordinator import WavinConfigEntry, WavinCoordinator
from .entity import controller_info

PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.DATETIME,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: WavinConfigEntry) -> bool:
    """Set up one Sentio controller."""
    client = WavinSentioClient(
        async_get_clientsession(hass), entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD]
    )
    coordinator = WavinCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _async_link_rooms(hass, entry)
    return True


def _async_link_rooms(hass: HomeAssistant, entry: WavinConfigEntry) -> None:
    """Show each room device as connected via the controller.

    Done in the registry rather than DeviceInfo.via_device_id, which only exists
    from Home Assistant 2026.8.
    """
    registry = dr.async_get(hass)
    controller = registry.async_get_or_create(
        config_entry_id=entry.entry_id, **controller_info(entry.runtime_data.data)
    )
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if device.id != controller.id and device.via_device_id != controller.id:
            registry.async_update_device(device.id, via_device_id=controller.id)


async def async_unload_entry(hass: HomeAssistant, entry: WavinConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
