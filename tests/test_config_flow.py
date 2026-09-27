"""Config flow tests."""

import copy

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.wavin_sentio_heating.const import CONF_DEVICE_NAME, DOMAIN

from .conftest import DEVICE, DEVICE_NAME, EMAIL, PASSWORD, mock_cloud

USER = {"email": f" {EMAIL} ", "password": PASSWORD}


async def _start(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def test_single_controller(hass, aioclient_mock):
    mock_cloud(aioclient_mock)
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Hjemme"
    assert result["data"] == {"email": EMAIL, "password": PASSWORD, CONF_DEVICE_NAME: DEVICE_NAME}
    assert result["result"].unique_id == DEVICE_NAME


async def test_pick_controller(hass, aioclient_mock):
    second = copy.deepcopy(DEVICE)
    second["name"] = "devices/second"
    second["lastConfig"]["sentio"]["titlePersonalized"] = "Sommerhus"
    mock_cloud(aioclient_mock, devices=[copy.deepcopy(DEVICE), second])
    result = await hass.config_entries.flow.async_configure((await _start(hass))["flow_id"], USER)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "device"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_DEVICE_NAME: "devices/second"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Sommerhus"


async def test_errors(hass, aioclient_mock):
    mock_cloud(aioclient_mock, login_status=400)
    flow = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], USER)
    assert result["errors"] == {"base": "invalid_auth"}

    mock_cloud(aioclient_mock, login_status=503)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], USER)
    assert result["errors"] == {"base": "cannot_connect"}


async def test_no_devices(hass, aioclient_mock):
    mock_cloud(aioclient_mock, devices=[])
    result = await hass.config_entries.flow.async_configure((await _start(hass))["flow_id"], USER)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_devices"


async def test_already_configured(hass, aioclient_mock, config_entry):
    config_entry.add_to_hass(hass)
    mock_cloud(aioclient_mock)
    result = await hass.config_entries.flow.async_configure((await _start(hass))["flow_id"], USER)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(hass, aioclient_mock, setup_integration):
    entry = setup_integration
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    mock_cloud(aioclient_mock, login_status=400)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": EMAIL, "password": "wrong"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    mock_cloud(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": EMAIL, "password": "new-password"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["password"] == "new-password"


async def test_reauth_other_account(hass, aioclient_mock, setup_integration):
    result = await setup_integration.start_reauth_flow(hass)
    other = copy.deepcopy(DEVICE)
    other["name"] = "devices/someone-else"
    mock_cloud(aioclient_mock, devices=[other])
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "other@example.com", "password": "x"}
    )
    assert result["errors"] == {"base": "device_missing"}
