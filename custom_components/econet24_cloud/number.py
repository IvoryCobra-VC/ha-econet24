"""Temperature and hysteresis settings."""
from __future__ import annotations

from functools import partial

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Econet24ConfigEntry
from .const import NUMBERS, NumberKey
from .coordinator import Econet24Coordinator
from .entity import SettingEntity, add_when_ready, present_key


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    # Alternative keys share a tkey (curve per circuit type) and become one entity.
    groups: dict[str, list[NumberKey]] = {}
    for n in NUMBERS:
        groups.setdefault(n.tkey, []).append(n)
    add_when_ready(coord, async_add_entities, [
        (partial(_ready, coord, specs), partial(SettingNumber, coord, specs))
        for specs in groups.values()])


def _ready(coord: Econet24Coordinator, specs: list[NumberKey]) -> bool:
    return present_key(coord, [s.key for s in specs]) is not None


class SettingNumber(SettingEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, coord: Econet24Coordinator, specs: list[NumberKey]) -> None:
        spec = specs[0]  # alternatives only differ in their key
        super().__init__(coord, spec.tkey, *(s.key for s in specs))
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
        v = self.setting
        return None if not isinstance(v, (int, float)) else round(v / self.spec.divisor, 2)

    async def async_set_native_value(self, value: float) -> None:
        raw = int(round(value * self.spec.divisor))
        await self.async_write(raw, f"{value:g}")
