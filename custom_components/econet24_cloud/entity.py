"""Base entity."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import Econet24Coordinator


class Econet24Entity(CoordinatorEntity[Econet24Coordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: Econet24Coordinator, tkey: str | None) -> None:
        super().__init__(coordinator)
        if tkey:
            self._attr_translation_key = tkey
            self._attr_unique_id = f"{coordinator.uid}_{tkey}"
        dev = coordinator.device
        soft = dev.get("soft") or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.uid)},
            name=(dev.get("type") or "econet24 device") if coordinator.generic else "Heat pump",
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

    def setting(self, key: str):
        """Current setting, preferring a value that is being written."""
        if key in self.coordinator.optimistic:
            return self.coordinator.optimistic[key]
        return self.prw.get(key)
