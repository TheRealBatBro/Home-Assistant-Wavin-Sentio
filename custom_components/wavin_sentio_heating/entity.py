"""Base entities: one device for the controller, one per room linked via it."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Device, Room
from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import WavinCoordinator


def controller_info(device: Device) -> dict[str, Any]:
    """Fields of the controller device, for DeviceInfo and the device registry alike."""
    return {
        "identifiers": {(DOMAIN, device.name)},
        "name": device.title,
        "manufacturer": MANUFACTURER,
        "model": MODEL,
        "serial_number": device.serial_number,
        "sw_version": device.firmware,
    }


class WavinEntity(CoordinatorEntity[WavinCoordinator]):
    """Entity on the controller device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: WavinCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_name}_{key}"
        self._attr_device_info = DeviceInfo(**controller_info(coordinator.data))

    @property
    def device(self) -> Device:
        return self.coordinator.data


class WavinRoomEntity(WavinEntity):
    """Entity on a room device."""

    def __init__(self, coordinator: WavinCoordinator, room: Room, key: str) -> None:
        super().__init__(coordinator, f"room_{room.id}_{key}")
        self.room_id = room.id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{coordinator.device_name}_room_{room.id}")},
            name=room.name,
            manufacturer=MANUFACTURER,
            model=f"{MODEL} room",
        )

    @property
    def room(self) -> Room | None:
        return self.device.rooms.get(self.room_id)

    @property
    def available(self) -> bool:
        return super().available and self.room is not None
