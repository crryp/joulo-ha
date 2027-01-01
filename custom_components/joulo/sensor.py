"""Sensor platform for the Joulo integration."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import JouloConfigEntry
from .const import CONF_GRID_IMPORT_SENSOR, DOMAIN
from .coordinator import JouloChargersCoordinator, JouloSessionsCoordinator
from .entity import (
    JouloAccountEntity,
    JouloChargerEntity,
    JouloChargerSessionEntity,
    JouloErePositionEntity,
    JouloSelectedYearEntity,
)

EUR_PER_ERE = "EUR/ERE"


@dataclass(frozen=True, kw_only=True)
class JouloChargerSensorDescription(SensorEntityDescription):
    """Describes a Joulo per-charger sensor."""

    value_fn: Callable[[dict[str, Any]], Any]


@dataclass(frozen=True, kw_only=True)
class JouloAccountSensorDescription(SensorEntityDescription):
    """Describes a Joulo account-wide sensor."""

    value_fn: Callable[[dict[str, Any]], Any]


@dataclass(frozen=True, kw_only=True)
class JouloErePositionSensorDescription(SensorEntityDescription):
    """Describes a Joulo ERE position sensor."""

    value_fn: Callable[[dict[str, Any]], Any]
    extra_attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


@dataclass(frozen=True, kw_only=True)
class JouloSelectedYearSensorDescription(SensorEntityDescription):
    """Describes a sensor that follows the selected ERE year."""

    value_fn: Callable[[dict[str, Any]], Any]
    extra_attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


CHARGER_SENSORS: tuple[JouloChargerSensorDescription, ...] = (
    JouloChargerSensorDescription(
        key="status",
        translation_key="status",
        value_fn=lambda charger: charger.get("status"),
    ),
    JouloChargerSensorDescription(
        key="session_energy",
        translation_key="session_energy",
        device_class=SensorDeviceClass.ENERGY,
        # HA disallows state_class=measurement for device_class=energy. total_increasing
        # is the documented pattern for this exact case: a value that only increases
        # within a session and is allowed to reset to 0 when a new session starts.
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda charger: (charger.get("current_session") or {}).get("kwh_so_far"),
    ),
    JouloChargerSensorDescription(
        key="active_tag_id",
        translation_key="active_tag_id",
        icon="mdi:credit-card-wireless-outline",
        # RFID/TAG id of the active session, e.g. to identify the vehicle/driver
        # behind a charge. None (unknown) when no session is active.
        value_fn=lambda charger: (charger.get("current_session") or {}).get("id_tag")
        or None,
    ),
    JouloChargerSensorDescription(
        key="meter_reading",
        translation_key="meter_reading",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        entity_registry_enabled_default=False,
        value_fn=lambda charger: charger.get("latest_meter_wh"),
    ),
)

# Lifetime totals, but not total_increasing: they drop when Joulo voids a session,
# and Home Assistant takes a large drop in a total_increasing sensor for a meter
# reset, which would count everything before it twice in long-term statistics.
ACCOUNT_SENSORS: tuple[JouloAccountSensorDescription, ...] = (
    JouloAccountSensorDescription(
        key="total_energy",
        translation_key="total_energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda energy: energy.get("total_kwh"),
    ),
    JouloAccountSensorDescription(
        key="total_ere_credits",
        translation_key="total_ere_credits",
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="credits",
        value_fn=lambda energy: energy.get("total_ere_credits"),
    ),
    JouloAccountSensorDescription(
        key="total_sessions",
        translation_key="total_sessions",
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="sessions",
        value_fn=lambda energy: energy.get("total_sessions"),
    ),
)

def _current_quarter(pos: dict[str, Any]) -> dict[str, Any]:
    """Return the in-progress quarter (final == False), or the most recent one."""
    quarters = pos.get("quarters") or []
    for quarter in quarters:
        if not quarter.get("final"):
            return quarter
    return quarters[-1] if quarters else {}


ERE_POSITION_SENSORS: tuple[JouloErePositionSensorDescription, ...] = (
    JouloErePositionSensorDescription(
        key="ere_compliance_year",
        translation_key="ere_compliance_year",
        entity_category=EntityCategory.DIAGNOSTIC,
        # /ere-position defaults to the current calendar year and every other
        # ere_* sensor is scoped to it. Exposed so it's unambiguous which
        # year the rest of the figures apply to, especially right at the
        # New Year boundary.
        value_fn=lambda pos: pos.get("compliance_year"),
    ),
    JouloErePositionSensorDescription(
        key="ere_paid",
        translation_key="ere_paid",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="EUR",
        value_fn=lambda pos: (pos.get("paid") or {}).get("net_eur"),
    ),
    JouloErePositionSensorDescription(
        key="ere_payable",
        translation_key="ere_payable",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="EUR",
        value_fn=lambda pos: (pos.get("payable") or {}).get("net_eur"),
    ),
    JouloErePositionSensorDescription(
        key="ere_reserved",
        translation_key="ere_reserved",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="EUR",
        value_fn=lambda pos: (pos.get("reserved") or {}).get("net_eur"),
    ),
    JouloErePositionSensorDescription(
        key="ere_unsold_forecast",
        translation_key="ere_unsold_forecast",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="EUR",
        value_fn=lambda pos: (pos.get("unsold") or {}).get("forecast_net_eur"),
    ),
    JouloErePositionSensorDescription(
        key="ere_unsold_future_forecast",
        translation_key="ere_unsold_future_forecast",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="EUR",
        value_fn=lambda pos: (pos.get("unsold") or {}).get("future_forecast_net_eur"),
    ),
    JouloErePositionSensorDescription(
        key="ere_unsold_ytd_forecast",
        translation_key="ere_unsold_ytd_forecast",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="EUR",
        value_fn=lambda pos: (pos.get("unsold") or {}).get("ytd_forecast_net_eur"),
    ),
    JouloErePositionSensorDescription(
        key="ere_unsold_ytd_ere",
        translation_key="ere_unsold_ytd_ere",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="credits",
        value_fn=lambda pos: (pos.get("unsold") or {}).get("ytd_ere"),
    ),
    JouloErePositionSensorDescription(
        key="ere_pending_forecast",
        translation_key="ere_pending_forecast",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="EUR",
        value_fn=lambda pos: pos.get("pending_forecast_net_eur"),
    ),
    JouloErePositionSensorDescription(
        key="ere_pending_ere",
        translation_key="ere_pending_ere",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="credits",
        value_fn=lambda pos: pos.get("pending_ere"),
    ),
    JouloErePositionSensorDescription(
        key="ere_ytd_expected",
        translation_key="ere_ytd_expected",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="EUR",
        value_fn=lambda pos: pos.get("ytd_expected_eur"),
    ),
    JouloErePositionSensorDescription(
        key="ere_total_expected",
        translation_key="ere_total_expected",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="EUR",
        value_fn=lambda pos: pos.get("total_expected_eur"),
    ),
    JouloErePositionSensorDescription(
        key="ere_indicative_price",
        translation_key="ere_indicative_price",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=EUR_PER_ERE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda pos: pos.get("indicative_price_per_ere"),
        extra_attrs_fn=lambda pos: {"quarters": pos.get("quarters")},
    ),
    JouloErePositionSensorDescription(
        key="ere_realized_avg_price",
        translation_key="ere_realized_avg_price",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=EUR_PER_ERE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda pos: pos.get("realized_avg_price"),
    ),
    JouloErePositionSensorDescription(
        key="ere_paid_price_per_ere",
        translation_key="ere_paid_price_per_ere",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=EUR_PER_ERE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda pos: (pos.get("paid") or {}).get("price_per_ere"),
    ),
    JouloErePositionSensorDescription(
        key="ere_fee_pct",
        translation_key="ere_fee_pct",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="%",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda pos: pos.get("effective_fee_pct"),
    ),
    JouloErePositionSensorDescription(
        key="ere_allocatable",
        translation_key="ere_allocatable",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="credits",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda pos: pos.get("allocatable_ere"),
    ),
    JouloErePositionSensorDescription(
        key="ere_forecast_confidence",
        translation_key="ere_forecast_confidence",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda pos: pos.get("forecast_confidence"),
    ),
    JouloErePositionSensorDescription(
        key="ere_forecast_history",
        translation_key="ere_forecast_history",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.DAYS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda pos: pos.get("forecast_history_days"),
    ),
    JouloErePositionSensorDescription(
        key="ere_current_quarter",
        translation_key="ere_current_quarter",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda pos: _current_quarter(pos).get("quarter"),
    ),
    JouloErePositionSensorDescription(
        key="ere_current_quarter_price_per_ere",
        translation_key="ere_current_quarter_price_per_ere",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=EUR_PER_ERE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda pos: _current_quarter(pos).get("price_per_ere"),
    ),
    JouloErePositionSensorDescription(
        key="ere_current_quarter_sold_ere",
        translation_key="ere_current_quarter_sold_ere",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="credits",
        value_fn=lambda pos: _current_quarter(pos).get("sold_ere"),
    ),
    JouloErePositionSensorDescription(
        key="ere_current_quarter_unsold_ere",
        translation_key="ere_current_quarter_unsold_ere",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="credits",
        value_fn=lambda pos: _current_quarter(pos).get("unsold_ere"),
    ),
    JouloErePositionSensorDescription(
        key="ere_current_quarter_realized",
        translation_key="ere_current_quarter_realized",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="EUR",
        value_fn=lambda pos: _current_quarter(pos).get("realized_net_eur"),
        extra_attrs_fn=lambda pos: {
            "net_eur_by_status": _current_quarter(pos).get("net_eur_by_status")
        },
    ),
)


def _sum_months(data: dict[str, Any], key: str) -> float:
    """Add up one figure over all months of the selected year."""
    return round(sum(month[key] for month in data["months"]), 2)


# These follow the "ERE year" select, so they jump whenever someone browses to
# another year. That's why none of them has a state_class: long-term statistics
# of a value that switches between years would be meaningless. The ERE_POSITION_SENSORS
# above are the ones to use for statistics and automations.
SELECTED_YEAR_SENSORS: tuple[JouloSelectedYearSensorDescription, ...] = (
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_paid",
        translation_key="ere_selected_year_paid",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda data: (data["position"].get("paid") or {}).get("net_eur"),
    ),
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_payable",
        translation_key="ere_selected_year_payable",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda data: (data["position"].get("payable") or {}).get("net_eur"),
    ),
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_reserved",
        translation_key="ere_selected_year_reserved",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda data: (data["position"].get("reserved") or {}).get("net_eur"),
    ),
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_unsold",
        translation_key="ere_selected_year_unsold",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda data: (data["position"].get("unsold") or {}).get(
            "ytd_forecast_net_eur"
        ),
    ),
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_pending",
        translation_key="ere_selected_year_pending",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda data: data["position"].get("pending_forecast_net_eur"),
    ),
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_expected",
        translation_key="ere_selected_year_expected",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        value_fn=lambda data: data["position"].get("ytd_expected_eur"),
    ),
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_avg_price",
        translation_key="ere_selected_year_avg_price",
        native_unit_of_measurement=EUR_PER_ERE,
        value_fn=lambda data: data["position"].get("realized_avg_price"),
    ),
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_fee_pct",
        translation_key="ere_selected_year_fee_pct",
        native_unit_of_measurement="%",
        value_fn=lambda data: data["position"].get("effective_fee_pct"),
    ),
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_energy",
        translation_key="ere_selected_year_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda data: _sum_months(data, "kwh"),
    ),
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_credits",
        translation_key="ere_selected_year_credits",
        native_unit_of_measurement="credits",
        value_fn=lambda data: _sum_months(data, "ere_credits"),
        extra_attrs_fn=lambda data: {"year": data["year"], "months": data["months"]},
    ),
)


def _grid_import(data: dict[str, Any]) -> float | None:
    """Return the selected year's grid import: the most kWh ERE can be claimed for."""
    return (data["grid_import"] or {}).get("kwh")


