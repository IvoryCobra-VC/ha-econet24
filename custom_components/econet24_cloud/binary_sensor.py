"""Compressor running and boost active."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Econet24ConfigEntry
from .const import COMPRESSOR_ON_HZ, DHW_BOOST_KEY
from .coordinator import Econet24Coordinator
from .entity import Econet24Entity, add_when_ready, present_key


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    add_when_ready(coord, async_add_entities, [
        (lambda: coord.data["pro"].get("9") is not None, lambda: CompressorRunning(coord)),
        (lambda: present_key(coord, [DHW_BOOST_KEY]) is not None, lambda: BoostActive(coord))])


class CompressorRunning(Econet24Entity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coord: Econet24Coordinator) -> None:
        super().__init__(coord, "compressor_running")

    @property
    def is_on(self) -> bool | None:
        hz = self.pro.get("9")
        return None if hz is None else hz > COMPRESSOR_ON_HZ


class BoostActive(Econet24Entity, BinarySensorEntity):
    _attr_icon = "mdi:water-boiler"

    def __init__(self, coord: Econet24Coordinator) -> None:
        super().__init__(coord, "dhw_boost_active")

    @property
    def is_on(self) -> bool | None:
        v = self.prw.get(DHW_BOOST_KEY)
        return None if v is None else v == 0
