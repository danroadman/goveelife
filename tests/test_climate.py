from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import (
    CONF_API_KEY,
    CONF_DEVICES,
    CONF_PARAMS,
    CONF_SCAN_INTERVAL,
    CONF_TIMEOUT,
    UnitOfTemperature,
)

from custom_components.goveelife.climate import GoveeLifeClimate
from custom_components.goveelife.const import CONF_COORDINATORS, DOMAIN

DEVICE_RESPONSES_DIR = Path(__file__).parent / "fixtures" / "device_responses"


def _load_device_fixture(fixture_file):
    return json.loads((DEVICE_RESPONSES_DIR / fixture_file).read_text())


def _create_climate(device_cfg):
    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    coordinator = MagicMock()
    coordinator.async_request_refresh = AsyncMock()
    hass.data = {
        DOMAIN: {
            entry.entry_id: {
                CONF_DEVICES: [device_cfg],
                CONF_COORDINATORS: {device_cfg["device"]: coordinator},
                CONF_PARAMS: {
                    CONF_API_KEY: "fake-api-key",
                    CONF_SCAN_INTERVAL: 60,
                    CONF_TIMEOUT: 10,
                },
            }
        }
    }
    return GoveeLifeClimate(hass, entry, coordinator, device_cfg, platform="climate")


@pytest.mark.parametrize(
    ("reported_unit", "expected_unit", "expected_min", "expected_max"),
    [
        ("Fahrenheit", UnitOfTemperature.FAHRENHEIT, 104, 212),
        ("Celsius", UnitOfTemperature.CELSIUS, 40, 100),
    ],
)
def test_kettle_bounds_follow_reported_unit(reported_unit, expected_unit, expected_min, expected_max):
    """The H7170 declares its 40-100 range in Celsius; bounds must match the reported unit."""
    device_cfg = _load_device_fixture("h7170_2025-05-31.json")

    with patch("custom_components.goveelife.climate.GoveeAPI_GetCachedStateValue") as cached:
        cached.return_value = {"targetTemperature": 212, "unit": reported_unit}
        climate = _create_climate(device_cfg)

        assert climate.temperature_unit == expected_unit
        assert climate.min_temp == expected_min
        assert climate.max_temp == expected_max


@pytest.mark.parametrize(
    ("cached_state", "expected_unit"),
    [
        # normal case: the unit is read back from the device's cached state
        ({"targetTemperature": 200, "unit": "Fahrenheit"}, "Fahrenheit"),
        # no cached state: fall back to the unit the entity reports, which is
        # itself Celsius in this situation - value and unit stay consistent
        (None, "Celsius"),
    ],
)
async def test_set_temperature_uses_the_instance_the_device_exposes(cached_state, expected_unit):
    """The H7170 exposes only sliderTemperature; setting must not assume targetTemperature."""
    device_cfg = _load_device_fixture("h7170_2025-05-31.json")

    with patch("custom_components.goveelife.climate.GoveeAPI_GetCachedStateValue") as cached:
        cached.return_value = {"targetTemperature": 212, "unit": "Fahrenheit"}
        climate = _create_climate(device_cfg)

        cached.return_value = cached_state
        with patch(
            "custom_components.goveelife.climate.async_GoveeAPI_ControlDevice",
            new=AsyncMock(return_value=True),
        ) as control:
            climate.async_write_ha_state = MagicMock()
            await climate.async_set_temperature(temperature=200)

    sent = control.await_args.args[3]
    assert sent["instance"] == "sliderTemperature"
    assert sent["value"] == {"temperature": 200, "unit": expected_unit}


def test_kettle_exposes_undeclared_keep_warm_mode():
    """The H7170 reports workMode 6 for hold/keep-warm but never declares it in its enum."""
    device_cfg = _load_device_fixture("h7170_2025-05-31.json")

    with patch("custom_components.goveelife.climate.GoveeAPI_GetCachedStateValue") as cached:
        cached.return_value = {"targetTemperature": 212, "unit": "Fahrenheit"}
        climate = _create_climate(device_cfg)

        assert "Keep Warm" in climate.preset_modes
        assert climate._attr_preset_modes_mapping_set["Keep Warm"] == {"workMode": 6, "modeValue": 0}

        # and it resolves back to a name instead of None when the device reports it
        cached.return_value = {"workMode": 6}
        assert climate.preset_mode == "Keep Warm"


def test_kettle_diy_slots_become_individual_presets():
    """DIY declares four selectable modeValue slots; sending modeValue 0 is rejected by the API."""
    device_cfg = _load_device_fixture("h7170_2025-05-31.json")

    with patch("custom_components.goveelife.climate.GoveeAPI_GetCachedStateValue") as cached:
        cached.return_value = {"targetTemperature": 212, "unit": "Fahrenheit"}
        climate = _create_climate(device_cfg)

        assert climate.preset_modes == [
            "DIY 1",
            "DIY 2",
            "DIY 3",
            "DIY 4",
            "Green Tea",
            "Oolong Tea",
            "Coffee",
            "Black Tea/Boil",
            "Keep Warm",
        ]
        for slot in (1, 2, 3, 4):
            assert climate._attr_preset_modes_mapping_set[f"DIY {slot}"] == {"workMode": 1, "modeValue": slot}

        # the non-DIY modes keep their declared defaultValue
        assert climate._attr_preset_modes_mapping_set["Coffee"] == {"workMode": 4, "modeValue": 0}

        # read-back distinguishes slots sharing workMode 1
        cached.return_value = {"workMode": 1, "modeValue": 3}
        assert climate.preset_mode == "DIY 3"
