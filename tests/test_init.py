"""Setup, entities and actions inside Home Assistant."""

import json

from freezegun.api import FrozenDateTimeFactory
import pytest
from homeassistant.components.climate import (
    ATTR_HVAC_ACTION,
    ATTR_PRESET_MODE,
    DOMAIN as CLIMATE,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, ATTR_TEMPERATURE, STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.wavin_sentio_heating.api import DEVICE_SERVICE
from custom_components.wavin_sentio_heating.climate import WavinRoomClimate
from custom_components.wavin_sentio_heating.const import DOMAIN, UPDATE_INTERVAL
from custom_components.wavin_sentio_heating.diagnostics import async_get_config_entry_diagnostics

from .conftest import DEVICE_NAME, device, mock_cloud, sent_configs


async def test_setup_creates_entities(hass, setup_integration):
    assert setup_integration.state is ConfigEntryState.LOADED

    stue = hass.states.get("climate.stue")
    assert stue.state == HVACMode.HEAT
    assert stue.attributes["current_temperature"] == 21.3
    assert stue.attributes["temperature"] == 21.5
    assert stue.attributes["current_humidity"] == 48
    assert stue.attributes["min_temp"] == 6 and stue.attributes["max_temp"] == 30
    assert stue.attributes[ATTR_HVAC_ACTION] == HVACAction.HEATING
    assert stue.attributes[ATTR_PRESET_MODE] == "comfort"
    assert stue.attributes["hvac_modes"] == [HVACMode.HEAT, HVACMode.COOL]
    assert stue.attributes["floor_temperature"] == 24.1

    # Room without personalised title falls back to the default title.
    room2 = hass.states.get("climate.room_2")
    assert room2.attributes[ATTR_HVAC_ACTION] == HVACAction.IDLE
    assert room2.attributes[ATTR_PRESET_MODE] == "eco"

    assert hass.states.get("sensor.stue_temperature").state == "21.3"
    assert hass.states.get("sensor.stue_floor_temperature").state == "24.1"
    assert hass.states.get("sensor.stue_humidity").state == "48.0"
    assert hass.states.get("sensor.room_2_temperature").state == "19.0"
    # No hardware -> no entity instead of a sensor stuck at 0.
    assert hass.states.get("sensor.room_2_floor_temperature") is None
    assert hass.states.get("sensor.room_2_humidity") is None

    # The cloud's constant without its prefix, and only for rooms that report it.
    assert hass.states.get("sensor.stue_dehumidifier_state").state == "off"
    assert stue.attributes["dehumidifier_state"] == "off"
    assert hass.states.get("sensor.room_2_dehumidifier_state") is None

    assert hass.states.get("sensor.hjemme_outdoor_temperature").state == "7.5"
    assert hass.states.get("sensor.hjemme_last_heartbeat").state == "2026-09-27T10:00:00+00:00"
    assert hass.states.get("switch.hjemme_standby").state == STATE_OFF
    assert hass.states.get("switch.hjemme_vacation").state == STATE_OFF
    assert hass.states.get("datetime.hjemme_vacation_until").state == STATE_UNKNOWN
    assert hass.states.get("select.stue_thermostat_lock").state == "unlocked"


async def test_no_deprecated_apis(hass, setup_integration, caplog):
    messages = [r.getMessage() for r in caplog.get_records("setup") + caplog.records]
    assert not [m for m in messages if "deprecated" in m or "will stop working" in m]
    # Home Assistant warns about these only once, when the class is first loaded.
    old = {"_attr_temperature_unit", "temperature_unit", "current_temperature", "target_temperature"}
    assert old.isdisjoint(vars(WavinRoomClimate))


def _device(hass, entry, identifier):
    registry = dr.async_get(hass)
    return next(
        d for d in dr.async_entries_for_config_entry(registry, entry.entry_id)
        if (DOMAIN, identifier) in d.identifiers
    )


async def test_devices(hass, setup_integration):
    controller = _device(hass, setup_integration, DEVICE_NAME)
    assert controller.name == "Hjemme"
    assert controller.serial_number == "123456789"
    assert controller.sw_version == "18.3.1"
    room = _device(hass, setup_integration, f"{DEVICE_NAME}_room_11")
    assert room.name == "Stue"
    assert room.via_device_id == controller.id
    entity = er.async_get(hass).async_get("climate.stue")
    assert entity.unique_id == f"{DEVICE_NAME}_room_11_climate"
    assert entity.device_id == room.id


async def _call(hass, domain, service, data):
    await hass.services.async_call(domain, service, data, blocking=True)


async def test_set_temperature(hass, aioclient_mock, setup_integration):
    await _call(hass, CLIMATE, "set_temperature", {ATTR_ENTITY_ID: "climate.room_2", ATTR_TEMPERATURE: 22.5})
    assert sent_configs(aioclient_mock)[-1] == {"rooms": [{"id": 12, "setpointTemperature": 22.5}]}
    call = [c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/SendDeviceConfig")][-1]
    assert call[2]["device_name"] == DEVICE_NAME
    assert call[2]["config"]["timestamp"].endswith("Z")
    # Shown straight away, without waiting for the cloud to catch up.
    assert hass.states.get("climate.room_2").attributes["temperature"] == 22.5
    assert hass.states.get("climate.room_2").attributes[ATTR_PRESET_MODE] is None


async def test_set_preset(hass, aioclient_mock, setup_integration):
    await _call(hass, CLIMATE, "set_preset_mode", {ATTR_ENTITY_ID: "climate.stue", ATTR_PRESET_MODE: "extra_comfort"})
    assert sent_configs(aioclient_mock)[-1] == {"rooms": [{"id": 11, "setpointTemperature": 23.0}]}
    assert hass.states.get("climate.stue").attributes[ATTR_PRESET_MODE] == "extra_comfort"


async def test_vacation_preset_requires_vacation_mode(hass, setup_integration):
    with pytest.raises(ServiceValidationError):
        await _call(hass, CLIMATE, "set_preset_mode", {ATTR_ENTITY_ID: "climate.stue", ATTR_PRESET_MODE: "vacation"})


async def test_vacation_switch_turns_on_first_time(hass, aioclient_mock, setup_integration):
    """Upstream issue #45: vacation switch had to be pressed twice."""
    await _call(hass, "switch", "turn_on", {ATTR_ENTITY_ID: "switch.hjemme_vacation"})
    assert sent_configs(aioclient_mock)[-1] == {"vacationSettings": {"vacationMode": "VACATION_MODE_ON"}}
    assert hass.states.get("switch.hjemme_vacation").state == STATE_ON

    await _call(hass, CLIMATE, "set_preset_mode", {ATTR_ENTITY_ID: "climate.stue", ATTR_PRESET_MODE: "vacation"})
    assert sent_configs(aioclient_mock)[-1] == {"rooms": [{"id": 11, "vacationMode": "VACATION_MODE_ON"}]}
    assert hass.states.get("climate.stue").attributes[ATTR_PRESET_MODE] == "vacation"

    # A manual setpoint takes the room out of vacation.
    await _call(hass, CLIMATE, "set_temperature", {ATTR_ENTITY_ID: "climate.stue", ATTR_TEMPERATURE: 20})
    assert sent_configs(aioclient_mock)[-1] == {
        "rooms": [{"id": 11, "setpointTemperature": 20.0, "vacationMode": "VACATION_MODE_OFF"}]
    }


async def test_standby_blocks_setpoints(hass, aioclient_mock, setup_integration):
    await _call(hass, "switch", "turn_on", {ATTR_ENTITY_ID: "switch.hjemme_standby"})
    assert sent_configs(aioclient_mock)[-1] == {"standbyMode": "STANDBY_MODE_ON"}
    assert hass.states.get("climate.stue").attributes[ATTR_HVAC_ACTION] == HVACAction.OFF
    with pytest.raises(ServiceValidationError):
        await _call(hass, CLIMATE, "set_temperature", {ATTR_ENTITY_ID: "climate.stue", ATTR_TEMPERATURE: 20})


async def test_cooling_mode(hass, aioclient_mock, setup_integration):
    await _call(hass, CLIMATE, "set_hvac_mode", {ATTR_ENTITY_ID: "climate.stue", "hvac_mode": HVACMode.COOL})
    assert sent_configs(aioclient_mock)[-1] == {"hcMode": "HC_MODE_COOLING"}
    state = hass.states.get("climate.stue")
    assert state.state == HVACMode.COOL
    # Cooling presets are 3 degrees lower in the fixture; 21.5 no longer matches one.
    assert state.attributes[ATTR_PRESET_MODE] is None
    await _call(hass, CLIMATE, "set_preset_mode", {ATTR_ENTITY_ID: "climate.stue", ATTR_PRESET_MODE: "eco"})
    assert sent_configs(aioclient_mock)[-1] == {"rooms": [{"id": 11, "setpointTemperature": 15.0}]}


async def test_heating_only_controller(hass, aioclient_mock, config_entry):
    mock_cloud(aioclient_mock, get_device=device(availableHcModes=["HC_MODE_HEATING"]))
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("climate.stue").attributes["hvac_modes"] == [HVACMode.HEAT]
    with pytest.raises(ServiceValidationError):
        await _call(hass, CLIMATE, "set_hvac_mode", {ATTR_ENTITY_ID: "climate.stue", "hvac_mode": HVACMode.COOL})


async def test_vacation_until(hass, aioclient_mock, setup_integration):
    await _call(hass, "datetime", "set_value", {ATTR_ENTITY_ID: "datetime.hjemme_vacation_until", "datetime": "2026-10-05 12:00:00"})
    # HA test time zone is US/Pacific: 12:00 PDT = 19:00 UTC.
    assert sent_configs(aioclient_mock)[-1] == {"vacationSettings": {"vacationModeUntil": "2026-10-05T19:00:00Z"}}
    assert hass.states.get("datetime.hjemme_vacation_until").state == "2026-10-05T19:00:00+00:00"


async def test_lock_mode(hass, aioclient_mock, setup_integration):
    await _call(hass, "select", "select_option", {ATTR_ENTITY_ID: "select.stue_thermostat_lock", "option": "locked"})
    assert sent_configs(aioclient_mock)[-1] == {"rooms": [{"id": 11, "lockMode": "LOCK_MODE_LOCKED"}]}
    assert hass.states.get("select.stue_thermostat_lock").state == "locked"


async def test_write_error_is_reported(hass, aioclient_mock, setup_integration):
    aioclient_mock._mocks = [m for m in aioclient_mock._mocks if not str(m._url).endswith("/SendDeviceConfig")]
    aioclient_mock.post(f"{DEVICE_SERVICE}/SendDeviceConfig", status=500, text="nope")
    with pytest.raises(HomeAssistantError):
        await _call(hass, "switch", "turn_on", {ATTR_ENTITY_ID: "switch.hjemme_standby"})
    assert hass.states.get("switch.hjemme_standby").state == STATE_OFF


async def test_poll_updates_and_room_removal(hass, aioclient_mock, setup_integration, freezer: FrozenDateTimeFactory):
    updated = device(standbyMode="STANDBY_MODE_ON")
    updated["lastConfig"]["sentio"]["rooms"][0]["airTemperature"] = 22.0
    del updated["lastConfig"]["sentio"]["rooms"][1]
    mock_cloud(aioclient_mock, get_device=updated)
    freezer.tick(UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("switch.hjemme_standby").state == STATE_ON
    assert hass.states.get("sensor.stue_temperature").state == "22.0"
    assert hass.states.get("climate.room_2").state == "unavailable"


async def test_cloud_down_marks_unavailable(hass, aioclient_mock, setup_integration, freezer):
    aioclient_mock._mocks = [m for m in aioclient_mock._mocks if not str(m._url).endswith("/GetDevice")]
    aioclient_mock.post(f"{DEVICE_SERVICE}/GetDevice", status=503, text="unavailable")
    freezer.tick(UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("climate.stue").state == "unavailable"


async def test_auth_failure_starts_reauth(hass, aioclient_mock, setup_integration, freezer):
    mock_cloud(aioclient_mock, login_status=400)
    aioclient_mock._mocks = [m for m in aioclient_mock._mocks if not str(m._url).endswith("/GetDevice")]
    aioclient_mock.post(f"{DEVICE_SERVICE}/GetDevice", status=401, json={"code": "unauthenticated"})
    freezer.tick(UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_setup_retries_when_cloud_down(hass, aioclient_mock, config_entry):
    mock_cloud(aioclient_mock, login_status=503)
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload(hass, setup_integration):
    assert await hass.config_entries.async_unload(setup_integration.entry_id)
    assert setup_integration.state is ConfigEntryState.NOT_LOADED


async def test_diagnostics_redacts(hass, setup_integration):
    diag = await async_get_config_entry_diagnostics(hass, setup_integration)
    assert diag["entry"]["password"] == "**REDACTED**"
    assert diag["entry"]["email"] == "**REDACTED**"
    assert diag["device"]["serialNumber"] == "**REDACTED**"
    assert diag["device"]["lastConfig"]["sentio"]["rooms"][0]["airTemperature"] == 21.3
    # Nothing that identifies the home, wherever in the payload it appears.
    dump = json.dumps(diag, ensure_ascii=False)
    for private in (
        DEVICE_NAME, "Hjemme", "Stue", "Testvej", "12.345678", "98.765432", "test-place-id",
        "user@example.com", "123456789", "ABCDEF",
    ):
        assert private not in dump
    # Still useful for support.
    room = diag["device"]["lastConfig"]["sentio"]["rooms"][0]
    assert room["title"] == "Room 1"
    assert room["availableMetrics"][0]["metricType"] == "METRIC_TYPE_HUMIDITY_PERCENTAGE"
