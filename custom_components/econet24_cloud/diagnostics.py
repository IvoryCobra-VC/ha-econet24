"""Diagnostics: raw parameter dump (for mapping other models), credentials and IDs redacted."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from . import Econet24ConfigEntry
from .const import CONF_DEVICE_UID, CONF_SERVICE_PASSWORD

REDACT = {CONF_USERNAME, CONF_PASSWORD, CONF_DEVICE_UID, CONF_SERVICE_PASSWORD, "uid", "location", "name", "link"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: Econet24ConfigEntry) -> dict[str, Any]:
    coord = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), REDACT),
        "options": async_redact_data(dict(entry.options), REDACT),
        "device": async_redact_data(coord.device, REDACT),
        "pro": coord.data.get("pro"),
        "prw": coord.data.get("prw"),
        "svc": coord.data.get("svc"),
        "svc_limits": coord.data.get("svc_limits"),
        "derived": coord.derived.as_store(),
        "curve": coord.curve,
    }
