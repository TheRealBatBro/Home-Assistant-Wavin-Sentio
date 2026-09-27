"""Per-room thermostat lock (child lock / hotel mode)."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Room
from .coordinator import WavinConfigEntry, WavinCoordinator
from .entity import WavinRoomEntity

LOCK_MODES = {
    "unlocked": "LOCK_MODE_UNLOCKED",
    "locked": "LOCK_MODE_LOCKED",
    "hotel": "LOCK_MODE_HOTEL",
}
LOCK_OPTIONS = {v: k for k, v in LOCK_MODES.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WavinConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        WavinLockSelect(coordinator, room)
        for room in coordinator.data.rooms.values()
        if room.lock_mode in LOCK_OPTIONS
    )


class WavinLockSelect(WavinRoomEntity, SelectEntity):
    _attr_translation_key = "lock_mode"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(LOCK_MODES)

    def __init__(self, coordinator: WavinCoordinator, room: Room) -> None:
        super().__init__(coordinator, room, "lock_mode")

    @property
    def current_option(self) -> str | None:
        return LOCK_OPTIONS.get(self.room.lock_mode) if self.room else None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_send(
            {"rooms": [{"id": self.room_id, "lockMode": LOCK_MODES[option]}]}
        )
