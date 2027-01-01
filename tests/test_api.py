"""Tests for the cloud client."""

import copy

import aiohttp
import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.wavin_sentio_heating.api import (
    DEVICE_SERVICE,
    SIGN_IN_URL,
    Device,
    Room,
    WavinAuthError,
    WavinConnectionError,
    WavinSentioClient,
    parse_datetime,
)

from .conftest import DEVICE, DEVICE_NAME, EMAIL, PASSWORD, mock_cloud


def _client(hass):
    return WavinSentioClient(async_get_clientsession(hass), EMAIL, PASSWORD)


async def test_login_and_list_devices(hass, aioclient_mock):
    legacy = {"name": "devices/old", "platform": "PLATFORM_LEGACY", "lastConfig": {}}
    mock_cloud(aioclient_mock, devices=[copy.deepcopy(DEVICE), legacy])
    devices = await _client(hass).async_get_devices()
    assert [d.name for d in devices] == [DEVICE_NAME]
    login = aioclient_mock.mock_calls[0]
    assert login[2]["email"] == EMAIL and login[2]["returnSecureToken"] is True
    listing = aioclient_mock.mock_calls[1]
    assert listing[3]["Authorization"] == "Bearer id-token"


async def test_wrong_password(hass, aioclient_mock):
    mock_cloud(aioclient_mock, login_status=400)
    with pytest.raises(WavinAuthError):
        await _client(hass).async_login()


async def test_login_server_error_is_not_auth(hass, aioclient_mock):
    aioclient_mock.post(SIGN_IN_URL, status=503, text="unavailable")
    with pytest.raises(WavinConnectionError):
        await _client(hass).async_login()


async def test_login_network_error(hass, aioclient_mock):
    aioclient_mock.post(SIGN_IN_URL, exc=aiohttp.ClientError("boom"))
    with pytest.raises(WavinConnectionError):
        await _client(hass).async_login()


async def test_rejected_token_signs_in_again(hass, aioclient_mock):
    mock_cloud(aioclient_mock)
    client = _client(hass)
    await client.async_login()
    aioclient_mock.clear_requests()
    mock_cloud(aioclient_mock)
    # First GetDevice answers 401, the retry after a fresh sign-in succeeds.
    calls = {"n": 0}

    async def get_device(method, url, data):
        from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

        calls["n"] += 1
        status = 401 if calls["n"] == 1 else 200
        return AiohttpClientMockResponse(method, url, status=status, json=copy.deepcopy(DEVICE))

    aioclient_mock._mocks = [m for m in aioclient_mock._mocks if not str(m._url).endswith("/GetDevice")]
    aioclient_mock.post(f"{DEVICE_SERVICE}/GetDevice", side_effect=get_device)
    device = await client.async_get_device(DEVICE_NAME)
    assert device.title == "Hjemme"
    assert calls["n"] == 2
    assert any(str(c[1]).startswith(SIGN_IN_URL.split("?")[0]) for c in aioclient_mock.mock_calls)


async def test_token_refresh_when_expired(hass, aioclient_mock):
    mock_cloud(aioclient_mock)
    client = _client(hass)
    await client.async_get_device(DEVICE_NAME)
    client._expires = 0  # simulate an expired ID token
    await client.async_get_device(DEVICE_NAME)
    urls = [str(c[1]) for c in aioclient_mock.mock_calls]
    assert any("securetoken.googleapis.com" in u for u in urls)
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == "Bearer id-token-2"


async def test_http_error(hass, aioclient_mock):
    mock_cloud(aioclient_mock)
    aioclient_mock._mocks = [m for m in aioclient_mock._mocks if not str(m._url).endswith("/GetDevice")]
    aioclient_mock.post(f"{DEVICE_SERVICE}/GetDevice", status=500, text="oops")
    with pytest.raises(WavinConnectionError):
        await _client(hass).async_get_device(DEVICE_NAME)


def test_device_parsing_tolerates_missing_fields():
    device = Device({"name": "devices/x", "lastConfig": {"sentio": {"rooms": [{"id": 1}]}}})
    assert device.title == "Wavin Sentio"
    assert device.vacation_until is None
    assert device.outdoor_sensors == {}
    room = device.rooms[1]
    assert room.name == "Room 1"
    assert room.setpoint is None and room.presets == []


def test_presets_keep_decimals():
    device = Device(copy.deepcopy(DEVICE))
    assert {p.setpoint for p in device.rooms[11].presets} >= {21.5, 18.5}


def test_parse_datetime():
    assert parse_datetime("") is None
    assert parse_datetime("2026-10-01T12:00:00Z").utcoffset().total_seconds() == 0
    assert parse_datetime("2026-10-01T12:00:00").tzinfo is not None
    assert parse_datetime("garbage") is None


def test_optimistic_patch_merges_rooms():
    device = Device(copy.deepcopy(DEVICE))
    patched = device.with_config({"rooms": [{"id": 12, "setpointTemperature": 22.0}]})
    assert patched.rooms[12].setpoint == 22.0
    assert patched.rooms[11].setpoint == 21.5
    assert device.rooms[12].setpoint == 18  # original untouched
    patched = device.with_config({"vacationSettings": {"vacationMode": "VACATION_MODE_ON"}})
    assert patched.vacation_mode == "VACATION_MODE_ON"
    assert patched.sentio["vacationSettings"]["vacationModeUntil"] == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("DEHUMIDIFIER_STATE_OFF", "off"),
        ("DEHUMIDIFIER_STATE_IDLE", "idle"),
        ("SOMETHING_NEW", "something_new"),
        ("DEHUMIDIFIER_STATE_UNSPECIFIED", None),
        ("", None),
        (None, None),
    ],
)
def test_dehumidifier_state(raw, expected):
    assert Room(1, "Room 1", {"dehumidifierState": raw}).dehumidifier_state == expected
