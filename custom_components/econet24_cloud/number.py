"""Temperature and hysteresis settings."""
from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Econet24ConfigEntry
from .const import NUMBERS, NumberKey
from .coordinator import Econet24Coordinator
from .entity import Econet24Entity


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    prw = coord.data["prw"]
    seen: set[str] = set()
    entities = []
    for n in NUMBERS:
        # Alternative keys share a tkey (curve per circuit type); keep the first present.
        if n.key in prw and n.tkey not in seen:
            seen.add(n.tkey)
            entities.append(SettingNumber(coord, n))
    async_add_entities(entities)


class SettingNumber(Econet24Entity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, coord: Econet24Coordinator, spec: NumberKey) -> None:
        super().__init__(coord, spec.tkey)
        self.spec = spec
        self._attr_native_min_value = spec.min
        self._attr_native_max_value = spec.max
        self._attr_native_step = spec.step
        self._attr_native_unit_of_measurement = (
            UnitOfTemperature.CELSIUS if spec.unit == "°C" else spec.unit)
        # hysteresis and shift are temperature differences, not temperatures
        if spec.unit == "°C" and not any(w in spec.tkey for w in ("hysteresis", "shift")):
            self._attr_device_class = NumberDeviceClass.TEMPERATURE

    @property
    def native_value(self) -> float | None:
        v = self.setting(self.spec.key)
        return None if not isinstance(v, (int, float)) else round(v / self.spec.divisor, 2)

    async def async_set_native_value(self, value: float) -> None:
        raw = int(round(value * self.spec.divisor))
        self.coordinator.queue_write(self.spec.key, raw, f"{self.spec.tkey} = {value:g}")
