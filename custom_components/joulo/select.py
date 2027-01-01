"""Select platform for the Joulo integration."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import JouloConfigEntry
from .api import JouloApiError
from .const import DOMAIN
from .coordinator import JouloSelectedYearCoordinator
from .entity import JouloSelectedYearEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JouloConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Joulo ERE year select from a config entry."""
    async_add_entities(
        [JouloEreYearSelect(entry.runtime_data.selected_year_coordinator, entry)]
    )


class JouloEreYearSelect(JouloSelectedYearEntity, SelectEntity):
    """Which year the "ERE selected year" sensors show.

    Starts at the current year after every restart and jumps to the new year at
    New Year, so a dashboard never stays behind on an old year unnoticed.
    """

    _attr_translation_key = "ere_year"
    _attr_icon = "mdi:calendar-search"

    def __init__(
        self, coordinator: JouloSelectedYearCoordinator, entry: JouloConfigEntry
    ) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_ere_year"

    @property
    def available(self) -> bool:
        # Stays usable when a year can't be fetched, so another can be picked.
        return True

    @property
    def options(self) -> list[str]:
        return [str(year) for year in self.coordinator.years]

    @property
    def current_option(self) -> str:
        return str(self.coordinator.year)

    async def async_select_option(self, option: str) -> None:
        try:
            await self.coordinator.async_select_year(int(option))
        except JouloApiError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="year_fetch_failed",
                translation_placeholders={"year": option},
            ) from err
