from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import (
    CONF_API_KEY,
    CONF_DEVICES,
    CONF_PARAMS,
    CONF_SCAN_INTERVAL,
    CONF_STATE,
    CONF_TIMEOUT,
)

from custom_components.goveelife.const import CONF_COORDINATORS, DOMAIN
from custom_components.goveelife.utils import async_GoveeAPI_ControlDevice

DEVICE = "ab:cd:ef:00:11:22:33:44"

REJECTION = {
    "requestId": "test",
    "msg": "Parameter value out of range",
    "code": 400,
    "capability": {
        "type": "devices.capabilities.work_mode",
        "instance": "workMode",
        "state": {"status": "failure", "errorCode": 400, "errorMsg": "Parameter value out of range"},
        "value": {"workMode": 6, "modeValue": 0},
    },
}

ACCEPTANCE = {
    "requestId": "test",
    "msg": "success",
    "code": 200,
    "capability": {
        "type": "devices.capabilities.work_mode",
        "instance": "workMode",
        "state": {"status": "success"},
        "value": {"workMode": 1, "modeValue": 3},
    },
}


def _build_hass():
    hass = MagicMock()
    cached = {
        "type": "devices.capabilities.work_mode",
        "instance": "workMode",
        "state": {"value": {"workMode": 5}},
    }
    hass.data = {
        DOMAIN: {
            "entry": {
                CONF_DEVICES: [],
                CONF_COORDINATORS: {},
                CONF_STATE: {DEVICE: {"capabilities": [cached]}},
                CONF_PARAMS: {
                    CONF_API_KEY: "fake-api-key",
                    CONF_SCAN_INTERVAL: 60,
                    CONF_TIMEOUT: 10,
                },
            }
        }
    }
    return hass


@pytest.mark.parametrize(
    ("reply", "expected_result", "expected_cached_mode"),
    [
        # HTTP 200 carrying an in-body rejection must not be treated as success
        (REJECTION, False, {"workMode": 5}),
        (ACCEPTANCE, True, {"workMode": 1, "modeValue": 3}),
    ],
)
async def test_control_device_honours_in_body_failures(reply, expected_result, expected_cached_mode):
    hass = _build_hass()
    device_cfg = {"sku": "H7170", "device": DEVICE}
    capability = {
        "type": "devices.capabilities.work_mode",
        "instance": "workMode",
        "value": {"workMode": 6, "modeValue": 0},
    }

    with patch(
        "custom_components.goveelife.utils.async_GoveeAPI_POSTRequest",
        new=AsyncMock(return_value=reply),
    ):
        result = await async_GoveeAPI_ControlDevice(hass, "entry", device_cfg, capability)

    assert result is expected_result

    cached = hass.data[DOMAIN]["entry"][CONF_STATE][DEVICE]["capabilities"][0]
    assert cached["state"]["value"] == expected_cached_mode
