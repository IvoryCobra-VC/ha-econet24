"""Mode selects."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Econet24ConfigEntry
from .const import SELECTS, SelectKey
from .coordinator import Econet24Coordinator
from .entity import Econet24Entity


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    async_add_entities(ModeSelect(coord, s) for s in SELECTS if s.key in coord.data["prw"])


class ModeSelect(Econet24Entity, SelectEntity):
    def __init__(self, coord: Econet24Coordinator, spec: SelectKey) -> None:
        super().__init__(coord, spec.tkey)
        self.spec = spec
        self._attr_options = list(spec.options.values())

    @property
    def current_option(self) -> str | None:
        return self.spec.options.get(self.setting(self.spec.key))

    async def async_select_option(self, option: str) -> None:
        raw = {label: r for r, label in self.spec.options.items()}.get(option)
        if raw is None:
            raise ServiceValidationError(f"Unknown option {option}")
        self.coordinator.queue_write(self.spec.key, raw, f"{self.spec.tkey} = {option}")
