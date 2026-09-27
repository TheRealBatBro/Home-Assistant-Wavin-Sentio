"""Controller-wide standby and vacation switches."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import STANDBY_OFF, STANDBY_ON, VACATION_OFF, VACATION_ON
from .coordinator import WavinConfigEntry, WavinCoordinator
from .entity import WavinEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WavinConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([WavinStandbySwitch(coordinator), WavinVacationSwitch(coordinator)])


class WavinStandbySwitch(WavinEntity, SwitchEntity):
    _attr_translation_key = "standby"

    def __init__(self, coordinator: WavinCoordinator) -> None:
        super().__init__(coordinator, "standby")

    @property
    def is_on(self) -> bool:
        return self.device.standby_mode == STANDBY_ON

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_send({"standbyMode": STANDBY_ON})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_send({"standbyMode": STANDBY_OFF})


class WavinVacationSwitch(WavinEntity, SwitchEntity):
    _attr_translation_key = "vacation"

    def __init__(self, coordinator: WavinCoordinator) -> None:
        super().__init__(coordinator, "vacation")

    @property
    def is_on(self) -> bool:
        return self.device.vacation_mode == VACATION_ON

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_send({"vacationSettings": {"vacationMode": VACATION_ON}})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_send({"vacationSettings": {"vacationMode": VACATION_OFF}})
