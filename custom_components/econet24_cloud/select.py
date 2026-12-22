"""Mode selects."""
from __future__ import annotations

from functools import partial

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Econet24ConfigEntry
from .const import SELECTS, SelectKey
from .coordinator import Econet24Coordinator
from .entity import SettingEntity, add_when_ready, present_key


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    add_when_ready(coord, async_add_entities, [
        (partial(_ready, coord, s), partial(ModeSelect, coord, s)) for s in SELECTS])


def _ready(coord: Econet24Coordinator, spec: SelectKey) -> bool:
    return present_key(coord, [spec.key]) is not None


class ModeSelect(SettingEntity, SelectEntity):
    def __init__(self, coord: Econet24Coordinator, spec: SelectKey) -> None:
        super().__init__(coord, spec.tkey, spec.key)
        self.spec = spec
        self._attr_options = list(spec.options.values())

    @property
    def current_option(self) -> str | None:
        return self.spec.options.get(self.setting)

    async def async_select_option(self, option: str) -> None:
        raw = {label: r for r, label in self.spec.options.items()}.get(option)
        if raw is None:
            raise ServiceValidationError(f"Unknown option {option}")
        await self.async_write(raw, option)
