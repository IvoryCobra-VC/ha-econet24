"""Base entity."""
from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, SERVICE_KEYS
from .coordinator import Econet24Coordinator


class Econet24Entity(CoordinatorEntity[Econet24Coordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: Econet24Coordinator, tkey: str) -> None:
        super().__init__(coordinator)
        self._attr_translation_key = tkey
        self._attr_unique_id = f"{coordinator.uid}_{tkey}"
        dev = coordinator.device
        soft = dev.get("soft") or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.uid)},
            name="Heat pump",
            manufacturer="Plum (econet24)",
            model=dev.get("type"),
            sw_version=soft.get("panel"),
            hw_version=soft.get("module"),
            configuration_url=f"https://www.econet24.com/view/device/{coordinator.uid}",
        )

    @property
    def pro(self) -> dict:
        return (self.coordinator.data or {}).get("pro", {})

    @property
    def prw(self) -> dict:
        return (self.coordinator.data or {}).get("prw", {})


class SettingEntity(Econet24Entity):
    """A controller setting. The controller only gives a value to settings that apply right
    now (e.g. fixed flow temperature or heating curve, not both); the rest are unavailable."""

    def __init__(self, coordinator: Econet24Coordinator, tkey: str, *keys: str) -> None:
        super().__init__(coordinator, tkey)
        self._keys = keys
        if SERVICE_KEYS.issuperset(keys):
            self._attr_entity_category = EntityCategory.CONFIG

    @property
    def key(self) -> str | None:
        """The first of this entity's keys that has a value now."""
        return present_key(self.coordinator, self._keys)

    @property
    def available(self) -> bool:
        return super().available and self.key is not None

    @property
    def setting(self):
        """Current setting, preferring a value that is being written."""
        key = self.key
        if key in self.coordinator.optimistic:
            return self.coordinator.optimistic[key]
        return setting_value(self.coordinator, key) if key else None

    def key_to_write(self) -> str:
        if (key := self.key) is None:
            raise ServiceValidationError("The heat pump does not use this setting in its current mode")
        return key

    async def async_write(self, value, label: str) -> None:
        await self.coordinator.async_write_setting(
            self.key_to_write(), value, f"{self._attr_translation_key} = {label}")


def present_key(coordinator: Econet24Coordinator, keys: Iterable[str]) -> str | None:
    return next((k for k in keys if setting_value(coordinator, k) is not None), None)


def setting_value(coordinator: Econet24Coordinator, key: str):
    data = coordinator.data
    return (data["svc"] if key in SERVICE_KEYS else data["prw"]).get(key)


def setting_ready(coordinator: Econet24Coordinator, keys: Iterable[str], requires: str | None = None) -> bool:
    return (present_key(coordinator, keys) is not None
            and (requires is None or present_key(coordinator, [requires]) is not None))


@callback
def add_when_ready(
    coordinator: Econet24Coordinator, async_add_entities: AddEntitiesCallback,
    candidates: Iterable[tuple[Callable[[], bool], Callable[[], Entity]]],
) -> None:
    """Add each entity as soon as the controller reports a value for it, now or later."""
    waiting = list(candidates)

    @callback
    def check() -> None:
        ready = [c for c in waiting if c[0]()]
        if ready:
            waiting[:] = [c for c in waiting if c not in ready]
            async_add_entities([build() for _, build in ready])

    check()
    coordinator.config_entry.async_on_unload(coordinator.async_add_listener(check))
