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
    async_add_entities(SettingNumber(coord, n) for n in NUMBERS if n.key in coord.data["prw"])


class SettingNumber(Econet24Entity, NumberEntity):
    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, coord: Econet24Coordinator, spec: NumberKey) -> None:
        super().__init__(coord, spec.tkey)
        self.spec = spec
        self._attr_native_min_value = spec.min
        self._attr_native_max_value = spec.max
        self._attr_native_step = spec.step
        # hysteresis is a temperature difference, not a temperature
        if "hysteresis" not in spec.tkey:
            self._attr_device_class = NumberDeviceClass.TEMPERATURE

    @property
    def native_value(self) -> float | None:
        v = self.setting(self.spec.key)
        return None if not isinstance(v, (int, float)) else round(v / self.spec.divisor, 2)

    async def async_set_native_value(self, value: float) -> None:
        raw = int(round(value * self.spec.divisor))
        self.coordinator.queue_write(self.spec.key, raw, f"{self.spec.tkey} = {value:g}")
