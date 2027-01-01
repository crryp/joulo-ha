"""Tests for the optional P1 sensor: how many kWh ERE can still be claimed for."""
from __future__ import annotations

from datetime import datetime
from unittest.mock import patch

import pytest
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.joulo.const import (
    CONF_API_TOKEN,
    CONF_GRID_IMPORT_SENSOR,
    DOMAIN,
)

from .test_selected_year import (  # noqa: F401
    ENERGY,
    PAID,
    FakeJoulo,
    _next_poll,
    _select,
    joulo,
)

P1 = "sensor.p1_meter_energy_import"
GRID_IMPORT = "sensor.joulo_account_ere_selected_year_grid_import"
LEFT = "sensor.joulo_account_ere_selected_year_claimable_energy_left"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """Same as in conftest, but the recorder has to be there before hass."""
    yield


@pytest.fixture(autouse=True)
async def dutch_time(hass: HomeAssistant) -> None:
    """New Year isn't at midnight UTC, so test with a real time zone."""
    await hass.config.async_set_time_zone("Europe/Amsterdam")


async def _import(
    hass: HomeAssistant,
    readings: list[tuple[datetime, float, float]],
    unit: str = "kWh",
) -> None:
    """Store (local time, meter reading, running total) as hourly statistics."""
    async_import_statistics(
        hass,
        {
            "mean_type": StatisticMeanType.NONE,
            "has_mean": False,
            "has_sum": True,
            "name": None,
            "source": "recorder",
            "statistic_id": P1,
            "unit_class": "energy",
            "unit_of_measurement": unit,
        },
        [
            {
                "start": when.replace(tzinfo=dt_util.get_default_time_zone()),
                "state": state,
                "sum": total,
            }
            for when, state, total in readings
        ],
    )
    await async_wait_recording_done(hass)


async def _setup(hass: HomeAssistant, sensor: str | None = P1) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_TOKEN: "test-token"},
        options={CONF_GRID_IMPORT_SENSOR: sensor} if sensor else {},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


# 2026: 5000 kWh in total, with a new meter in July. 2027: 33 kWh so far.
TWO_YEARS = [
    (datetime(2025, 12, 31, 22), 39000, 1000),
    (datetime(2025, 12, 31, 23), 39001, 1001),
    (datetime(2026, 1, 1, 0), 39003, 1003),
    (datetime(2026, 6, 30, 12), 41000, 3000),
    (datetime(2026, 7, 2, 12), 10, 3010),
    (datetime(2026, 12, 31, 23), 3001, 6001),
    (datetime(2027, 1, 1, 0), 3004, 6004),
    (datetime(2027, 1, 1, 12), 3034, 6034),
]


async def test_follows_the_selected_year(
    hass: HomeAssistant, joulo: FakeJoulo  # noqa: F811
) -> None:
    """Years are split at local midnight and a replaced meter doesn't matter."""
    await _import(hass, TWO_YEARS)
    await _setup(hass)

    assert hass.states.get(GRID_IMPORT).state == "33.0"
    assert hass.states.get(LEFT).state == "22.5"  # 10.5 kWh charged

    await _select(hass, "select_option", option="2026")
    grid_import = hass.states.get(GRID_IMPORT)
    assert grid_import.state == "5000.0"
    assert grid_import.attributes["year"] == 2026
    assert grid_import.attributes["measured_since"] is None
    assert hass.states.get(LEFT).state == "4710.25"  # 289.75 kWh charged
    for entity_id in (GRID_IMPORT, LEFT):
        assert "state_class" not in hass.states.get(entity_id).attributes


async def test_new_import_shows_up_at_the_next_poll(
    hass: HomeAssistant, joulo: FakeJoulo  # noqa: F811
) -> None:
    await _import(hass, TWO_YEARS)
    await _setup(hass)
    await _import(hass, [(datetime(2027, 1, 1, 13), 3044, 6044)])
    await _next_poll(hass)
    assert hass.states.get(GRID_IMPORT).state == "43.0"


