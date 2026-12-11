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

from . import catalog
from .api import Econet24AuthError, Econet24Client, Econet24Error
from .const import (
    COMPRESSOR_ON_HZ,
    CONF_DEVICE_TYPE,
    CONF_DEVICE_UID,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    SHORT_RUN_MINUTES,
    SUPPORTED_TYPES,
    WATER_KJ_PER_L_K,
    WRITE_DEBOUNCE,
    WRITE_SETTLE,
)

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1
MAX_GAP = 300  # s: don't integrate power across longer polling gaps (outages)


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

    def __init__(self) -> None:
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
        self.running = False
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
        if self.last_ts is not None and 0 < now - self.last_ts <= MAX_GAP:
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
        running = hz is not None and hz > COMPRESSOR_ON_HZ

        heat = None
        if flow_rate is not None and flow is not None and ret is not None:
            heat = max(0.0, flow_rate * (flow - ret) * WATER_KJ_PER_L_K / 60) if running else 0.0
        self.heat_output = None if heat is None else round(heat, 2)
        self.cop_live = round(heat / power, 2) if heat is not None and power and power > 0.1 else None

        first = self.last_ts is None
        if running and not self.running and not first:
            self.starts_today += 1
            self.starts.append(now)
            self.run_started = now
        elif running and first:
            self.run_started = None  # already running at start-up: not a start, length unknown
        elif not running and self.running and self.run_started is not None:
            if now - self.run_started < SHORT_RUN_MINUTES * 60:
                self.short_runs_today += 1
            self.run_started = None
        while self.starts and self.starts[0] < now - 3600:
            self.starts.popleft()
        if hz is not None:
            self.running = running

        self.last_ts, self.last_power, self.last_heat = now, power, heat


class Econet24Coordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls getParm; data = {"pro": {...}, "prw": {...}}."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: Econet24Client,
                 device: dict[str, Any]) -> None:
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(seconds=interval))
        self.client = client
        self.uid: str = entry.data[CONF_DEVICE_UID]
        self.device = device
        self.derived = Derived()
        self.optimistic: dict[str, Any] = {}
        self.last_write: str | None = None
        self.curve: tuple[str, dict[str, Any]] | None = None
        self._store: Store = Store(hass, STORE_VERSION, f"{DOMAIN}.{self.uid}")
        # Models without a hand-made map run read-only, named from econet24's own definitions.
        self.generic: bool = entry.data.get(CONF_DEVICE_TYPE) not in SUPPORTED_TYPES
        self.catalog: dict[str, catalog.Param] = {}
        self.scales: dict[str, float] = {}  # last getParm p.l.ro scale per key (it is sometimes missing)
        self._defs_store: Store = Store(hass, STORE_VERSION, f"{DOMAIN}.{self.uid}.defs")
        self._saved_defs: dict[str, Any] = {}
        self._pending: dict[str, Any] = {}
        self._write_lock = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()

    async def async_load(self) -> None:
        if data := await self._store.async_load():
            self.derived.load(data)
        if self.generic:
            await self._load_catalog()

    async def _load_catalog(self) -> None:
        """Fetch get_defs and its translations; fall back to the last saved copy."""
        saved = await self._defs_store.async_load() or {}
        self.scales = dict(saved.get("scales") or {})
        try:
            defs = await self.client.definitions(self.uid)
            docs = [await self.client.translations(src) for src in defs.get("tr_src") or []
                    if isinstance(src, str)]
            saved = {"defs": defs, "tr": catalog.merge_translations(docs), "scales": self.scales}
            await self._defs_store.async_save(saved)
        except Econet24AuthError:
            raise
        except Econet24Error as err:
            _LOGGER.warning("Could not read econet24 parameter definitions (%s); %s", err,
                            "using the saved copy" if saved.get("defs") else "values may be unnamed")
        self._saved_defs = saved
        self.catalog = catalog.build(saved.get("defs"), saved.get("tr") or {})

    def _defs_data(self) -> dict[str, Any]:
        return {**self._saved_defs, "scales": self.scales}

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            p = await self.client.params(self.uid)
        except Econet24AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except Econet24Error as err:
            raise UpdateFailed(str(err)) from err
        pro = p.get("pro") or {}
        if self.generic:
            if not pro:
                raise UpdateFailed("econet24 returned no values")
            lro = (p.get("l") or {}).get("ro") or {}
            changed = False
            for key in pro:
                div = catalog.scale_of(lro, key)
                if div is not None and self.scales.get(key) != div:
                    self.scales[key] = div
                    changed = True
            if changed:
                self._defs_store.async_delay_save(self._defs_data, 60)
            return {"pro": pro, "prw": p.get("prw") or {}}
        self.derived.update(pro)
        self._store.async_delay_save(self.derived.as_store, 120)
        return {"pro": pro, "prw": p.get("prw") or {}}

    async def async_save(self) -> None:
        await self._store.async_save(self.derived.as_store())

    def queue_write(self, key: str, value: Any, label: str) -> None:
        """Debounced write: only the newest value per key within WRITE_DEBOUNCE s is sent."""
        first = key not in self._pending
        self._pending[key] = (value, label)
        self.optimistic[key] = value
        self.async_update_listeners()
        if first:
            task = self.config_entry.async_create_background_task(
                self.hass, self._write_later(key), f"{DOMAIN} write {key}")
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _write_later(self, key: str) -> None:
        await asyncio.sleep(WRITE_DEBOUNCE)
        value, label = self._pending.pop(key)
        async with self._write_lock:
            stamp = dt_util.now().strftime("%Y-%m-%d %H:%M")
            try:
                await self.client.write(self.uid, key, value)
                self.last_write = f"{stamp} {label}"
            except Econet24Error as err:
                _LOGGER.warning("Setting %s failed: %s", label, err)
                self.last_write = f"{stamp} FAILED {label}: {err}"[:250]
                self.optimistic.pop(key, None)
                self.async_update_listeners()
                return
            await asyncio.sleep(WRITE_SETTLE)
            await self.async_refresh()
            if key not in self._pending:
                self.optimistic.pop(key, None)
                self.async_update_listeners()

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
