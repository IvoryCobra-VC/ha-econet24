"""Derived counters, saving and polling failures."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.econet24_cloud.api import Econet24AuthError, Econet24Error
from custom_components.econet24_cloud.const import CONF_SCAN_INTERVAL, DOMAIN
from custom_components.econet24_cloud.coordinator import Econet24Coordinator

from .conftest import PRO, UID

KEY = f"{DOMAIN}.{UID}"


def make(hass, entry, client, interval=60):
    hass.config_entries.async_update_entry(entry, options={CONF_SCAN_INTERVAL: interval})
    return Econet24Coordinator(hass, entry, client, {"uid": UID, "type": "ecoMAX360i"})


async def poll(hass, coord, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    return await coord._async_update_data()


async def test_counters_saved_while_running(hass, entry, client, freezer, hass_storage):
    """Every poll used to push the delayed save back, so it only ran at shutdown."""
    coord = make(hass, entry, client)
    for _ in range(16):
        await poll(hass, coord, freezer, 60)
    saved = hass_storage[KEY]["data"]["electricity_total"]
    assert saved > 0
    # at most ~5 minutes at 2 kW may be unsaved
    assert coord.derived.electricity_total - saved <= 2 * 6 / 60 + 1e-6


async def test_saved_counters_load_again(hass, entry, client, freezer, hass_storage):
    coord = make(hass, entry, client)
    for _ in range(3):
        await poll(hass, coord, freezer, 60)
    await coord.async_save()
    again = make(hass, entry, client)
    await again.async_load()
    assert again.derived.electricity_total == pytest.approx(coord.derived.electricity_total)


@pytest.mark.parametrize("interval", [30, 60, 300, 600])
async def test_energy_counted_at_every_poll_rate(hass, entry, client, freezer, interval):
    coord = make(hass, entry, client, interval)
    await poll(hass, coord, freezer, interval)
    for _ in range(3600 // interval):
        await poll(hass, coord, freezer, interval + 0.5)  # real polls run slightly late
    assert coord.derived.electricity_total == pytest.approx(2.0, rel=0.03)


async def test_outage_is_not_counted(hass, entry, client, freezer):
    coord = make(hass, entry, client)
    await poll(hass, coord, freezer, 60)
    await poll(hass, coord, freezer, 3600)
    assert coord.derived.electricity_total == 0


async def test_two_failed_polls_keep_last_values(hass, entry, client, freezer):
    coord = make(hass, entry, client)
    coord.data = await poll(hass, coord, freezer, 60)
    client.error = Econet24Error("HTTP 502")
    for _ in range(2):
        assert (await poll(hass, coord, freezer, 60))["pro"] == PRO
    with pytest.raises(UpdateFailed):
        await poll(hass, coord, freezer, 60)
    client.error = None
    await poll(hass, coord, freezer, 60)
    client.error = Econet24Error("HTTP 502")  # the allowance starts again after a good poll
    assert (await poll(hass, coord, freezer, 60))["pro"] == PRO


async def test_first_poll_failure_is_reported(hass, entry, client):
    coord = make(hass, entry, client)
    client.error = Econet24Error("HTTP 502")
    with pytest.raises(UpdateFailed):
        await coord._async_update_data()


async def test_wrong_password_is_not_hidden(hass, entry, client, freezer):
    coord = make(hass, entry, client)
    coord.data = await poll(hass, coord, freezer, 60)
    client.error = Econet24AuthError("rejected")
    with pytest.raises(ConfigEntryAuthFailed):
        await poll(hass, coord, freezer, 60)


async def test_compressor_cycles(hass, entry, client, freezer):
    coord = make(hass, entry, client)
    d = coord.derived

    async def at(hz, seconds=60):
        if hz is None:
            client.pro.pop("9", None)
        else:
            client.pro["9"] = hz
        await poll(hass, coord, freezer, seconds)

    await at(40)  # already running at start-up: not a start
    await at(None)  # a missing reading says nothing about the compressor
    await at(40)
    assert (d.starts_today, d.short_runs_today) == (0, 0)
    await at(0)
    await at(40)
    assert (d.starts_today, d.short_runs_today) == (1, 0)
    await at(None)
    await at(40)
    assert (d.starts_today, d.short_runs_today) == (1, 0)
    await at(0)  # 3 minutes: a real short run
    assert (d.starts_today, d.short_runs_today) == (1, 1)


async def test_missing_first_reading_is_not_a_start(hass, entry, client, freezer):
    coord = make(hass, entry, client)
    del client.pro["9"]
    await poll(hass, coord, freezer, 60)
    client.pro["9"] = 40
    await poll(hass, coord, freezer, 60)
    assert coord.derived.starts_today == 0