async def test_charged_more_than_imported_goes_below_zero(
    hass: HomeAssistant, joulo: FakeJoulo  # noqa: F811
) -> None:
    await _import(hass, [(datetime(2027, 1, 1, 0), 4, 4)])
    await _setup(hass)
    assert hass.states.get(LEFT).state == "-6.5"


async def test_meter_added_during_the_year(
    hass: HomeAssistant, joulo: FakeJoulo  # noqa: F811
) -> None:
    """The maximum is too low then, so it says since when it was measured."""
    await _import(
        hass,
        [(datetime(2026, 9, 5, 10), 35000, 0), (datetime(2026, 9, 5, 11), 35400, 400)],
    )
    await _setup(hass)
    await _select(hass, "select_option", option="2026")
    grid_import = hass.states.get(GRID_IMPORT)
    assert grid_import.state == "400.0"
    assert grid_import.attributes["measured_since"] == "2026-09-05"


async def test_meter_offline_at_new_year_counts_as_complete(
    hass: HomeAssistant, joulo: FakeJoulo  # noqa: F811
) -> None:
    await _import(
        hass,
        [(datetime(2025, 12, 30, 10), 10, 10), (datetime(2026, 1, 2, 10), 30, 30)],
    )
    await _setup(hass)
    await _select(hass, "select_option", option="2026")
    grid_import = hass.states.get(GRID_IMPORT)
    assert grid_import.state == "20.0"
    assert grid_import.attributes["measured_since"] is None


async def test_other_units_are_converted(
    hass: HomeAssistant, joulo: FakeJoulo  # noqa: F811
) -> None:
    await _import(hass, [(datetime(2027, 1, 1, 0), 2, 2)], unit="MWh")
    await _setup(hass)
    assert hass.states.get(GRID_IMPORT).state == "2000.0"


async def test_without_statistics_only_these_sensors_are_unknown(
    hass: HomeAssistant, joulo: FakeJoulo  # noqa: F811
) -> None:
    await _setup(hass)
    assert hass.states.get(GRID_IMPORT).state == "unknown"
    assert hass.states.get(LEFT).state == "unknown"
    assert hass.states.get(ENERGY).state == "10.5"


async def test_statistics_error_does_not_hide_joulos_figures(
    hass: HomeAssistant, joulo: FakeJoulo  # noqa: F811
) -> None:
    with patch(
        "custom_components.joulo.grid_import.statistics_during_period",
        side_effect=RuntimeError("boom"),
    ):
        entry = await _setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(GRID_IMPORT).state == "unknown"
    assert hass.states.get(PAID).state == "0"


async def test_picking_and_clearing_the_sensor(
    hass: HomeAssistant, joulo: FakeJoulo  # noqa: F811
) -> None:
    """Optional: without it nothing is added, and clearing it cleans up."""
    await _import(hass, TWO_YEARS)
    entry = await _setup(hass, sensor=None)
    assert hass.states.get(GRID_IMPORT) is None
    assert hass.states.get(LEFT) is None

    async def submit(options: dict) -> None:
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            flow["flow_id"], options
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()

    await submit({CONF_GRID_IMPORT_SENSOR: P1})
    assert hass.states.get(GRID_IMPORT).state == "33.0"

    await submit({})
    assert CONF_GRID_IMPORT_SENSOR not in entry.options
    assert hass.states.get(GRID_IMPORT) is None
    assert er.async_get(hass).async_get(LEFT) is None


async def test_follows_a_renamed_sensor(
    hass: HomeAssistant, joulo: FakeJoulo  # noqa: F811
) -> None:
    registry = er.async_get(hass)
    p1 = registry.async_get_or_create(
        "sensor", "homewizard", "import", suggested_object_id="p1_meter_energy_import"
    )
    assert p1.entity_id == P1
    entry = await _setup(hass)

    registry.async_update_entity(P1, new_entity_id="sensor.slimme_meter_import")
    await hass.async_block_till_done()
    assert entry.options[CONF_GRID_IMPORT_SENSOR] == "sensor.slimme_meter_import"
    assert entry.state is ConfigEntryState.LOADED
