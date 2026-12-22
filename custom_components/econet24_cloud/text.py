"""Hot water schedule as text ('02:00-05:00', same every day)."""
from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import Econet24ConfigEntry
from .const import DHW_SCHEDULE_KEY
from .controls import schedule_to_text, text_to_schedule
from .coordinator import Econet24Coordinator
from .entity import SettingEntity, add_when_ready, present_key

PATTERN = r"^(none|custom|([0-2]\d:[03]0-[0-2]\d:[03]0)(,[0-2]\d:[03]0-[0-2]\d:[03]0)*)$"


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    add_when_ready(coord, async_add_entities, [
        (lambda: present_key(coord, [DHW_SCHEDULE_KEY]) is not None, lambda: ScheduleText(coord))])


class ScheduleText(SettingEntity, TextEntity):
    _attr_pattern = PATTERN
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coord: Econet24Coordinator) -> None:
        super().__init__(coord, "dhw_schedule", DHW_SCHEDULE_KEY)

    @property
    def native_value(self) -> str | None:
        return schedule_to_text(self.setting)

    async def async_set_value(self, value: str) -> None:
        if value.strip().lower() == "custom":
            raise ServiceValidationError("'custom' is display-only; enter times like 02:00-05:00")
        try:
            slots = text_to_schedule(value)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        await self.async_write(slots, value)
