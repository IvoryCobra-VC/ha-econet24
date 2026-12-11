"""Config flow: econet24 login -> pick the heat pump. Options: poll rate and rooms."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import Econet24AuthError, Econet24Client, Econet24Error
from .const import (
    CONF_DEVICE_TYPE,
    CONF_DEVICE_UID,
    CONF_ROOM_SENSORS,
    CONF_ROOM_TARGET,
    CONF_SCAN_INTERVAL,
    CONF_STOVE_SENSOR,
    DEFAULT_ROOM_TARGET,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
    SUPPORTED_TYPES,
)

LOGIN_SCHEMA = vol.Schema({
    vol.Required(CONF_USERNAME): selector.TextSelector(
        selector.TextSelectorConfig(type=selector.TextSelectorType.EMAIL, autocomplete="username")),
    vol.Required(CONF_PASSWORD): selector.TextSelector(
        selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD,
                                    autocomplete="current-password")),
})


class Econet24ConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._login: dict[str, str] = {}
        self._devices: list[dict[str, Any]] = []
        self._chosen: dict[str, Any] = {}

    async def _fetch_devices(self, user_input: dict[str, str]) -> str | None:
        session = async_create_clientsession(self.hass, cookie_jar=aiohttp.CookieJar())
        client = Econet24Client(session, user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
        try:
            self._devices = await client.devices()
        except Econet24AuthError:
            return "invalid_auth"
        except Econet24Error:
            return "cannot_connect"
        return None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if err := await self._fetch_devices(user_input):
                errors["base"] = err
            else:
                self._login = user_input
                if not self._devices:
                    return self.async_abort(reason="no_devices")
                if len(self._devices) == 1:
                    return await self._choose(self._devices[0])
                return await self.async_step_device()
        return self.async_show_form(step_id="user", data_schema=LOGIN_SCHEMA, errors=errors)

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            dev = next(d for d in self._devices if d["uid"] == user_input[CONF_DEVICE_UID])
            return await self._choose(dev)
        options = [selector.SelectOptionDict(value=d["uid"], label=f"{d.get('type')} …{d['uid'][-6:]}")
                   for d in self._devices]
        return self.async_show_form(step_id="device", data_schema=vol.Schema({
            vol.Required(CONF_DEVICE_UID): selector.SelectSelector(
                selector.SelectSelectorConfig(options=options))}))

    async def _choose(self, dev: dict[str, Any]) -> ConfigFlowResult:
        await self.async_set_unique_id(dev["uid"])
        self._abort_if_unique_id_configured()
        if dev.get("type") in SUPPORTED_TYPES:
            return await self._create(dev)
        self._chosen = dev
        return await self.async_step_generic()

    async def async_step_generic(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Models without a hand-made map: confirm read-only, experimental support."""
        if user_input is not None:
            return await self._create(self._chosen)
        return self.async_show_form(step_id="generic", data_schema=vol.Schema({}),
                                    description_placeholders={"type": str(self._chosen.get("type"))})

    async def _create(self, dev: dict[str, Any]) -> ConfigFlowResult:
        await self.async_set_unique_id(dev["uid"])
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=f"{dev.get('type') or 'econet24 device'} …{dev['uid'][-6:]}",
            data={**self._login, CONF_DEVICE_UID: dev["uid"], CONF_DEVICE_TYPE: dev.get("type")})

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            if err := await self._fetch_devices(user_input):
                errors["base"] = err
            elif not any(d.get("uid") == entry.data[CONF_DEVICE_UID] for d in self._devices):
                errors["base"] = "device_missing"
            else:
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
        return self.async_show_form(
            step_id="reauth_confirm", errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                LOGIN_SCHEMA, {CONF_USERNAME: entry.data[CONF_USERNAME]}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return Econet24OptionsFlow()


class Econet24OptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        temp = selector.EntitySelector(selector.EntitySelectorConfig(
            domain="sensor", device_class="temperature", multiple=True))
        schema = vol.Schema({
            vol.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): selector.NumberSelector(
                selector.NumberSelectorConfig(min=MIN_SCAN_INTERVAL, max=600, step=10,
                                              unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX)),
            vol.Optional(CONF_ROOM_SENSORS, default=[]): temp,
            vol.Optional(CONF_STOVE_SENSOR): selector.EntitySelector(selector.EntitySelectorConfig(
                domain="sensor", device_class="temperature")),
            vol.Required(CONF_ROOM_TARGET, default=DEFAULT_ROOM_TARGET): selector.NumberSelector(
                selector.NumberSelectorConfig(min=14, max=24, step=0.5, unit_of_measurement="°C",
                                              mode=selector.NumberSelectorMode.BOX)),
        })
        return self.async_show_form(
            step_id="init", data_schema=self.add_suggested_values_to_schema(schema, self.config_entry.options))
