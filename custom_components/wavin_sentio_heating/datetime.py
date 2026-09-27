"""End time of vacation mode."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import format_datetime
from .coordinator import WavinConfigEntry, WavinCoordinator
from .entity import WavinEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WavinConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([WavinVacationUntil(entry.runtime_data)])


class WavinVacationUntil(WavinEntity, DateTimeEntity):
    _attr_translation_key = "vacation_until"

    def __init__(self, coordinator: WavinCoordinator) -> None:
        super().__init__(coordinator, "vacation_until")

    @property
    def native_value(self) -> datetime | None:
        # Unknown until a vacation end has been set once (the API sends an empty string).
        return self.device.vacation_until

    async def async_set_value(self, value: datetime) -> None:
        await self.coordinator.async_send(
            {"vacationSettings": {"vacationModeUntil": format_datetime(value)}}
        )
