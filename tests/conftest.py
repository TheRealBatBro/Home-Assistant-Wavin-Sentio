"""Fixtures: a fake Wavin Sentio cloud served through aioclient_mock.

The device payload follows the field names the Sentio cloud uses (as read by the
wavinsentio library). IDs and names are made up.
"""

import copy

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.wavin_sentio_heating.api import DEVICE_SERVICE, REFRESH_URL, SIGN_IN_URL
from custom_components.wavin_sentio_heating.const import CONF_DEVICE_NAME, DOMAIN

pytest_plugins = ["pytest_homeassistant_custom_component"]

DEVICE_NAME = "devices/test-controller-1"
EMAIL = "user@example.com"
PASSWORD = "secret"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def _presets(eco, comfort, extra):
    return [
        {"type": t, "hcMode": mode, "setpointTemperature": v + (-3 if mode == "HC_MODE_COOLING" else 0)}
        for mode in ("HC_MODE_HEATING", "HC_MODE_COOLING")
        for t, v in (("TYPE_ECO", eco), ("TYPE_COMFORT", comfort), ("TYPE_EXTRA_COMFORT", extra))
    ]


DEVICE = {
    "name": DEVICE_NAME,
    "serialNumber": "123456789",
    "registrationKey": "ABCDEF",
    "firmwareInstalled": "18.3.1",
    "firmwareAvailable": "18.3.1",
    "type": "DEVICE_TYPE_SENTIO",
    "lastHeartbeat": "2026-09-27T10:00:00.123Z",
    "locationData": {
        "location": "Testvej 1, Testby",
        "latitude": 12.345678,
        "longitude": 98.765432,
        "googlePlaceId": "test-place-id",
    },
    "lastConfig": {
        "name": DEVICE_NAME,
        "timestamp": "2026-09-27T10:00:00Z",
        "sentio": {
            "title": "Sentio",
            "titlePersonalized": "Hjemme",
            "standbyMode": "STANDBY_MODE_OFF",
            "hcMode": "HC_MODE_HEATING",
            "availableHcModes": ["HC_MODE_HEATING", "HC_MODE_COOLING"],
            "vacationSettings": {"vacationMode": "VACATION_MODE_OFF", "vacationModeUntil": ""},
            "outdoorTemperatureSensors": [{"id": 1, "outdoorTemperature": 7.5}],
            "rooms": [
                {
                    "id": 11,
                    "title": "Room 1",
                    "titlePersonalized": "Stue",
                    "airTemperature": 21.3,
                    "floorTemperature": 24.1,
                    "humidity": 48,
                    "setpointTemperature": 21.5,
                    "minSetpointTemperature": 6,
                    "maxSetpointTemperature": 30,
                    "vacationMode": "VACATION_MODE_OFF",
                    "lockMode": "LOCK_MODE_UNLOCKED",
                    "temperatureState": "TEMPERATURE_STATE_HEATING",
                    "dehumidifierState": "DEHUMIDIFIER_STATE_OFF",
                    "temperaturePresets": _presets(18, 21.5, 23),
                    "availableMetrics": [
                        {
                            "resourceName": f"{DEVICE_NAME}/room/11",
                            "metricType": "METRIC_TYPE_HUMIDITY_PERCENTAGE",
                        }
                    ],
                },
                {
                    # A thermostat without floor probe or humidity sensor.
                    "id": 12,
                    "title": "Room 2",
                    "titlePersonalized": "",
                    "airTemperature": 19.0,
                    "setpointTemperature": 18,
                    "minSetpointTemperature": 6,
                    "maxSetpointTemperature": 30,
                    "vacationMode": "VACATION_MODE_OFF",
                    "lockMode": "LOCK_MODE_UNLOCKED",
                    "temperatureState": "TEMPERATURE_STATE_IDLE",
                    "temperaturePresets": _presets(18, 21, 23),
                },
            ],
        },
    },
}


def device(**sentio_overrides):
    data = copy.deepcopy(DEVICE)
    data["lastConfig"]["sentio"].update(sentio_overrides)
    return data


def mock_cloud(aioclient_mock, devices=None, get_device=None, login_status=200):
    """Register the cloud endpoints; returns nothing, inspect aioclient_mock.mock_calls."""
    aioclient_mock.clear_requests()
    if login_status == 200:
        aioclient_mock.post(
            SIGN_IN_URL,
            json={"idToken": "id-token", "refreshToken": "refresh-token", "expiresIn": "3600"},
        )
    else:
        aioclient_mock.post(
            SIGN_IN_URL,
            status=login_status,
            json={"error": {"code": login_status, "message": (
                "INVALID_LOGIN_CREDENTIALS" if login_status == 400 else "BACKEND_ERROR"
            )}},
        )
    aioclient_mock.post(
        REFRESH_URL, json={"id_token": "id-token-2", "refresh_token": "r2", "expires_in": "3600"}
    )
    aioclient_mock.post(
        f"{DEVICE_SERVICE}/ListDevices",
        json={"devices": devices if devices is not None else [copy.deepcopy(DEVICE)]},
    )
    aioclient_mock.post(f"{DEVICE_SERVICE}/GetDevice", json=get_device or copy.deepcopy(DEVICE))
    aioclient_mock.post(f"{DEVICE_SERVICE}/SendDeviceConfig", json={})


def sent_configs(aioclient_mock):
    """Bodies of every SendDeviceConfig call, sentio part only."""
    return [
        call[2]["config"]["sentio"]
        for call in aioclient_mock.mock_calls
        if str(call[1]).endswith("/SendDeviceConfig")
    ]


@pytest.fixture
def config_entry():
    return MockConfigEntry(
        domain=DOMAIN,
        title="Hjemme",
        unique_id=DEVICE_NAME,
        data={"email": EMAIL, "password": PASSWORD, CONF_DEVICE_NAME: DEVICE_NAME},
    )


@pytest.fixture
async def setup_integration(hass, aioclient_mock, config_entry):
    mock_cloud(aioclient_mock)
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