def _claimable_left(data: dict[str, Any]) -> float | None:
    """Return how many kWh still fit; below zero once more was charged than imported."""
    if (grid_import := _grid_import(data)) is None:
        return None
    return round(grid_import - _sum_months(data, "kwh"), 2)


# Only added when the user picked a P1 sensor in the options.
GRID_IMPORT_SENSORS: tuple[JouloSelectedYearSensorDescription, ...] = (
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_grid_import",
        translation_key="ere_selected_year_grid_import",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=_grid_import,
        extra_attrs_fn=lambda data: {
            "year": data["year"],
            "measured_since": (data["grid_import"] or {}).get("measured_since"),
        },
    ),
    JouloSelectedYearSensorDescription(
        key="ere_selected_year_claimable_left",
        translation_key="ere_selected_year_claimable_left",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=_claimable_left,
        extra_attrs_fn=lambda data: {"year": data["year"]},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JouloConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Joulo sensors from a config entry."""
    runtime_data = entry.runtime_data
    chargers_coordinator = runtime_data.chargers_coordinator
    energy_coordinator = runtime_data.energy_coordinator
    ere_position_coordinator = runtime_data.ere_position_coordinator
    sessions_coordinator = runtime_data.sessions_coordinator

    entities: list[SensorEntity] = [
        JouloAccountSensor(energy_coordinator, entry, description)
        for description in ACCOUNT_SENSORS
    ] + [
        JouloErePositionSensor(ere_position_coordinator, entry, description)
        for description in ERE_POSITION_SENSORS
    ] + [
        JouloSelectedYearSensor(
            runtime_data.selected_year_coordinator, entry, description
        )
        for description in SELECTED_YEAR_SENSORS
    ]

    if entry.options.get(CONF_GRID_IMPORT_SENSOR):
        entities += [
            JouloSelectedYearSensor(
                runtime_data.selected_year_coordinator, entry, description
            )
            for description in GRID_IMPORT_SENSORS
        ]
    else:
        # Don't leave them behind as unavailable after the P1 sensor was cleared.
        registry = er.async_get(hass)
        for description in GRID_IMPORT_SENSORS:
            if entity_id := registry.async_get_entity_id(
                SENSOR_DOMAIN, DOMAIN, f"{entry.entry_id}_{description.key}"
            ):
                registry.async_remove(entity_id)

    known_charger_ids: set[str] = set()

    def _add_charger_entities(charger_id: str) -> None:
        known_charger_ids.add(charger_id)
        async_add_entities(
            [
                JouloChargerSensor(chargers_coordinator, charger_id, description)
                for description in CHARGER_SENSORS
            ]
            + [
                JouloEstimatedEuroSensor(
                    sessions_coordinator, chargers_coordinator, charger_id
                )
            ]
        )

    for charger_id in chargers_coordinator.data:
        _add_charger_entities(charger_id)

    def _handle_new_chargers() -> None:
        for charger_id in chargers_coordinator.data:
            if charger_id not in known_charger_ids:
                _add_charger_entities(charger_id)

    entry.async_on_unload(chargers_coordinator.async_add_listener(_handle_new_chargers))

    async_add_entities(entities)


class JouloChargerSensor(JouloChargerEntity, SensorEntity):
    """A sensor derived from a single charger's data."""

    entity_description: JouloChargerSensorDescription

    def __init__(
        self,
        coordinator,
        charger_id: str,
        description: JouloChargerSensorDescription,
    ) -> None:
        super().__init__(coordinator, charger_id)
        self.entity_description = description
        self._attr_unique_id = f"{charger_id}_{description.key}"

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.charger)


