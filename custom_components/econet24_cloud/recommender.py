"""Daily weather-compensation curve recommender.

Reads ~14 days of recorder history and works out the flow temperature the house
*needed* at each outdoor temperature to hold the rooms at the target, then fits a
curve and gives it as flow temperatures at a few outdoor points, but only near outdoor
temperatures it has actually seen.

Per usable hour (space heating only):
  - compressor running >= 50 % of the hour, 3-way valve on heating >= 90 % (no hot water)
  - rooms present and between target-2 and target+3 °C (skips warm-up after cold starts)
  - optional "stove room": hours where it is > other rooms + 1.5 °C are dropped
  ideal flow = what the radiators would have needed for exactly the target:
    heat demand scales with (target - out) / (room - out); radiator output ~ (MWT - room)^1.3
"""
from __future__ import annotations

from datetime import datetime, timedelta
import statistics
from typing import Any

from homeassistant.components.recorder import get_instance, history
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DEVICE_UID,
    CONF_ROOM_SENSORS,
    CONF_ROOM_TARGET,
    CONF_STOVE_SENSOR,
    DEFAULT_ROOM_TARGET,
    DOMAIN,
)

DAYS = 14
N_RAD = 1.3
MIN_HOURS = 24
STEP = 300  # resample to a 5-minute grid
POINTS = (-3, 0, 5, 10, 15)  # outdoor °C
MAX_EXTRAPOLATION = 3  # °C beyond the outdoor range seen
MAX_FLOW = 75  # °C, the most the controller accepts


def _entity(hass: HomeAssistant, uid: str, platform: str, tkey: str) -> str | None:
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{uid}_{tkey}")


def _points(states: list[Any]) -> list[tuple[float, str]]:
    pts = []
    for s in states:
        if isinstance(s, dict):
            ts = s.get("last_changed") or s.get("last_updated")
            ts = dt_util.parse_datetime(ts).timestamp() if isinstance(ts, str) else float(ts)
            pts.append((ts, s.get("state")))
        else:
            pts.append((s.last_changed.timestamp(), s.state))
    return pts


def _grid(pts: list[tuple[float, str]], t0: float, t1: float, numeric: bool = True) -> list[Any]:
    """Step-hold resample onto the grid; None where unknown."""
    vals, i, cur = [], 0, None
    for t in range(int(t0), int(t1), STEP):
        while i < len(pts) and pts[i][0] <= t:
            v = pts[i][1]
            if numeric:
                try:
                    cur = float(v)
                except (TypeError, ValueError):
                    cur = None
            else:
                cur = None if v in ("unknown", "unavailable", None) else v
            i += 1
        vals.append(cur)
    return vals


def _mean(xs: list[Any]) -> float | None:
    xs = [x for x in xs if x is not None]
    return statistics.fmean(xs) if xs else None


def _fit(xs: list[float], ys: list[float]) -> tuple[float, float]:
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    return my - b * mx, b


async def async_run(hass: HomeAssistant, entry: ConfigEntry) -> tuple[str, dict[str, Any]]:
    opts = entry.options
    target = float(opts.get(CONF_ROOM_TARGET, DEFAULT_ROOM_TARGET))
    rooms_e: list[str] = list(opts.get(CONF_ROOM_SENSORS) or [])
    stove_e: str | None = opts.get(CONF_STOVE_SENSOR) or None
    if not rooms_e:
        return "Pick room temperature sensors in the integration options", {"room_target": target}

    uid = entry.data[CONF_DEVICE_UID]
    e_out = _entity(hass, uid, "sensor", "outdoor_temp")
    e_flow = _entity(hass, uid, "sensor", "flow_temp_precise")
    e_ret = _entity(hass, uid, "sensor", "return_temp_precise")
    e_flow_i = _entity(hass, uid, "sensor", "flow_temp")
    e_ret_i = _entity(hass, uid, "sensor", "return_temp")
    e_valve = _entity(hass, uid, "sensor", "three_way_valve")
    e_comp = _entity(hass, uid, "sensor", "compressor_freq")
    if not (e_out and e_valve and e_comp and (e_flow or e_flow_i)):
        return "Heat pump does not report the values the recommender needs", {}

    end = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(days=DAYS)
    ents = [e for e in [e_out, e_flow, e_ret, e_flow_i, e_ret_i, e_valve, e_comp, stove_e, *rooms_e] if e]
    raw = await get_instance(hass).async_add_executor_job(
        history.get_significant_states, hass, start, end, ents, None, True, False, False, True)
    return await hass.async_add_executor_job(
        _analyse, raw, start.timestamp(), end.timestamp(), ents, target, rooms_e, stove_e,
        e_out, e_flow, e_ret, e_flow_i, e_ret_i, e_valve, e_comp)


