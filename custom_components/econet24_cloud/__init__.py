"""econet24 Cloud: Plum ecoMAX360i heat pumps (e.g. Grant Aerona 290) via econet24.com."""
from __future__ import annotations

from datetime import timedelta
import hashlib
import logging
from pathlib import Path

import aiohttp
import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady, ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.event import async_call_later, async_track_time_change
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from . import recommender
from .api import Econet24AuthError, Econet24Client, Econet24Error
from .const import CARD_URL, CONF_DEVICE_UID, CONF_SERVICE_PASSWORD, DOMAIN, SERVICE_TKEYS
from .coordinator import Econet24Coordinator

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.NUMBER, Platform.SELECT,
             Platform.SENSOR, Platform.SWITCH, Platform.TEXT]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type Econet24ConfigEntry = ConfigEntry[Econet24Coordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve and auto-load the dashboard card."""
    card = Path(__file__).parent / "www" / "heat-pump-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(card), False)])
    # Version the URL by the file's content, so browsers and the companion app
    # fetch a new card as soon as it changes, not only on a version bump.
    digest = await hass.async_add_executor_job(lambda: hashlib.sha256(card.read_bytes()).hexdigest()[:10])
    version = (await async_get_integration(hass, DOMAIN)).version
    add_extra_js_url(hass, f"{CARD_URL}?v={version}-{digest}")

    async def set_counters(call: ServiceCall) -> None:
        """Seed the derived counters, e.g. when migrating from an older setup."""
        entries = [e for e in hass.config_entries.async_loaded_entries(DOMAIN)
                   if not call.data.get("config_entry_id") or e.entry_id == call.data["config_entry_id"]]
        if len(entries) != 1:
            raise ServiceValidationError("Give config_entry_id: none or several econet24 heat pumps match")
        coord = entries[0].runtime_data
        coord.derived.set_counters(**{k: v for k, v in call.data.items() if k != "config_entry_id"})
        await coord.async_save()
        coord.async_update_listeners()

    num = vol.All(vol.Coerce(float), vol.Range(min=0))
    hass.services.async_register(DOMAIN, "set_counters", set_counters, schema=vol.Schema({
        vol.Optional("config_entry_id"): cv.string,
        vol.Optional("electricity_total"): num, vol.Optional("heat_total"): num,
        vol.Optional("electricity_today"): num, vol.Optional("heat_today"): num,
        vol.Optional("starts_today"): vol.All(vol.Coerce(int), vol.Range(min=0)),
        vol.Optional("short_runs_today"): vol.All(vol.Coerce(int), vol.Range(min=0)),
    }))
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
    if not entry.options.get(CONF_SERVICE_PASSWORD):
        _remove_service_entities(hass, uid)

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


@callback
def _remove_service_entities(hass: HomeAssistant, uid: str) -> None:
    """Installer settings go away when the service password is removed from the options."""
    reg = er.async_get(hass)
    for platform, tkeys in SERVICE_TKEYS.items():
        for tkey in tkeys:
            if entity_id := reg.async_get_entity_id(platform, DOMAIN, f"{uid}_{tkey}"):
                reg.async_remove(entity_id)


async def _async_reload(hass: HomeAssistant, entry: Econet24ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: Econet24ConfigEntry) -> bool:
    await entry.runtime_data.async_save()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
