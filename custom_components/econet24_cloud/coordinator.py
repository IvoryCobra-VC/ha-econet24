"""Polling coordinator, derived counters and debounced writes."""
from __future__ import annotations

import asyncio
from collections import deque
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    Econet24AuthError,
    Econet24Client,
    Econet24Error,
    ServiceToken,
    service_limits,
    service_values,
)
from .const import (
    COMPRESSOR_ON_HZ,
    CONF_DEVICE_UID,
    CONF_SCAN_INTERVAL,
    CONF_SERVICE_PASSWORD,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    SERVICE_KEYS,
    SERVICE_RETRY,
    SHORT_RUN_MINUTES,
    WATER_KJ_PER_L_K,
    WRITE_DEBOUNCE,
    WRITE_SETTLE,
)

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1
MIN_MAX_GAP = 300  # s: don't integrate power across longer polling gaps (outages)
SAVE_INTERVAL = 300  # s: how much counting a crash or power cut can lose
KEEP_DATA_FAILURES = 2  # failed polls in a row before entities become unavailable


def _num(pro: dict, key: str, div: float) -> float | None:
    v = pro.get(key)
    return None if not isinstance(v, (int, float)) else v / div


class Derived:
    """Values HA computes itself because the controller's own ones are unreliable.

    - electricity_from_power: left Riemann sum of electrical power. The onboard counter
      only advances above ~30 Hz, so it misses most low-modulation running.
    - heat_delivered: flow rate x (flow - return) x 4.18, the onboard heat meter overreads.
    - compressor starts / short runs, for spotting short-cycling.
    """

    def __init__(self, max_gap: float = MIN_MAX_GAP) -> None:
        self.max_gap = max_gap
        self.electricity_total = 0.0
        self.heat_total = 0.0
        self.day = dt_util.now().date().isoformat()
        self.electricity_day_start = 0.0
        self.heat_day_start = 0.0
        self.starts_today = 0
        self.short_runs_today = 0
        self.starts: deque[float] = deque()
        self.run_started: float | None = None
        self.last_ts: float | None = None
        self.last_power: float | None = None
        self.last_heat: float | None = None
        self.running: bool | None = None  # None until the first compressor reading
        self.heat_output: float | None = None
        self.cop_live: float | None = None

    def as_store(self) -> dict[str, Any]:
        return {
            "electricity_total": self.electricity_total, "heat_total": self.heat_total,
            "day": self.day, "electricity_day_start": self.electricity_day_start,
            "heat_day_start": self.heat_day_start, "starts_today": self.starts_today,
            "short_runs_today": self.short_runs_today, "starts": list(self.starts),
        }

    def load(self, d: dict[str, Any]) -> None:
        for k in ("electricity_total", "heat_total", "electricity_day_start", "heat_day_start",
                  "starts_today", "short_runs_today", "day"):
            if k in d:
                setattr(self, k, d[k])
        self.starts = deque(d.get("starts", []))

    def set_counters(self, electricity_total: float | None = None, heat_total: float | None = None,
                     electricity_today: float | None = None, heat_today: float | None = None,
                     starts_today: int | None = None, short_runs_today: int | None = None) -> None:
        """Overwrite counters; today values are kept consistent with the totals."""
        e_today, h_today = self.electricity_today, self.heat_today
        if electricity_total is not None:
            self.electricity_total = electricity_total
        if heat_total is not None:
            self.heat_total = heat_total
        self.electricity_day_start = self.electricity_total - (
            electricity_today if electricity_today is not None else e_today)
        self.heat_day_start = self.heat_total - (heat_today if heat_today is not None else h_today)
        if starts_today is not None:
            self.starts_today = starts_today
        if short_runs_today is not None:
            self.short_runs_today = short_runs_today

    @property
    def electricity_today(self) -> float:
        return self.electricity_total - self.electricity_day_start

    @property
    def heat_today(self) -> float:
        return self.heat_total - self.heat_day_start

    def update(self, pro: dict[str, Any]) -> None:
        now = time.time()
        today = dt_util.now().date().isoformat()
        if today != self.day:
            self.day = today
            self.electricity_day_start = self.electricity_total
            self.heat_day_start = self.heat_total
            self.starts_today = 0
            self.short_runs_today = 0

        # integrate the previous sample over the gap (left Riemann, as HA's integration helper)
        if self.last_ts is not None and 0 < now - self.last_ts <= self.max_gap:
            hours = (now - self.last_ts) / 3600
            if self.last_power is not None:
                self.electricity_total += self.last_power * hours
            if self.last_heat is not None:
                self.heat_total += self.last_heat * hours

        hz = _num(pro, "9", 1)
        power = _num(pro, "56", 10)
        flow_rate = _num(pro, "5D", 10)
        flow = _num(pro, "C8", 10)
        ret = _num(pro, "C2", 10)
        if flow is None or ret is None:
            flow, ret = _num(pro, "C", 1), _num(pro, "D", 1)
        running = None if hz is None else hz > COMPRESSOR_ON_HZ

        heat = None
        if None not in (running, flow_rate, flow, ret):
            heat = max(0.0, flow_rate * (flow - ret) * WATER_KJ_PER_L_K / 60) if running else 0.0
        self.heat_output = None if heat is None else round(heat, 2)
        self.cop_live = round(heat / power, 2) if heat is not None and power and power > 0.1 else None

        # A poll without a compressor reading (running is None) changes nothing here.
        if running and self.running is False:
            self.starts_today += 1
            self.starts.append(now)
            self.run_started = now
        elif running is False and self.run_started is not None:
            if now - self.run_started < SHORT_RUN_MINUTES * 60:
                self.short_runs_today += 1
            self.run_started = None
        # Already running at start-up: not a start, and run_started stays None (length unknown).
        while self.starts and self.starts[0] < now - 3600:
            self.starts.popleft()
        if running is not None:
            self.running = running

        self.last_ts, self.last_power, self.last_heat = now, power, heat