def _analyse(
    raw: dict[str, list[Any]], t0: float, t1: float, ents: list[str], target: float,
    rooms_e: list[str], stove_e: str | None, e_out: str, e_flow: str | None, e_ret: str | None,
    e_flow_i: str | None, e_ret_i: str | None, e_valve: str, e_comp: str,
) -> tuple[str, dict[str, Any]]:
    """Resample the history and fit the curve. CPU-bound: runs in the executor."""
    g = {e: _grid(_points(raw.get(e, [])), t0, t1, numeric=(e != e_valve)) for e in ents}
    empty = [None] * len(g[e_out])
    per_hour = 3600 // STEP

    hours: list[tuple[float, float, float, float]] = []
    mild_starts: list[int] = []
    excluded = {"hot_water": 0, "idle": 0, "stove": 0, "rooms": 0, "missing": 0}
    for hs in range(0, len(g[e_out]) - per_hour + 1, per_hour):
        sl = slice(hs, hs + per_hour)
        comp, valve = g[e_comp][sl], g[e_valve][sl]
        out = _mean(g[e_out][sl])
        prev = g[e_comp][hs - 1] if hs else None
        starts = 0
        for c in comp:
            if c is not None and prev is not None and prev <= 0 < c:
                starts += 1
            if c is not None:
                prev = c
        if out is not None and out > 8 and any(c and c > 0 for c in comp):
            mild_starts.append(starts)

        running = sum(1 for c in comp if c and c > 0) / per_hour
        heating = sum(1 for v in valve if v == "heating") / per_hour
        if out is None:
            excluded["missing"] += 1
            continue
        if running < 0.5:
            excluded["idle"] += 1
            continue
        if heating < 0.9:
            excluded["hot_water"] += 1
            continue
        rooms = [r for r in (_mean(g[e][sl]) for e in rooms_e) if r is not None]
        stove = _mean(g[stove_e][sl]) if stove_e else None
        if not rooms:
            excluded["missing"] += 1
            continue
        if stove is not None and stove > statistics.fmean(rooms) + 1.5:
            excluded["stove"] += 1
            continue
        if stove is not None:
            rooms.append(stove)
        room = statistics.fmean(rooms)
        if not target - 2 <= room <= target + 3 or room - out < 3:
            excluded["rooms"] += 1
            continue
        flow = _mean(g[e_flow][sl]) if e_flow else None
        ret = _mean(g[e_ret][sl]) if e_ret else None
        if flow is None or ret is None:
            flow = _mean(g.get(e_flow_i, empty)[sl]) if e_flow_i else None
            ret = _mean(g.get(e_ret_i, empty)[sl]) if e_ret_i else None
        if flow is None or ret is None or flow <= room:
            excluded["missing"] += 1
            continue
        mwt = (flow + ret) / 2
        ratio = (target - out) / (room - out)
        ideal_mwt = target + (mwt - room) * ratio ** (1 / N_RAD)
        hours.append((out, ideal_mwt + (flow - ret) / 2 * ratio, flow, room))

    attrs: dict[str, Any] = {
        "usable_hours": len(hours), "excluded_hours": excluded, "days_analysed": DAYS,
        "room_target": target, "updated": datetime.now().isoformat(timespec="minutes"),
        "mild_weather_starts_per_hour": round(statistics.fmean(mild_starts), 1) if mild_starts else None,
    }
    if len(hours) < MIN_HOURS:
        return f"Collecting data ({len(hours)}/{MIN_HOURS} usable heating hours)", attrs

    outs = [x[0] for x in hours]
    ideal = [x[1] for x in hours]
    span = max(outs) - min(outs)
    a, b = _fit(outs, ideal) if span >= 4 else (0.0, 0.0)
    if b < 0:
        method = "linear fit"
    else:
        # too little outdoor range (or a fit that rises with it, which is noise): pin (outdoor 18 °C -> flow 22 °C) and fit only the slope
        mx, my = statistics.fmean(outs), statistics.fmean(ideal)
        b = (my - 22) / (mx - 18) if abs(mx - 18) > 1 else -1.0
        a = 22 - b * 18
        method = f"slope only (outdoor range {span:.1f} °C, needs a cold snap to firm up)"
    pts = {o: round(min(MAX_FLOW, a + b * o), 1) for o in POINTS
           if min(outs) - MAX_EXTRAPOLATION <= o <= max(outs) + MAX_EXTRAPOLATION}
    actual = statistics.fmean(x[2] for x in hours)
    needed = statistics.fmean(ideal)
    attrs.update({f"flow_at_{o}C": v for o, v in pts.items()})
    attrs.update({
        "slope_per_degC": round(-b, 2), "method": method,
        "outdoor_range": [round(min(outs), 1), round(max(outs), 1)],
        "avg_actual_flow": round(actual, 1), "avg_needed_flow": round(needed, 1),
        "avg_room": round(statistics.fmean(x[3] for x in hours), 2),
    })
    diff = needed - actual
    step = max(-2.0, min(2.0, diff))
    advice = [f"flow is {abs(diff):.1f} °C too {'low' if diff > 0 else 'high'}; change by "
              f"{step:+.1f} °C, then wait 48 h" if abs(diff) >= 0.5 else "curve about right"]
    ms = attrs["mild_weather_starts_per_hour"]
    if ms and ms > 3:
        advice.append(f"short-cycling in mild weather ({ms}/h): raise the mild end slightly or widen hysteresis")
    attrs["advice"] = advice
    # Headline: the coldest point there is data for, and 10 °C (or the mildest) to compare.
    mild = 10 if 10 in pts else max(pts, default=None)
    shown = [o for o in dict.fromkeys((min(pts, default=None), mild)) if o is not None]
    return "; ".join(filter(None, [", ".join(f"{pts[o]} °C @ {o} °C" for o in shown), advice[0]])), attrs
