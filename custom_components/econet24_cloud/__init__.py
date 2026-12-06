"""econet24 Cloud: Plum ecoMAX360i heat pumps (e.g. Grant Aerona 290) via econet24.com."""
from __future__ import annotations

from datetime import timedelta
import logging
from pathlib import Path

import aiohttp

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.event import async_call_later, async_track_time_change
from homeassistant.helpers.typing import ConfigType

from . import recommender
from .api import Econet24AuthError, Econet24Client, Econet24Error
from .const import CARD_URL, CONF_DEVICE_UID, DOMAIN, VERSION
from .coordinator import Econet24Coordinator

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.NUMBER, Platform.SELECT,
             Platform.SENSOR, Platform.TEXT]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type Econet24ConfigEntry = ConfigEntry[Econet24Coordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve and auto-load the dashboard card."""
    await hass.http.async_register_static_paths([
        StaticPathConfig(CARD_URL, str(Path(__file__).parent / "www" / "heat-pump-card.js"), False)
    ])
    add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: Econet24ConfigEntry) -> bool:
    session = async_create_clientsession(hass, cookie_jar=aiohttp.CookieJar())
    client = Econet24Client(session, entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    uid = entry.data[CONF_DEVICE_UID]
    try:
        devices = await client.devices()
    except Econet24AuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except Econet24Error as err:
        raise ConfigEntryNotReady(str(err)) from err
    device = next((d for d in devices if d.get("uid") == uid), None)
    if device is None:
        raise ConfigEntryNotReady(f"device {uid[-6:]} is not on this econet24 account")

    coordinator = Econet24Coordinator(hass, entry, client, device)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))

    async def _run_recommender(_now=None) -> None:
        try:
            coordinator.curve = await recommender.async_run(hass, entry)
        except Exception:  # noqa: BLE001 - a failed analysis must never break polling
            _LOGGER.exception("Weather curve recommender failed")
            return
        coordinator.async_update_listeners()

    entry.async_on_unload(async_track_time_change(hass, _run_recommender, hour=6, minute=15, second=0))
    entry.async_on_unload(async_call_later(hass, timedelta(minutes=2), _run_recommender))
    return True


async def _async_reload(hass: HomeAssistant, entry: Econet24ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: Econet24ConfigEntry) -> bool:
    await entry.runtime_data.async_save()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