class Econet24Coordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls getParm; data = {"pro": {...}, "prw": {...}, "svc": {...}, "svc_limits": {...}}.

    svc holds the installer settings; empty without a service password.
    """

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: Econet24Client,
                 device: dict[str, Any]) -> None:
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(seconds=interval))
        self.client = client
        self.uid: str = entry.data[CONF_DEVICE_UID]
        self.device = device
        # Polls run a little late, so the allowed gap has to exceed the interval.
        self.derived = Derived(max(MIN_MAX_GAP, 2.5 * interval))
        self.optimistic: dict[str, Any] = {}
        self.last_write: str | None = None
        self.curve: tuple[str, dict[str, Any]] | None = None
        self._store: Store = Store(hass, STORE_VERSION, f"{DOMAIN}.{self.uid}")
        self._last_save = time.monotonic()
        self._failures = 0
        self._pending: dict[str, tuple[Any, str, asyncio.Future[None]]] = {}
        self._write_seq: dict[str, int] = {}
        self._write_lock = asyncio.Lock()
        self._service_password: str | None = entry.options.get(CONF_SERVICE_PASSWORD) or None
        self._service_token: ServiceToken | None = None
        self._service_retry_at = 0.0
        self._tasks: set[asyncio.Task] = set()

    async def async_load(self) -> None:
        if data := await self._store.async_load():
            self.derived.load(data)

    async def _async_params(self) -> dict[str, Any]:
        """getParm, with the installer settings if a service password is set.

        Trouble with the service password never stops normal polling.
        """
        if not self._service_password or time.monotonic() < self._service_retry_at:
            return await self.client.params(self.uid)
        for _ in range(2):
            new = self._service_token is None
            if new:
                try:
                    self._service_token = await self.client.service_login(
                        self.uid, self._service_password)
                except Econet24AuthError:
                    raise
                except Econet24Error:
                    break
            p = await self.client.params(self.uid, self._service_token)
            if service_values(p):
                return p
            self._service_token = None  # expired: get a new one, once
            if new:
                break
        p = await self.client.params(self.uid)
        self._service_retry_at = time.monotonic() + SERVICE_RETRY
        _LOGGER.warning("econet24 did not accept the service password; installer settings are "
                        "unavailable. Check it in the integration options. Trying again in %d minutes",
                        SERVICE_RETRY // 60)
        return p

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            p = await self._async_params()
        except Econet24AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except Econet24Error as err:
            self._failures += 1
            if self.data is not None and self._failures <= KEEP_DATA_FAILURES:
                _LOGGER.debug("Poll failed (%s in a row), keeping the last values: %s",
                              self._failures, err)
                return self.data
            raise UpdateFailed(str(err)) from err
        self._failures = 0
        pro = p.get("pro") or {}
        self.derived.update(pro)
        if time.monotonic() - self._last_save >= SAVE_INTERVAL:
            await self.async_save()
        else:
            # Only covers a clean shutdown: every poll pushes this timer back, so with
            # polls more often than the delay it never fires while running.
            self._store.async_delay_save(self.derived.as_store, 120)
        return {"pro": pro, "prw": p.get("prw") or {},
                "svc": service_values(p), "svc_limits": service_limits(p)}

    async def async_save(self) -> None:
        self._last_save = time.monotonic()
        await self._store.async_save(self.derived.as_store())

    async def async_write_setting(self, key: str, value: Any, label: str) -> None:
        """Debounced write: only the newest value per key within WRITE_DEBOUNCE s is sent.

        Returns once econet24 has accepted it; raises HomeAssistantError if it didn't.
        """
        queued = self._pending.get(key)
        sent = queued[2] if queued else self.hass.loop.create_future()
        self._pending[key] = (value, label, sent)
        self._write_seq[key] = self._write_seq.get(key, 0) + 1
        self.optimistic[key] = value
        self.async_update_listeners()
        if queued is None:
            task = self.config_entry.async_create_background_task(
                self.hass, self._write_later(key), f"{DOMAIN} write {key}")
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
            task.add_done_callback(lambda _: self._fail(
                sent, HomeAssistantError(f"{label} was not sent: the integration was stopped")))
        await asyncio.shield(sent)  # shared by every call merged into this write

    @staticmethod
    def _fail(sent: asyncio.Future[None], err: HomeAssistantError) -> None:
        if not sent.done():
            sent.set_exception(err)
            sent.exception()  # mark as seen, in case nobody is waiting any more

    def _clear_optimistic(self, key: str, seq: int) -> None:
        """Show the controller's value again, unless a newer change is on its way."""
        if self._write_seq.get(key) == seq:
            self.optimistic.pop(key, None)
            self.async_update_listeners()

    async def _send(self, key: str, value: Any) -> None:
        if key not in SERVICE_KEYS:
            await self.client.write(self.uid, key, value)
            return
        if self._service_token is None:
            raise Econet24Error("the service password is not accepted right now")
        try:
            await self.client.write(self.uid, key, value, self._service_token)
        except Econet24Error:
            self._service_token = None  # it may have expired: the next poll gets a new one
            raise

    async def _write_later(self, key: str) -> None:
        await asyncio.sleep(WRITE_DEBOUNCE)
        value, label, sent = self._pending.pop(key)
        seq = self._write_seq[key]
        # Held until the controller has applied the change, so changes go out one at a time.
        async with self._write_lock:
            stamp = dt_util.now().strftime("%Y-%m-%d %H:%M")
            try:
                await self._send(key, value)
            except Econet24Error as err:
                _LOGGER.warning("Setting %s failed: %s", label, err)
                self.last_write = f"{stamp} FAILED {label}: {err}"[:250]
                self.async_update_listeners()
                self._clear_optimistic(key, seq)
                self._fail(sent, HomeAssistantError(f"econet24 did not accept {label}: {err}"))
                return
            self.last_write = f"{stamp} {label}"
            self.async_update_listeners()
            if not sent.done():
                sent.set_result(None)
            await asyncio.sleep(WRITE_SETTLE)
            await self.async_refresh()
            self._clear_optimistic(key, seq)

    async def async_write_now(self, key: str, value: Any, label: str) -> None:
        """Immediate write (buttons). Raises HomeAssistantError on failure."""
        async with self._write_lock:
            try:
                await self.client.write(self.uid, key, value)
            except Econet24Error as err:
                raise HomeAssistantError(f"econet24 rejected {label}: {err}") from err
            self.last_write = f"{dt_util.now().strftime('%Y-%m-%d %H:%M')} {label}"
        task = self.config_entry.async_create_background_task(
            self.hass, self._refresh_later(), f"{DOMAIN} refresh")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _refresh_later(self) -> None:
        await asyncio.sleep(WRITE_SETTLE)
        await self.async_refresh()