class JouloEstimatedEuroSensor(JouloChargerSessionEntity, SensorEntity):
    """Estimated ERE payout for the charger's in-progress charging session.

    0 while idle (no session in progress). While charging, Joulo's API
    doesn't compute the real estimated_euro until the session ends (it stays
    null for the session's whole duration, same as `kwh`/`ere_credits` on
    that same /sessions entry) - so until then this derives a live
    approximation instead: the charger's own most recent finished session
    gives an ERE-credits-per-kWh rate (Joulo applies this very consistently
    per charger - it's a regulatory constant, not something that varies
    session to session), applied to the live kwh_so_far from GET /chargers
    and priced using the account's current estimate_basis. `is_estimate` in
    the extra attributes says whether the current state is that live
    approximation or a real, finalized figure.
    """

    _attr_translation_key = "estimated_euro"
    _attr_device_class = SensorDeviceClass.MONETARY
    # Matches the ere_* account sensors: a monetary value that is allowed to
    # reset (a new session starts with no estimate of its own yet).
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "EUR"

    def __init__(
        self,
        coordinator: JouloSessionsCoordinator,
        chargers_coordinator: JouloChargersCoordinator,
        charger_id: str,
    ) -> None:
        super().__init__(coordinator, chargers_coordinator, charger_id)
        self._attr_unique_id = f"{charger_id}_estimated_euro"

    @property
    def _live_estimate(self) -> float | None:
        """Approximate the still-active session's payout from live kWh."""
        live_kwh = self.live_kwh_so_far
        if not live_kwh:
            return None

        reference = self.latest_completed_session
        reference_kwh = reference.get("kwh")
        reference_credits = reference.get("ere_credits")
        if not reference_kwh or reference_credits is None:
            # No finished session yet for this charger to derive a rate from.
            return None

        basis = self.estimate_basis
        price_per_ere = basis.get("price_per_ere")
        fee_pct = basis.get("effective_fee_pct")
        if price_per_ere is None or fee_pct is None:
            return None

        credits_per_kwh = reference_credits / reference_kwh
        estimated_credits = live_kwh * credits_per_kwh
        return round(estimated_credits * price_per_ere * (1 - fee_pct / 100), 2)

    @property
    def _resolved(self) -> tuple[float, bool]:
        """Return (value, is_estimate) for the charger's current state.

        Keyed off the charger's own live is_charging (from the always-fast
        chargers coordinator) rather than this session's own `status`, since
        /sessions can lag a beat behind /chargers after a session just ended.

        - Idle (no session right now): 0.
        - Charging, and Joulo has already finalized this session's estimate:
          that exact figure (edge case - normally only happens once idle).
        - Charging, not finalized yet: this class's own live approximation
          (0 if there's no history yet to derive a rate from).
        """
        charger = self._chargers_coordinator.data.get(self._charger_id, {})
        if not charger.get("is_charging"):
            return 0.0, False

        finalized = self.session.get("estimated_euro")
        if finalized is not None:
            return finalized, False
        return self._live_estimate or 0.0, True

    @property
    def native_value(self) -> Any:
        return self._resolved[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"is_estimate": self._resolved[1]}


