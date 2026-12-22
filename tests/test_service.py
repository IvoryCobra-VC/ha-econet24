"""Installer settings behind the service password."""
from __future__ import annotations

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.econet24_cloud import coordinator
from custom_components.econet24_cloud.api import Econet24Error
from custom_components.econet24_cloud.const import (
    CONF_ROOM_TARGET, CONF_SCAN_INTERVAL, CONF_SERVICE_PASSWORD, SERVICE_KEYS)
from custom_components.econet24_cloud.diagnostics import async_get_config_entry_diagnostics

from .conftest import UID
from .test_controls import set_number, state

SVC = {"96": 1, "9F": 1, "76": 5, "77": 2, "9E": 15, "71": 19, "72": 17, "8E": 0, "A6": 0, "AB": 2,
       "73": 0, "7B": 1, "7C": 1}
OPTS = {CONF_SCAN_INTERVAL: 60, CONF_ROOM_TARGET: 18.0}


@pytest.fixture
def service(hass, entry, client):
    client.svc = dict(SVC)
    client.svc_limits = {"71": [17, 30, None, None], "72": [0, 18, None, None], "9E": [0, 100, None, None]}
    hass.config_entries.async_update_entry(entry, options={**OPTS, CONF_SERVICE_PASSWORD: "4321"})


async def test_nothing_without_a_password(hass, client, setup):
    client.svc = dict(SVC)
    await setup()
    assert state(hass, "select", "circuit1_regulation") is None
    assert client.logins == 0


async def test_values_and_limits(hass, client, service, setup):
    await setup()
    assert state(hass, "select", "circuit1_regulation").state == "weather"
    assert state(hass, "switch", "circuit1_pump_blockade").state == "off"
    assert state(hass, "switch", "heating_off_during_dhw").state == "on"
    assert state(hass, "number", "circuit1_room_correction").state == "1.5"
    assert state(hass, "number", "circuit1_room_correction").attributes["max"] == 10
    assert state(hass, "number", "winter_start_temp").attributes["max"] == 18  # the controller's own
    # no circuit 2 on this system, even though the controller reports values for it
    assert state(hass, "select", "circuit2_regulation") is None
    assert client.logins == 1


def test_risky_settings_stay_out():
    """Hydraulic scheme, heat pump lock, defrost, reboot, DHW support, screed drying, heaters."""
    assert not SERVICE_KEYS & {"73", "75", "7B", "7C", "8D", "D9", "DA", "DD", "E3", "E4", "10E"}


async def test_circuit2(hass, client, service, setup):
    client.prw["1C"] = 0
    await setup()
    assert state(hass, "select", "circuit2_regulation").state == "fixed"
    assert state(hass, "number", "circuit2_night_flow_reduction").state == "2.0"


async def test_writes_carry_the_token(hass, client, service, setup):
    client.prw["2E"] = 46
    await setup()
    await hass.services.async_call("switch", "turn_on", {
        "entity_id": state(hass, "switch", "circuit1_pump_blockade").entity_id}, blocking=True)
    assert client.write.call_args.args == (UID, "9F", 0, ("1", "token1"))
    assert state(hass, "switch", "circuit1_pump_blockade").state == "on"
    await set_number(hass, "dhw_target", 47)
    assert client.write.call_args.args == (UID, "2E", 47)  # normal settings don't


async def test_expired_token_is_renewed(hass, client, service, setup):
    coord = await setup()
    client.token = 7  # the old token no longer works
    await coord.async_refresh()
    assert client.logins == 2
    assert state(hass, "number", "dhw_flow_correction").state == "5.0"


async def test_rejected_write_renews_the_token(hass, client, service, setup):
    coord = await setup()
    client.write.side_effect = Econet24Error("rejected")
    with pytest.raises(HomeAssistantError):
        await set_number(hass, "dhw_flow_correction", 7)
    assert state(hass, "number", "dhw_flow_correction").state == "5.0"
    await coord.async_refresh()
    assert client.logins == 2


async def test_changed_password_does_not_stop_polling_or_hammer(
        hass, client, service, setup, monkeypatch, caplog):
    client.prw["2E"] = 46
    coord = await setup()
    now = [1000.0]
    monkeypatch.setattr(coordinator, "time", type("T", (), {
        "monotonic": staticmethod(lambda: now[0]), "time": staticmethod(lambda: now[0])}))
    client.service_password, client.token = "new", 7
    for _ in range(5):
        now[0] += 60
        await coord.async_refresh()
    await hass.async_block_till_done()
    assert client.logins == 2  # one at start, one retry, then a pause
    assert state(hass, "number", "dhw_target").state == "46.0"
    assert state(hass, "number", "dhw_flow_correction").state == "unavailable"
    assert "4321" not in caplog.text
    client.service_password = "4321"
    now[0] += 1800
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "number", "dhw_flow_correction").state == "5.0"


async def submit(hass, entry, **extra):
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(flow["flow_id"], {**OPTS, **extra})
    await hass.async_block_till_done()
    return result


async def test_options_check_the_password(hass, entry, client, setup):
    client.svc = dict(SVC)
    await setup()
    bad = await submit(hass, entry, **{CONF_SERVICE_PASSWORD: "1111"})
    assert bad["type"] is FlowResultType.FORM
    assert bad["errors"] == {CONF_SERVICE_PASSWORD: "service_password"}
    assert CONF_SERVICE_PASSWORD not in entry.options

    good = await submit(hass, entry, **{CONF_SERVICE_PASSWORD: "4321"})
    assert good["type"] is FlowResultType.CREATE_ENTRY
    assert state(hass, "number", "dhw_flow_correction").state == "5.0"

    await submit(hass, entry)  # cleared
    assert CONF_SERVICE_PASSWORD not in entry.options
    assert state(hass, "number", "dhw_flow_correction") is None
    assert not [e for e in er.async_get(hass).entities if "correction" in e]


async def test_diagnostics_hide_the_password(hass, entry, client, service, setup):
    await setup()
    dump = await async_get_config_entry_diagnostics(hass, entry)
    assert "4321" not in str(dump) and "token1" not in str(dump)
    assert dump["svc"]["76"] == 5
