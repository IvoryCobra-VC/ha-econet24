"""Hot water boost."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Econet24ConfigEntry
from .const import DHW_BOOST_KEY
from .coordinator import Econet24Coordinator
from .entity import Econet24Entity


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    if DHW_BOOST_KEY in coord.data["prw"]:
        async_add_entities([BoostButton(coord)])


class BoostButton(Econet24Entity, ButtonEntity):
    _attr_icon = "mdi:water-boiler"

    def __init__(self, coord: Econet24Coordinator) -> None:
        super().__init__(coord, "dhw_boost")

    async def async_press(self) -> None:
        await self.coordinator.async_write_now(DHW_BOOST_KEY, 0, "dhw_boost")
