"""Data update coordinators for the Joulo integration."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import JouloApiClient, JouloApiError, JouloAuthError
from .const import DOMAIN, FIRST_ERE_YEAR, SESSIONS_POLL_LIMIT
from .grid_import import async_get_grid_import

_LOGGER = logging.getLogger(__name__)


class JouloChargersCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Polls GET /chargers and indexes the result by charger id."""

    def __init__(
        self, hass: HomeAssistant, client: JouloApiClient, update_interval: timedelta
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_chargers",
            update_interval=update_interval,
        )
        self._client = client

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        try:
            chargers = await self._client.async_get_chargers()
        except JouloAuthError as err:
            raise ConfigEntryAuthFailed(f"Authentication error: {err}") from err
        except JouloApiError as err:
            raise UpdateFailed(f"Error fetching chargers: {err}") from err

        return {charger["id"]: charger for charger in chargers}


class JouloEnergyCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls GET /energy for lifetime + monthly totals."""

    def __init__(
        self, hass: HomeAssistant, client: JouloApiClient, update_interval: timedelta
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_energy",
            update_interval=update_interval,
        )
        self._client = client

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self._client.async_get_energy()
        except JouloAuthError as err:
            raise ConfigEntryAuthFailed(f"Authentication error: {err}") from err
        except JouloApiError as err:
            raise UpdateFailed(f"Error fetching energy statistics: {err}") from err


class JouloErePositionCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls GET /ere-position for the account's ERE reserve/sell/forecast position."""

    def __init__(
        self, hass: HomeAssistant, client: JouloApiClient, update_interval: timedelta
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_ere_position",
            update_interval=update_interval,
        )
        self._client = client

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self._client.async_get_ere_position()
        except JouloAuthError as err:
            raise ConfigEntryAuthFailed(f"Authentication error: {err}") from err
        except JouloApiError as err:
            raise UpdateFailed(f"Error fetching ERE position: {err}") from err


class JouloSessionsCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls GET /sessions and indexes it per charger.

    Sessions come back newest-first, so the first entry seen for a given
    charger_id is that charger's latest session (active or completed); the
    first one with a non-null estimated_euro is its latest *finished* one
    (Joulo only fills in estimated_euro/ere_credits once a session ends).
    """

    def __init__(
        self, hass: HomeAssistant, client: JouloApiClient, update_interval: timedelta
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_sessions",
            update_interval=update_interval,
        )
        self._client = client

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            result = await self._client.async_get_sessions(limit=SESSIONS_POLL_LIMIT)
        except JouloAuthError as err:
            raise ConfigEntryAuthFailed(f"Authentication error: {err}") from err
        except JouloApiError as err:
            raise UpdateFailed(f"Error fetching sessions: {err}") from err

        by_charger: dict[str, dict[str, Any]] = {}
        latest_completed_by_charger: dict[str, dict[str, Any]] = {}
        for session in result.get("sessions", []):
            charger_id = session.get("charger_id")
            if charger_id is None:
                continue
            if charger_id not in by_charger:
                by_charger[charger_id] = session
            if (
                charger_id not in latest_completed_by_charger
                and session.get("estimated_euro") is not None
            ):
                latest_completed_by_charger[charger_id] = session

        return {
            "by_charger": by_charger,
            "latest_completed_by_charger": latest_completed_by_charger,
            "estimate_basis": result.get("estimate_basis", {}),
        }


class JouloSelectedYearCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the ERE position and monthly energy of one selectable year.

    Feeds only the "ERE selected year" entities. Every other entity keeps its
    own coordinator and keeps showing the current year, whatever is selected
    here. A failure here must therefore never block setup or start a reauth
    flow: the other coordinators already do that when the token is rejected.

    `data` always belongs to `data["year"]`, and the selected year only changes
    once the data of the new year is in, so the year shown and the figures next
    to it can't get out of step.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        client: JouloApiClient,
        ere_position_coordinator: JouloErePositionCoordinator,
        update_interval: timedelta,
        grid_import_sensor: str | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_selected_year",
            update_interval=update_interval,
        )
        self._client = client
        self._ere_position_coordinator = ere_position_coordinator
        self._grid_import_sensor = grid_import_sensor
        self._select_lock = asyncio.Lock()
        self._known_current_year = self.current_year
        # None follows the current year, also across New Year.
        self._selected_year: int | None = None

    @property
    def current_year(self) -> int:
        """Return the year Joulo itself treats as the current one."""
        data = self._ere_position_coordinator.data or {}
        return data.get("compliance_year") or dt_util.now().year

    @property
    def years(self) -> list[int]:
        """Return every year that can be selected, oldest first."""
        return list(range(FIRST_ERE_YEAR, self.current_year + 1))

    @property
    def year(self) -> int:
        """Return the selected year."""
        return self._selected_year or self.current_year

    async def async_select_year(self, year: int) -> None:
        """Fetch a year and switch to it; on an error the old year stays selected."""
        async with self._select_lock:
            data = await self._async_fetch(year)
            self._selected_year = None if year == self.current_year else year
            self.async_set_updated_data(data)

    @callback
    def async_handle_ere_position_update(self) -> None:
        """Go (back) to the current year once Joulo has moved on to a new one."""
        if self.current_year == self._known_current_year:
            return
        self._known_current_year = self.current_year
        self._selected_year = None
        self.hass.async_create_task(self.async_request_refresh())

    async def _async_update_data(self) -> dict[str, Any]:
        year = self.year
        try:
            data = await self._async_fetch(year)
        except JouloApiError as err:
            raise UpdateFailed(f"Error fetching ERE year {year}: {err}") from err
        if year != self.year and self.data:
            # Another year was selected while this poll was under way.
            return self.data
        return data

    async def _async_fetch(self, year: int) -> dict[str, Any]:
        # Don't ask for months that are still to come.
        last_month = dt_util.now().month if year == dt_util.now().year else 12
        position, energy = await asyncio.gather(
            self._client.async_get_ere_position(year=year),
            self._client.async_get_energy(
                from_month=f"{year}-01", to_month=f"{year}-{last_month:02d}"
            ),
        )
        if position.get("compliance_year") not in (None, year):
            raise JouloApiError(
                f"Asked for {year}, got {position.get('compliance_year')}"
            )

        months = sorted(
            (
                {
                    "month": month["month"][:7],
                    "kwh": month.get("kwh") or 0,
                    "ere_credits": month.get("ere_credits") or 0,
                }
                for month in energy.get("months") or []
                if str(month.get("month", "")).startswith(f"{year}-")
            ),
            key=lambda month: month["month"],
        )
        return {
            "year": year,
            "position": position,
            "months": months,
            "grid_import": await self._async_fetch_grid_import(year),
        }

    async def _async_fetch_grid_import(self, year: int) -> dict[str, Any] | None:
        """Read the year's grid import; a problem here must not hide Joulo's figures."""
        if self._grid_import_sensor is None:
            return None
        try:
            return await async_get_grid_import(
                self.hass, self._grid_import_sensor, year
            )
        except Exception:
            _LOGGER.warning(
                "Could not read the %s statistics of %s",
                year,
                self._grid_import_sensor,
                exc_info=True,
            )
            return None