class JouloAccountSensor(JouloAccountEntity, SensorEntity):
    """A sensor derived from the account-wide /energy endpoint."""

    entity_description: JouloAccountSensorDescription

    def __init__(
        self,
        coordinator,
        entry: JouloConfigEntry,
        description: JouloAccountSensorDescription,
    ) -> None:
        super().__init__(coordinator, entry)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)


class JouloErePositionSensor(JouloErePositionEntity, SensorEntity):
    """A sensor derived from the account-wide /ere-position endpoint."""

    entity_description: JouloErePositionSensorDescription

    def __init__(
        self,
        coordinator,
        entry: JouloConfigEntry,
        description: JouloErePositionSensorDescription,
    ) -> None:
        super().__init__(coordinator, entry)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.extra_attrs_fn is None:
            return None
        return self.entity_description.extra_attrs_fn(self.coordinator.data)


class JouloSelectedYearSensor(JouloSelectedYearEntity, SensorEntity):
    """A sensor showing one figure of the selected ERE year."""

    entity_description: JouloSelectedYearSensorDescription
    # Only there to draw a chart from; no need to store it with every state.
    _unrecorded_attributes = frozenset({"months"})

    def __init__(
        self,
        coordinator,
        entry: JouloConfigEntry,
        description: JouloSelectedYearSensorDescription,
    ) -> None:
        super().__init__(coordinator, entry)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"

    @property
    def available(self) -> bool:
        return super().available and bool(self.coordinator.data)

    @property
    def native_value(self) -> Any:
        if not self.coordinator.data:
            return None
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.extra_attrs_fn is None or not self.coordinator.data:
            return None
        return self.entity_description.extra_attrs_fn(self.coordinator.data)
