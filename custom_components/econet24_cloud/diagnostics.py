"""Diagnostics: raw parameter dump (for mapping other models), credentials and IDs redacted."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from . import Econet24ConfigEntry
from .const import CONF_DEVICE_UID

REDACT = {CONF_USERNAME, CONF_PASSWORD, CONF_DEVICE_UID, "uid", "location", "name", "link"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: Econet24ConfigEntry) -> dict[str, Any]:
    coord = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), REDACT),
        "options": dict(entry.options),
        "device": async_redact_data(coord.device, REDACT),
        "pro": coord.data.get("pro"),
        "prw": coord.data.get("prw"),
        "derived": coord.derived.as_store(),
        "curve": coord.curve,
        "generic": coord.generic,
        "scales": coord.scales,
        "catalog": {k: [p.name, p.unit, p.kind, p.divisor, p.labels]
                    for k, p in coord.catalog.items()},
    }
