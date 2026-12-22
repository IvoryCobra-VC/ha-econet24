"""Yes/no installer settings (only with a service password)."""
from __future__ import annotations

from functools import partial
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Econet24ConfigEntry
from .const import SWITCHES, SwitchKey
from .coordinator import Econet24Coordinator
from .entity import SettingEntity, add_when_ready, setting_ready

YES, NO = 0, 1


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    add_when_ready(coord, async_add_entities, [
        (partial(setting_ready, coord, [s.key], s.requires), partial(SettingSwitch, coord, s))
        for s in SWITCHES])


class SettingSwitch(SettingEntity, SwitchEntity):
    def __init__(self, coord: Econet24Coordinator, spec: SwitchKey) -> None:
        super().__init__(coord, spec.tkey, spec.key)

    @property
    def is_on(self) -> bool | None:
        return {YES: True, NO: False}.get(self.setting)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.async_write(YES, "yes")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.async_write(NO, "no")
