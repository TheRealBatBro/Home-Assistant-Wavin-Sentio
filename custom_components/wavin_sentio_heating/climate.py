"""Climate entity per Sentio room."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import HC_COOLING, HC_HEATING, STANDBY_ON, VACATION_OFF, VACATION_ON
from .const import DOMAIN
from .coordinator import WavinConfigEntry, WavinCoordinator
from .entity import WavinRoomEntity

PRESET_VACATION = "vacation"
# HA preset name -> Sentio temperature preset type.
PRESETS = {
    "eco": "TYPE_ECO",
    "comfort": "TYPE_COMFORT",
    "extra_comfort": "TYPE_EXTRA_COMFORT",
}
HC_TO_HVAC = {HC_HEATING: HVACMode.HEAT, HC_COOLING: HVACMode.COOL}
HVAC_TO_HC = {v: k for k, v in HC_TO_HVAC.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WavinConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        WavinRoomClimate(coordinator, room) for room in coordinator.data.rooms.values()
    )


def _error(key: str) -> ServiceValidationError:
    return ServiceValidationError(translation_domain=DOMAIN, translation_key=key)


if hasattr(ClimateEntity, "native_temperature_unit"):
    _ClimateBase = ClimateEntity
else:

    class _ClimateBase(ClimateEntity):
        """Home Assistant before 2026.11 only knows the names without native_."""

        @property
        def temperature_unit(self) -> str:
            return self._attr_native_temperature_unit

        @property
        def current_temperature(self) -> float | None:
            return self.native_current_temperature

        @property
        def target_temperature(self) -> float | None:
            return self.native_target_temperature


class WavinRoomClimate(WavinRoomEntity, _ClimateBase):
    """A room thermostat."""

    _attr_name = None
    _attr_translation_key = "room"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 0.5
    _attr_preset_modes = [*PRESETS, PRESET_VACATION]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.PRESET_MODE
    )

    def __init__(self, coordinator: WavinCoordinator, room) -> None:
        super().__init__(coordinator, room, "climate")

    @property
    def native_current_temperature(self) -> float | None:
        return self.room.air_temperature if self.room else None

    @property
    def current_humidity(self) -> float | None:
        return self.room.humidity if self.room else None

    @property
    def native_target_temperature(self) -> float | None:
        return self.room.setpoint if self.room else None

    @property
    def min_temp(self) -> float:
        return (self.room and self.room.min_setpoint) or super().min_temp

    @property
    def max_temp(self) -> float:
        return (self.room and self.room.max_setpoint) or super().max_temp

    @property
    def hvac_modes(self) -> list[HVACMode]:
        modes = [HC_TO_HVAC[m] for m in self.device.available_hc_modes if m in HC_TO_HVAC]
        if not modes:
            modes = [HC_TO_HVAC.get(self.device.hc_mode, HVACMode.HEAT)]
        return modes

    @property
    def hvac_mode(self) -> HVACMode:
        return HC_TO_HVAC.get(self.device.hc_mode, HVACMode.HEAT)

    @property
    def hvac_action(self) -> HVACAction | None:
        if self.device.standby_mode == STANDBY_ON:
            return HVACAction.OFF
        state = self.room.temperature_state if self.room else None
        if state == "TEMPERATURE_STATE_HEATING":
            return HVACAction.HEATING
        if state == "TEMPERATURE_STATE_COOLING":
            return HVACAction.COOLING
        return HVACAction.IDLE

    def _presets_for_mode(self) -> dict[str, float]:
        """Preset setpoints that apply to the controller's current heat/cool mode."""
        out: dict[str, float] = {}
        for preset in self.room.presets if self.room else []:
            if preset.setpoint is None or (preset.hc_mode and preset.hc_mode != self.device.hc_mode):
                continue
            for name, preset_type in PRESETS.items():
                if preset.type == preset_type:
                    out[name] = preset.setpoint
        return out

    @property
    def preset_mode(self) -> str | None:
        if not self.room:
            return None
        if self.room.vacation_mode == VACATION_ON:
            return PRESET_VACATION
        for name, setpoint in self._presets_for_mode().items():
            if setpoint == self.room.setpoint:
                return name
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        room = self.room
        if not room:
            return {}
        attrs: dict[str, Any] = {
            "floor_temperature": room.floor_temperature,
            "air_temperature": room.air_temperature,
        }
        if "dehumidifierState" in room.raw:
            attrs["dehumidifier_state"] = room.raw["dehumidifierState"]
        return attrs

    def _check_writable(self) -> None:
        if self.device.standby_mode == STANDBY_ON:
            raise _error("standby_active")

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        self._check_writable()
        room: dict[str, Any] = {"id": self.room_id, "setpointTemperature": float(temperature)}
        if self.room and self.room.vacation_mode == VACATION_ON:
            # A manual setpoint takes the room out of vacation, as in the Sentio app.
            room["vacationMode"] = VACATION_OFF
        await self.coordinator.async_send({"rooms": [room]})

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        self._check_writable()
        if preset_mode == PRESET_VACATION:
            if self.device.vacation_mode != VACATION_ON:
                raise _error("vacation_not_active")
            await self.coordinator.async_send(
                {"rooms": [{"id": self.room_id, "vacationMode": VACATION_ON}]}
            )
            return
        setpoint = self._presets_for_mode().get(preset_mode)
        if setpoint is None:
            raise _error("preset_unavailable")
        await self.async_set_temperature(**{ATTR_TEMPERATURE: setpoint})

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Switch the whole controller between heating and cooling."""
        if hvac_mode not in self.hvac_modes:
            raise _error("hvac_mode_unavailable")
        if hvac_mode != self.hvac_mode:
            await self.coordinator.async_send({"hcMode": HVAC_TO_HC[hvac_mode]})
