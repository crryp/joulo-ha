"""Tests for browsing ERE years: the year select and the sensors that follow it."""
from __future__ import annotations

from collections.abc import Generator
from copy import deepcopy
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.joulo.api import JouloApiClient, JouloApiError, JouloAuthError
from custom_components.joulo.const import CONF_API_TOKEN, DOMAIN

SELECT = "select.joulo_account_ere_year"
PAID = "sensor.joulo_account_ere_selected_year_paid_out"
ENERGY = "sensor.joulo_account_ere_selected_year_energy"
CREDITS = "sensor.joulo_account_ere_selected_year_credits"
CURRENT_PAID = "sensor.joulo_account_ere_paid_out"
CURRENT_YEAR = "sensor.joulo_account_ere_compliance_year"


class FakeJoulo:
    """Stands in for the API: knows several years and can be told to fail."""

    def __init__(self, chargers: dict, sessions: dict, position: dict) -> None:
        self.chargers = chargers["chargers"]
        self.sessions = sessions
        self.position = position
        self.current_year = 2027
        self.paid = {2026: 123.4, 2027: 0, 2028: 0}
        self.year_error: Exception | None = None
        self.energy_calls: list[tuple[str | None, str | None]] = []

    async def get_chargers(self) -> list[dict[str, Any]]:
        return self.chargers

    async def get_sessions(self, **_: Any) -> dict[str, Any]:
        return self.sessions

    async def get_ere_position(self, *, year: int | None = None) -> dict[str, Any]:
        if year is not None and self.year_error:
            raise self.year_error
        position = deepcopy(self.position)
        position["compliance_year"] = year or self.current_year
        position["paid"]["net_eur"] = self.paid[position["compliance_year"]]
        return position

    async def get_energy(
        self, *, from_month: str | None = None, to_month: str | None = None
    ) -> dict[str, Any]:
        self.energy_calls.append((from_month, to_month))
        return {
            "total_kwh": 300.0,
            "total_ere_credits": 100.0,
            "total_sessions": 20,
            # Newest first, like the API. Includes a month outside the period to
            # make sure years are never mixed up.
            "months": [
                {"month": "2027-01-01", "kwh": 10.5, "ere_credits": 4.0},
                {"month": "2026-12-01", "kwh": 200.25, "ere_credits": 66.5},
                {"month": "2026-11-01", "kwh": 89.5, "ere_credits": 29.75},
            ],
        }


@pytest.fixture
def joulo(
    mock_chargers_response: dict,
    mock_sessions_response: dict,
    mock_ere_position_response: dict,
) -> Generator[FakeJoulo]:
    """Patch the API client with a FakeJoulo."""
    fake = FakeJoulo(
        mock_chargers_response, mock_sessions_response, mock_ere_position_response
    )
    with (
        patch.object(JouloApiClient, "async_get_chargers", side_effect=fake.get_chargers),
        patch.object(JouloApiClient, "async_get_sessions", side_effect=fake.get_sessions),
        patch.object(JouloApiClient, "async_get_energy", side_effect=fake.get_energy),
        patch.object(
            JouloApiClient, "async_get_ere_position", side_effect=fake.get_ere_position
        ),
    ):
        yield fake


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_API_TOKEN: "test-token"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _select(hass: HomeAssistant, service: str, **data: Any) -> None:
    await hass.services.async_call(
        "select", service, {"entity_id": SELECT, **data}, blocking=True
    )
    await hass.async_block_till_done()


async def _next_poll(hass: HomeAssistant) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=3700))
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_starts_at_current_year(hass: HomeAssistant, joulo: FakeJoulo) -> None:
    await _setup(hass)

    select = hass.states.get(SELECT)
    assert select.state == "2027"
    assert select.attributes["options"] == ["2026", "2027"]
    assert hass.states.get(PAID).state == "0"
    assert hass.states.get(ENERGY).state == "10.5"


