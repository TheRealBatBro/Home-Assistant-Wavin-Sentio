"""Room temperature/humidity sensors, outdoor temperature and controller heartbeat."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Room
from .coordinator import WavinConfigEntry, WavinCoordinator
from .entity import WavinEntity, WavinRoomEntity


@dataclass(frozen=True, kw_only=True)
class RoomSensorDescription(SensorEntityDescription):
    raw_key: str
    value: Callable[[Room], Any]


ROOM_SENSORS = (
    RoomSensorDescription(
        key="temperature",
        raw_key="airTemperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda r: r.air_temperature,
    ),
    RoomSensorDescription(
        key="floor_temperature",
        translation_key="floor_temperature",
        raw_key="floorTemperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda r: r.floor_temperature,
    ),
    RoomSensorDescription(
        key="humidity",
        raw_key="humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda r: r.humidity,
    ),
    RoomSensorDescription(
        key="dehumidifier_state",
        translation_key="dehumidifier_state",
        raw_key="dehumidifierState",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda r: r.raw.get("dehumidifierState"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WavinConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    device = coordinator.data
    entities: list[SensorEntity] = [
        WavinRoomSensor(coordinator, room, description)
        for room in device.rooms.values()
        for description in ROOM_SENSORS
        # Only what the room actually reports: thermostats without e.g. a floor probe
        # leave the field out, and a sensor stuck at 0 would be misleading.
        if room.raw.get(description.raw_key) is not None
    ]
    entities += [WavinOutdoorSensor(coordinator, sensor_id) for sensor_id in device.outdoor_sensors]
    entities.append(WavinHeartbeatSensor(coordinator))
    async_add_entities(entities)


class WavinRoomSensor(WavinRoomEntity, SensorEntity):
    entity_description: RoomSensorDescription

    def __init__(
        self, coordinator: WavinCoordinator, room: Room, description: RoomSensorDescription
    ) -> None:
        super().__init__(coordinator, room, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.room) if self.room else None


class WavinOutdoorSensor(WavinEntity, SensorEntity):
    _attr_translation_key = "outdoor_temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: WavinCoordinator, sensor_id: Any) -> None:
        super().__init__(coordinator, f"outdoor_temperature_{sensor_id}")
        self._sensor_id = sensor_id
        if len(coordinator.data.outdoor_sensors) > 1:
            self._attr_translation_key = "outdoor_temperature_n"
            self._attr_translation_placeholders = {"id": str(sensor_id)}

    @property
    def available(self) -> bool:
        return super().available and self._sensor_id in self.device.outdoor_sensors

    @property
    def native_value(self) -> float | None:
        return self.device.outdoor_sensors.get(self._sensor_id)


class WavinHeartbeatSensor(WavinEntity, SensorEntity):
    """When the controller last checked in with the cloud."""

    _attr_translation_key = "last_heartbeat"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: WavinCoordinator) -> None:
        super().__init__(coordinator, "last_heartbeat")

    @property
    def native_value(self) -> datetime | None:
        return self.device.last_heartbeat
