"""Hot water boost."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Econet24ConfigEntry
from .const import DHW_BOOST_KEY
from .coordinator import Econet24Coordinator
from .entity import SettingEntity, add_when_ready, present_key


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    add_when_ready(coord, async_add_entities, [
        (lambda: present_key(coord, [DHW_BOOST_KEY]) is not None, lambda: BoostButton(coord))])


class BoostButton(SettingEntity, ButtonEntity):
    _attr_icon = "mdi:water-boiler"

    def __init__(self, coord: Econet24Coordinator) -> None:
        super().__init__(coord, "dhw_boost", DHW_BOOST_KEY)

    async def async_press(self) -> None:
        await self.coordinator.async_write_now(self.key_to_write(), 0, "dhw_boost")
