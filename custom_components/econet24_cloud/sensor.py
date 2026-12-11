"""Sensors: controller values plus derived energy, COP, cycling and the curve recommendation."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfPower, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Econet24ConfigEntry, catalog
from .const import SENSORS, SensorKey
from .coordinator import Derived, Econet24Coordinator
from .entity import Econet24Entity


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    pro = coord.data["pro"]
    if coord.generic:
        async_add_entities(GenericSensor(coord, catalog.describe(coord.catalog, key))
                           for key, value in pro.items() if catalog.wanted(key, value))
        return
    entities: list[SensorEntity] = [RawSensor(coord, s) for s in SENSORS if s.key in pro]
    entities += [DerivedSensor(coord, d) for d in DERIVED if all(k in pro for k in d.needs)]
    entities += [CurveSensor(coord), LastWriteSensor(coord)]
    async_add_entities(entities)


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


# Units econet24 uses -> (device class, state class). Others get no device class.
GENERIC_UNITS: dict[str, tuple[SensorDeviceClass | None, SensorStateClass | None]] = {
    UnitOfTemperature.CELSIUS: (SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT),
    "K": (None, SensorStateClass.MEASUREMENT),
    "%": (None, SensorStateClass.MEASUREMENT),
    "kW": (SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    "W": (SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    "kWh": (SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    "bar": (SensorDeviceClass.PRESSURE, SensorStateClass.MEASUREMENT),
    "Pa": (SensorDeviceClass.PRESSURE, SensorStateClass.MEASUREMENT),
    "Hz": (SensorDeviceClass.FREQUENCY, SensorStateClass.MEASUREMENT),
    "A": (SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT),
    "V": (SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
    "rpm": (None, SensorStateClass.MEASUREMENT),
}


class GenericSensor(Econet24Entity, SensorEntity):
    """A live value from a model without a hand-made map, named by econet24's own definitions.

    Values econet24 does not name are created disabled, under their raw key.
    """

    def __init__(self, coord: Econet24Coordinator, param: catalog.Param) -> None:
        super().__init__(coord, None)
        self.param = param
        self._attr_unique_id = f"{coord.uid}_p_{param.key}"
        self._attr_name = param.name or f"Parameter {param.key}"
        self._attr_entity_registry_enabled_default = param.name is not None
        self._attr_extra_state_attributes = {"econet24_key": param.key}
        if param.kind == "radio" and param.labels:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = list(dict.fromkeys(param.labels.values()))
        elif param.kind == "string":
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        else:
            self._attr_native_unit_of_measurement = param.unit
            self._attr_device_class, self._attr_state_class = GENERIC_UNITS.get(
                param.unit, (None, SensorStateClass.MEASUREMENT))

    @property
    def native_value(self) -> Any:
        v = self.pro.get(self.param.key)
        if v is None:
            return None
        if self._attr_device_class == SensorDeviceClass.ENUM:
            return self.param.labels.get(v)
        if self.param.kind == "string" or not isinstance(v, (int, float)):
            return str(v)[:255]
        div = self.coordinator.scales.get(self.param.key) or self.param.divisor
        return catalog.scaled(v, div)