async def test_browsing_back_only_changes_selected_year_sensors(
    hass: HomeAssistant, joulo: FakeJoulo
) -> None:
    """The existing current-year sensors must not notice any of this."""
    await _setup(hass)
    new_entities = {SELECT} | {
        state.entity_id
        for state in hass.states.async_all("sensor")
        if "_ere_selected_year_" in state.entity_id
    }
    assert len(new_entities) == 11

    def existing() -> dict[str, tuple[str, dict]]:
        return {
            state.entity_id: (state.state, dict(state.attributes))
            for state in hass.states.async_all()
            if state.entity_id not in new_entities
        }

    before = existing()
    await _select(hass, "select_previous", cycle=False)

    assert hass.states.get(SELECT).state == "2026"
    assert hass.states.get(PAID).state == "123.4"
    assert hass.states.get(ENERGY).state == "289.75"
    credits = hass.states.get(CREDITS)
    assert credits.state == "96.25"
    assert credits.attributes["year"] == 2026
    assert credits.attributes["months"] == [
        {"month": "2026-11", "kwh": 89.5, "ere_credits": 29.75},
        {"month": "2026-12", "kwh": 200.25, "ere_credits": 66.5},
    ]
    assert joulo.energy_calls[-1] == ("2026-01", "2026-12")
    assert existing() == before

    # No earlier year to go to.
    await _select(hass, "select_previous", cycle=False)
    assert hass.states.get(SELECT).state == "2026"

    await _select(hass, "select_next", cycle=False)
    assert hass.states.get(SELECT).state == "2027"
    assert hass.states.get(PAID).state == "0"


async def test_past_year_keeps_being_polled(
    hass: HomeAssistant, joulo: FakeJoulo
) -> None:
    """Joulo still sells and pays out a year's ERE after that year has ended."""
    await _setup(hass)
    await _select(hass, "select_option", option="2026")

    joulo.paid[2026] = 200.0
    await _next_poll(hass)

    assert hass.states.get(SELECT).state == "2026"
    assert hass.states.get(PAID).state == "200.0"


async def test_failed_switch_keeps_the_old_year(
    hass: HomeAssistant, joulo: FakeJoulo
) -> None:
    await _setup(hass)
    joulo.year_error = JouloApiError("boom")

    with pytest.raises(HomeAssistantError):
        await _select(hass, "select_option", option="2026")

    assert hass.states.get(SELECT).state == "2027"
    assert hass.states.get(PAID).state == "0"


@pytest.mark.parametrize("error", [JouloApiError("boom"), JouloAuthError("403")])
async def test_failing_year_data_does_not_affect_the_rest(
    hass: HomeAssistant, joulo: FakeJoulo, error: Exception
) -> None:
    """Setup succeeds, existing sensors work, and no reauth is started."""
    joulo.year_error = error
    entry = await _setup(hass)

    assert entry.state is ConfigEntryState.LOADED
    assert hass.config_entries.flow.async_progress() == []
    assert hass.states.get(PAID).state == "unavailable"
    assert hass.states.get(CURRENT_PAID).state == "0"
    assert hass.states.get(SELECT).state == "2027"

    joulo.year_error = None
    await _next_poll(hass)
    assert hass.states.get(PAID).state == "0"


async def test_new_year_moves_on_to_the_new_year(
    hass: HomeAssistant, joulo: FakeJoulo
) -> None:
    await _setup(hass)
    await _select(hass, "select_option", option="2026")

    joulo.current_year = 2028
    await _next_poll(hass)
    await _next_poll(hass)

    assert hass.states.get(CURRENT_YEAR).state == "2028"
    select = hass.states.get(SELECT)
    assert select.state == "2028"
    assert select.attributes["options"] == ["2026", "2027", "2028"]
    assert hass.states.get(CREDITS).attributes["year"] == 2028


async def test_state_classes(hass: HomeAssistant, joulo: FakeJoulo) -> None:
    """Totals that can drop are `total`; browsing must not end up in statistics."""
    await _setup(hass)

    for key in ("energy", "ere_credits", "sessions"):
        state = hass.states.get(f"sensor.joulo_account_total_{key}")
        assert state.attributes["state_class"] == "total"
    for state in hass.states.async_all("sensor"):
        if "_ere_selected_year_" in state.entity_id:
            assert "state_class" not in state.attributes
