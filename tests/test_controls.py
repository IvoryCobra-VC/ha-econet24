"""Settings: which controls exist, and what happens when a write fails."""
from __future__ import annotations

import asyncio

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.econet24_cloud.api import Econet24Error
from custom_components.econet24_cloud.const import DOMAIN

from .conftest import UID


def state(hass, domain, tkey):
    eid = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{UID}_{tkey}")
    return hass.states.get(eid) if eid else None


async def set_number(hass, tkey, value):
    await hass.services.async_call("number", "set_value", {
        "entity_id": state(hass, "number", tkey).entity_id, "value": value}, blocking=True)


async def test_empty_setting_gets_no_control(hass, client, setup):
    client.prw = {"E": 1, "D": None}
    await setup()
    assert state(hass, "select", "hp_mode").state == "on"
    assert state(hass, "select", "season_mode") is None


async def test_empty_reading_gets_no_sensor(hass, client, setup):
    client.pro.update({"C8": None, "C": 41})
    await setup()
    assert state(hass, "sensor", "flow_temp_precise") is None
    assert state(hass, "sensor", "flow_temp").state == "41.0"


async def test_controls_follow_the_heating_mode(hass, client, setup):
    client.prw = {"11": 45}
    coord = await setup()
    assert state(hass, "number", "fixed_flow_temp").state == "45.0"
    assert state(hass, "number", "circuit1_curve") is None

    client.prw = {"16": 17, "18": 3}  # switched to weather compensation
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "number", "fixed_flow_temp").state == "unavailable"
    assert state(hass, "number", "circuit1_curve").state == "1.7"

    client.prw = {"11": 45}
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "number", "fixed_flow_temp").state == "45.0"
    assert state(hass, "number", "circuit1_curve").state == "unavailable"


async def test_curve_uses_the_key_the_controller_shows(hass, client, setup):
    client.prw = {"16": 17}
    coord = await setup()
    client.prw = {"17": 12}
    await coord.async_refresh()
    assert state(hass, "number", "circuit1_curve").state == "1.2"
    await set_number(hass, "circuit1_curve", 1.3)
    assert client.write.call_args.args == (UID, "17", 13)


async def test_failed_write_raises_and_reverts(hass, client, setup):
    client.prw = {"2E": 46}
    await setup()
    client.write.side_effect = Econet24Error("HTTP 502")
    with pytest.raises(HomeAssistantError, match="HTTP 502"):
        await set_number(hass, "dhw_target", 50)
    assert state(hass, "number", "dhw_target").state == "46.0"
    assert "FAILED" in state(hass, "sensor", "last_write").state


async def test_quick_changes_send_only_the_last(hass, client, setup):
    client.prw = {"2E": 46}
    await setup()
    await asyncio.gather(*(set_number(hass, "dhw_target", v) for v in (47, 48, 49)))
    assert [c.args for c in client.write.call_args_list] == [(UID, "2E", 49)]


async def test_second_change_does_not_flicker_back(hass, client, setup):
    client.prw = {"2E": 46}
    coord = await setup()

    async def write(uid, key, value):  # like the controller: holds what was last sent
        client.prw = {key: value}

    client.write.side_effect = write
    await set_number(hass, "dhw_target", 48)
    second = asyncio.create_task(set_number(hass, "dhw_target", 50))
    while coord.optimistic.get("2E") != 50:
        await asyncio.sleep(0)
    # From here on nothing may bring 48 back, least of all the first change settling.
    seen = set()
    while coord.optimistic or not second.done():
        seen.add(state(hass, "number", "dhw_target").state)
        await asyncio.sleep(0.001)
    await second
    assert seen == {"50.0"}
    assert state(hass, "number", "dhw_target").state == "50.0"


async def test_controller_refusal_shows_the_real_value(hass, client, setup):
    client.prw = {"2E": 46}
    await setup()
    await set_number(hass, "dhw_target", 60)
    assert state(hass, "number", "dhw_target").state == "60.0"
    await asyncio.sleep(0.15)  # settled, and the controller still says 46
    assert state(hass, "number", "dhw_target").state == "46.0"


async def test_reload_does_not_leave_a_change_hanging(hass, entry, client, setup, monkeypatch):
    from custom_components.econet24_cloud import coordinator
    client.prw = {"2E": 46}
    coord = await setup()
    monkeypatch.setattr(coordinator, "WRITE_DEBOUNCE", 30)
    call = asyncio.create_task(coord.async_write_setting("2E", 50, "dhw_target = 50"))
    await asyncio.sleep(0)
    await hass.config_entries.async_reload(entry.entry_id)
    with pytest.raises(HomeAssistantError):
        await asyncio.wait_for(call, 1)
