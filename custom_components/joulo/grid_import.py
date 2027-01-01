"""Reads a year's grid import from the statistics of the user's own P1 meter."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.recorder import DOMAIN as RECORDER_DOMAIN
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

# How long before New Year a reading may have been for the year to count as
# measured from January 1st. Covers a meter that was offline around that time:
# the statistics then put the missed import in the first hours after it.
_LOOKBACK = timedelta(days=7)


async def async_get_grid_import(
    hass: HomeAssistant, entity_id: str, year: int
) -> dict[str, Any] | None:
    """Return the kWh imported in a year, or None if there are no statistics.

    Uses long-term statistics instead of the meter reading itself: they go back
    further than the integration does, and keep counting when the meter is
    replaced and its reading starts again at zero.

    `measured_since` is the date the figures start when that is after January
    1st, so the real import was higher; otherwise it's None.
    """
    if RECORDER_DOMAIN not in hass.config.components:
        return None

    tz = dt_util.get_default_time_zone()
    start = datetime(year, 1, 1, tzinfo=tz)
    end = datetime(year + 1, 1, 1, tzinfo=tz)

    def _read(since: datetime, until: datetime, period: str) -> list[dict[str, Any]]:
        rows = statistics_during_period(
            hass,
            since,
            until,
            {entity_id},
            period,
            {"energy": UnitOfEnergy.KILO_WATT_HOUR},
            {"change"},
        ).get(entity_id, [])
        # The recorder rounds the end up to a whole day, into the next year.
        return [row for row in rows if row["start"] < until.timestamp()]

    def _read_year() -> tuple[list[dict[str, Any]], bool]:
        days = _read(start, end, "day")
        return days, bool(days and _read(start - _LOOKBACK, start, "hour"))

    days, measured_before = await get_instance(hass).async_add_executor_job(_read_year)
    if not days:
        return None

    first_day = dt_util.as_local(dt_util.utc_from_timestamp(days[0]["start"])).date()
    complete = measured_before or first_day == start.date()
    return {
        "kwh": round(sum(day.get("change") or 0 for day in days), 2),
        "measured_since": None if complete else first_day.isoformat(),
    }
