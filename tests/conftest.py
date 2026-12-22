"""Shared fixtures. Nothing here talks to econet24.com."""
from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.econet24_cloud.api import Econet24Error
from custom_components.econet24_cloud.const import CONF_DEVICE_TYPE, CONF_DEVICE_UID, DOMAIN

UID = "TESTUID000001"
# 40 Hz, 2.0 kW in, 20 L/min, flow 40 / return 35 °C
PRO = {"9": 40, "56": 20, "5D": 200, "C8": 400, "C2": 350, "2": 0}


class FakeClient:
    """Stands in for Econet24Client; set .error to make polls fail."""

    def __init__(self) -> None:
        self.pro = dict(PRO)
        self.prw = {"E": 1}
        self.error: Exception | None = None
        self.svc: dict = {}  # installer settings, shown only with a good token
        self.svc_limits: dict = {}
        self.service_password = "4321"
        self.token = 0
        self.logins = 0

    async def service_login(self, uid, password):
        self.logins += 1
        if password != self.service_password:
            raise Econet24Error("econet24 did not accept the service password")
        self.token += 1
        return ("1", f"token{self.token}")

    async def params(self, uid, service=None):
        if self.error:
            raise self.error
        p = {"pro": dict(self.pro), "prw": dict(self.prw)}
        if service == ("1", f"token{self.token}"):
            p["s"] = {"p": {"rw": dict(self.svc)}, "l": {"rw": dict(self.svc_limits)}, "d": []}
        return p


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components from this repo."""


@pytest.fixture
def client():
    return FakeClient()


@pytest.fixture
def entry(hass):
    e = MockConfigEntry(domain=DOMAIN, unique_id=UID, data={
        "username": "user@example.com", "password": "secret",
        CONF_DEVICE_UID: UID, CONF_DEVICE_TYPE: "ecoMAX360i"})
    e.add_to_hass(hass)
    return e


@pytest.fixture
async def setup(hass, entry, client, monkeypatch):
    """The whole integration running on the fake client, with short write delays."""
    from unittest.mock import AsyncMock, Mock

    import custom_components.econet24_cloud as integration
    from custom_components.econet24_cloud import coordinator

    client.devices = AsyncMock(return_value=[{"uid": UID, "type": "ecoMAX360i"}])
    client.write = AsyncMock()
    monkeypatch.setattr(integration, "Econet24Client", lambda *a: client)
    monkeypatch.setattr(integration, "add_extra_js_url", Mock())
    monkeypatch.setattr(coordinator, "WRITE_DEBOUNCE", 0.01)
    monkeypatch.setattr(coordinator, "WRITE_SETTLE", 0.05)
    hass.http = Mock(async_register_static_paths=AsyncMock())
    for dep in ("frontend", "http", "recorder"):
        hass.config.components.add(dep)

    async def start():
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry.runtime_data

    yield start
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
