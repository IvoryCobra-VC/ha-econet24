"""Parameter names, units, scales and labels for models without a hand-made map.

econet24's own web UI names every value from two documents:

- ``get_defs`` (``/aweb/f/cfg/v2/get_defs?uid=``): ``p.ro`` gives each live value's type
  (``auto`` number, ``radio`` enum, ``string``, ``raw``), unit key and scale; ``d`` holds
  the UI items, which link a value (``["ro", key]``) to its name and enum labels; and
  ``tr_src`` lists the translation files.
- ``getTrans/<file>``: ``{lang: {translation key: text}}``.

Older ecoMAX boiler controllers name ``rXX`` values ``tRdcvXX`` instead of through a UI
item, and send named keys such as ``tempCO`` that neither document labels, so both get a
fallback. This module has no Home Assistant imports, so it can be tested on saved dumps.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

# Named keys the ecoMAX boiler controllers send in getParm without a definition.
# Taken from ha-econet24#1 (ecoMAX860D3-HB); used only when get_defs names nothing.
KNOWN_NAMES: dict[str, str] = {
    "tempCO": "Boiler temperature",
    "tempCOSet": "Boiler set temperature",
    "tempFlueGas": "Flue gas temperature",
    "tempCWU": "Hot water temperature",
    "tempCWUSet": "Hot water set temperature",
    "tempUpperBuffer": "Buffer upper temperature",
    "tempLowerBuffer": "Buffer lower temperature",
    "tempExternalSensor": "Outdoor temperature",
    "tempOpticalSensor": "Optical sensor",
    "lambdaLevel": "Oxygen level",
    "lambdaSet": "Oxygen set level",
    "boilerPowerKW": "Boiler power",
    "fanPower": "Fan power",
    "fanPowerExhaust": "Exhaust fan power",
    "fuelLevel": "Fuel level",
    "fuelStream": "Fuel stream",
    "mode": "Operating mode",
    "mixerTemp1": "Mixer 1 temperature",
    "mixerTemp2": "Mixer 2 temperature",
    "mixerTemp3": "Mixer 3 temperature",
    "mixerTemp4": "Mixer 4 temperature",
    "mixerSetTemp1": "Mixer 1 set temperature",
    "mixerSetTemp2": "Mixer 2 set temperature",
    "mixerSetTemp3": "Mixer 3 set temperature",
    "mixerSetTemp4": "Mixer 4 set temperature",
    "ecoSterTemp1": "Room panel 1 temperature",
    "ecoSterTemp2": "Room panel 2 temperature",
    "ecoSterTemp3": "Room panel 3 temperature",
    "ecoSterSetTemp1": "Room panel 1 set temperature",
    "ecoSterSetTemp2": "Room panel 2 set temperature",
    "ecoSterSetTemp3": "Room panel 3 set temperature",
    "daWCO": "Boiler pump",
    "daWCWU": "Hot water pump",
    "daWCI": "Circulation pump",
    "daWCSO": "Solar pump",
    "daWFI": "Fan",
}

# Units whose value is a fixed-point number per the known boiler keys: [min, max, mult, div].
KNOWN_UNITS: dict[str, str] = {
    **{k: "°C" for k in KNOWN_NAMES if "emp" in k},
    "lambdaLevel": "%", "lambdaSet": "%", "fanPower": "%", "fanPowerExhaust": "%", "fuelLevel": "%",
    "boilerPowerKW": "kW",
}

# Fixed-point values whose getParm scale is empty: lambdaLevel is O2 in 0.1 % (ha-econet24#1).
KNOWN_DIVISORS: dict[str, float] = {"lambdaLevel": 10}

# Copies of other values that econet24 sends only for its schema picture.
SKIP = re.compile(r"^(mx(S?T|W)[A-Z]|schema_no$|nmPa)")

UNIT_ALIASES = {"sec.": "s", "l/min": "L/min", "m3/h": "m³/h", "barg": "bar", "℃": "°C", "h.": "h"}

# On/off outputs the boiler controllers send as 0/1 without labels.
ON_OFF = re.compile(r"^daW")


@dataclass
class Param:
    """One live (p.pro) value."""

    key: str
    name: str | None = None
    unit: str | None = None
    kind: str = "auto"  # auto | radio | string | raw
    divisor: float | None = None  # from get_defs
    labels: dict[int, str] = field(default_factory=dict)


def _translate(tr: dict[str, str], key: Any) -> str | None:
    if not isinstance(key, str):
        return None
    text = tr.get(key)
    text = text.strip().rstrip(":").strip() if isinstance(text, str) else ""
    return text or None


def merge_translations(docs: list[Any], lang: str = "en") -> dict[str, str]:
    """Merge getTrans responses ({lang: {k: v}}) into one flat dict."""
    out: dict[str, str] = {}
    for doc in docs:
        if isinstance(doc, dict):
            inner = doc.get(lang)
            if not isinstance(inner, dict) and len(doc) == 1:
                inner = next(iter(doc.values()))
            if isinstance(inner, dict):
                out.update({k: v for k, v in inner.items() if isinstance(v, str)})
    return out


def build(defs: dict[str, Any] | None, tr: dict[str, str]) -> dict[str, Param]:
    """Build the catalogue of live values from get_defs and the merged translations."""
    defs = defs or {}
    ro = ((defs.get("p") or {}).get("ro")) or {}
    cat: dict[str, Param] = {}
    for key, spec in ro.items():
        if not isinstance(spec, dict):
            continue
        p = Param(key, kind=str(spec.get("t") or "auto"))
        unit = _translate(tr, spec.get("u"))
        p.unit = UNIT_ALIASES.get(unit, unit) if unit else None
        lim = spec.get("l")
        if isinstance(lim, list) and len(lim) >= 4 and isinstance(lim[3], (int, float)) and lim[3]:
            mult = lim[4] if len(lim) > 4 and isinstance(lim[4], (int, float)) and lim[4] else 1
            p.divisor = lim[3] / mult
        cat[key] = p

    # UI items and tiles: {"t": "item", "p": [[["ro", key], {"l": [values], "tr": {"lv": [...]}}, ...]],
    #                      "tr": {"l": name key}}. Menu items name a value first, tiles after.
    items = [i for i in (defs.get("d") or {}).values() if isinstance(i, dict)]
    items.sort(key=lambda i: i.get("t") != "item")
    for item in items:
        for ref in item.get("p") or []:
            if not (isinstance(ref, list) and ref and isinstance(ref[0], list)
                    and len(ref[0]) == 2 and ref[0][0] == "ro"):
                continue
            key = str(ref[0][1])
            p = cat.setdefault(key, Param(key))
            if p.name is None:
                p.name = _translate(tr, (item.get("tr") or {}).get("l"))
            meta = ref[1] if len(ref) > 1 and isinstance(ref[1], dict) else {}
            lv = (meta.get("tr") or {}).get("lv")
            values = meta.get("l")
            if isinstance(lv, list) and lv and not p.labels:
                if not (isinstance(values, list) and len(values) == len(lv)
                        and all(isinstance(v, int) for v in values)):
                    values = list(range(len(lv)))
                p.labels = {v: _translate(tr, t) or str(t) for v, t in zip(values, lv)}

    # Older boiler controllers: rXX -> tRdcvXX.
    for key, p in cat.items():
        if p.name is None and (m := re.fullmatch(r"r([0-9A-F]+)", key)):
            p.name = _translate(tr, f"tRdcv{m.group(1)}")
    return cat


def describe(cat: dict[str, Param], key: str) -> Param:
    """The catalogue entry for a getParm key, with the built-in fallbacks applied."""
    p = cat.get(key)
    if p is None and (m := re.fullmatch(r"r([0-9A-F]+)", key)):
        p = cat.get(m.group(1))  # in case get_defs keys the value without its "r"
    p = p or Param(key)
    # econet24's tiles give a set value and its reading the same name ("Room 1"), so the
    # built-in names win for the keys they cover.
    labels, kind = p.labels, p.kind
    if not labels and ON_OFF.match(key):
        labels, kind = {0: "OFF", 1: "ON"}, "radio"
    return Param(key, KNOWN_NAMES.get(key) or p.name, p.unit or KNOWN_UNITS.get(key), kind,
                 p.divisor or KNOWN_DIVISORS.get(key), labels)


def wanted(key: str, value: Any) -> bool:
    """Whether a getParm value should become a sensor."""
    return not SKIP.match(key) and (value is None or isinstance(value, (int, float, str)))


def scale_of(lro: dict[str, Any] | None, key: str) -> float | None:
    """getParm's own scale p.l.ro[key] = [min, max, mult, div] as one divisor, if it has one."""
    lim = (lro or {}).get(key)
    if isinstance(lim, list) and len(lim) >= 4:
        mult, div = lim[2], lim[3]
        if isinstance(div, (int, float)) and div and isinstance(mult, (int, float)) and mult:
            return div / mult
    return None


def scaled(value: Any, divisor: float | None) -> Any:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return value
    if divisor and divisor != 1:
        return round(value / divisor, 3)
    return value
