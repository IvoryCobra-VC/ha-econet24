"""Sensors: controller values plus derived energy, COP, cycling and the curve recommendation."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Econet24ConfigEntry
from .const import SENSORS, SensorKey
from .coordinator import Derived, Econet24Coordinator
from .entity import Econet24Entity, add_when_ready, present_key


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    async_add_entities([CurveSensor(coord), LastWriteSensor(coord)])
    add_when_ready(coord, async_add_entities, [
        *((partial(_ready, coord, (s.key,), s.requires), partial(RawSensor, coord, s)) for s in SENSORS),
        *((partial(_ready, coord, d.needs), partial(DerivedSensor, coord, d)) for d in DERIVED)])


def _ready(coord: Econet24Coordinator, keys: tuple[str, ...], requires: str | None = None) -> bool:
    return (all(coord.data["pro"].get(k) is not None for k in keys)
            and (requires is None or present_key(coord, [requires]) is not None))


class RawSensor(Econet24Entity, SensorEntity):
    def __init__(self, coord: Econet24Coordinator, spec: SensorKey) -> None:
        super().__init__(coord, spec.tkey)
        self.spec = spec
        self._attr_native_unit_of_measurement = spec.unit
        self._attr_device_class = SensorDeviceClass(spec.device_class) if spec.device_class else None
        self._attr_state_class = SensorStateClass(spec.state_class) if spec.state_class else None
        if spec.options:
            self._attr_options = list(spec.options.values())
        if spec.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        self._attr_entity_registry_enabled_default = spec.enabled
        if spec.device_class == "temperature" and spec.divisor == 10:
            self._attr_suggested_display_precision = 1

    @property
    def native_value(self) -> Any:
        v = self.pro.get(self.spec.key)
        if v is None:
            return None
        if self.spec.options:
            return self.spec.options.get(v)
        if self.spec.divisor is None or not isinstance(v, (int, float)):
            return str(v)
        return round(v / self.spec.divisor, 4 if self.spec.divisor >= 1000 else 2)


@dataclass(frozen=True)
class DerivedKey:
    tkey: str
    value: Callable[[Derived], Any]
    needs: tuple[str, ...] = ()
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = None
    precision: int | None = None
    icon: str | None = None


def _ratio(a: float, b: float, min_b: float) -> float | None:
    return round(a / b, 2) if b >= min_b else None


DERIVED: tuple[DerivedKey, ...] = (
    DerivedKey("heat_output", lambda d: d.heat_output, ("5D", "9"), UnitOfPower.KILO_WATT,
               SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT, 2),
    DerivedKey("cop_live", lambda d: d.cop_live, ("5D", "9", "56"), None, None,
               SensorStateClass.MEASUREMENT, 1, "mdi:gauge"),
    DerivedKey("electricity_from_power", lambda d: round(d.electricity_total, 3), ("56",),
               UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, 2),
    DerivedKey("heat_delivered", lambda d: round(d.heat_total, 3), ("5D", "9"),
               UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, 2),
    DerivedKey("electricity_today", lambda d: round(d.electricity_today, 3), ("56",),
               UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, None, 2),
    DerivedKey("heat_today", lambda d: round(d.heat_today, 3), ("5D", "9"),
               UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, None, 2),
    DerivedKey("cop_today", lambda d: _ratio(d.heat_today, d.electricity_today, 0.2),
               ("5D", "9", "56"), None, None, SensorStateClass.MEASUREMENT, 2, "mdi:gauge"),
    DerivedKey("scop_measured", lambda d: _ratio(d.heat_total, d.electricity_total, 1.0),
               ("5D", "9", "56"), None, None, SensorStateClass.MEASUREMENT, 2, "mdi:gauge"),
    DerivedKey("compressor_starts_today", lambda d: d.starts_today, ("9",), None, None,
               SensorStateClass.MEASUREMENT, 0, "mdi:counter"),
    DerivedKey("compressor_starts_last_hour", lambda d: len(d.starts), ("9",), None, None,
               SensorStateClass.MEASUREMENT, 0, "mdi:counter"),
    DerivedKey("short_runs_today", lambda d: d.short_runs_today, ("9",), None, None,
               SensorStateClass.MEASUREMENT, 0, "mdi:timer-alert-outline"),
)


class DerivedSensor(Econet24Entity, SensorEntity):
    def __init__(self, coord: Econet24Coordinator, spec: DerivedKey) -> None:
        super().__init__(coord, spec.tkey)
        self.spec = spec
        self._attr_native_unit_of_measurement = spec.unit
        self._attr_device_class = spec.device_class
        self._attr_state_class = spec.state_class
        self._attr_suggested_display_precision = spec.precision
        self._attr_icon = spec.icon

    @property
    def native_value(self) -> Any:
        return self.spec.value(self.coordinator.derived)


class CurveSensor(Econet24Entity, SensorEntity):
    _attr_icon = "mdi:chart-bell-curve-cumulative"

    def __init__(self, coord: Econet24Coordinator) -> None:
        super().__init__(coord, "curve_recommendation")

    @property
    def native_value(self) -> str | None:
        return self.coordinator.curve[0][:255] if self.coordinator.curve else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return self.coordinator.curve[1] if self.coordinator.curve else None


class LastWriteSensor(Econet24Entity, SensorEntity):
    _attr_icon = "mdi:pencil-clock"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coord: Econet24Coordinator) -> None:
        super().__init__(coord, "last_write")

    @property
    def native_value(self) -> str | None:
        return self.coordinator.last_write
