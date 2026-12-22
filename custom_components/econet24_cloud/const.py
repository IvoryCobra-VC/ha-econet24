"""Constants and parameter maps for econet24 Cloud.

Key maps were decoded on a Grant Aerona 290 (Plum ecoMAX360i controller) from the
econet24 v2 web API (getParm `p.pro` = live values, `p.prw` = menu settings) plus
`get_defs` / translations. Only keys the controller gives a value become entities.
"""
from __future__ import annotations

from dataclasses import dataclass

DOMAIN = "econet24_cloud"

BASE_URL = "https://www.econet24.com"
SUPPORTED_TYPES = ("ecoMAX360i",)

CONF_DEVICE_UID = "uid"
CONF_DEVICE_TYPE = "device_type"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_ROOM_SENSORS = "room_sensors"
CONF_STOVE_SENSOR = "stove_sensor"
CONF_ROOM_TARGET = "room_target"
CONF_SERVICE_PASSWORD = "service_password"

DEFAULT_SCAN_INTERVAL = 60  # seconds
MIN_SCAN_INTERVAL = 30
DEFAULT_ROOM_TARGET = 18.0

CARD_URL = f"/{DOMAIN}/heat-pump-card.js"

# Seconds to wait after a setting change before writing: number-entity arrow presses arrive
# ~0.3 s apart and the cloud drops all but the first if they are sent one by one.
WRITE_DEBOUNCE = 4
# The controller applies a write in ~20 s; refresh after this.
WRITE_SETTLE = 25
# After econet24 stops accepting the service password, wait before trying it again.
SERVICE_RETRY = 1800

COMPRESSOR_ON_HZ = 0.5
SHORT_RUN_MINUTES = 10
WATER_KJ_PER_L_K = 4.18  # heat output assumes plain water (no glycol)


@dataclass(frozen=True)
class SensorKey:
    key: str  # econet24 parameter key in p.pro
    tkey: str  # translation_key / unique-id suffix
    unit: str | None = None
    device_class: str | None = None
    state_class: str | None = None
    divisor: float | None = 1
    options: dict[int, str] | None = None
    diagnostic: bool = False
    enabled: bool = True
    # Only create the entity when this p.prw key exists, e.g. circuit 2 values are
    # reported (as 0) even on controllers where circuit 2 is not set up.
    requires: str | None = None


# Read-only live values (p.pro).
SENSORS: tuple[SensorKey, ...] = (
    SensorKey("E1", "outdoor_temp", "°C", "temperature", "measurement", 10),
    SensorKey("C", "flow_temp", "°C", "temperature", "measurement", 1),
    SensorKey("D", "return_temp", "°C", "temperature", "measurement", 1),
    # Undocumented 0.1 °C copies of flow/return (verified against C/D).
    SensorKey("C8", "flow_temp_precise", "°C", "temperature", "measurement", 10),
    SensorKey("C2", "return_temp_precise", "°C", "temperature", "measurement", 10),
    # Unlabelled 0.1 °C value that tracks a room; probably the controller panel's own sensor.
    SensorKey("BC", "panel_temp", "°C", "temperature", "measurement", 10, enabled=False),
    SensorKey("E0", "hp_actual_temp", "°C", "temperature", "measurement", 10),
    SensorKey("DF", "hp_target_temp", "°C", "temperature", "measurement", 1),
    SensorKey("1", "set_temp", "°C", "temperature", "measurement", 1),
    SensorKey("1B", "preset_temp", "°C", "temperature", "measurement", 1, enabled=False),
    SensorKey("F", "dhw_temp", "°C", "temperature", "measurement", 10),
    SensorKey("10", "dhw_setpoint", "°C", "temperature", "measurement", 1),
    SensorKey("9", "compressor_freq", "Hz", "frequency", "measurement", 1),
    SensorKey("A", "fan_speed", "rpm", None, "measurement", 1),
    SensorKey("56", "electric_power", "kW", "power", "measurement", 10),
    SensorKey("57", "heating_power", "kW", "power", "measurement", 100),
    SensorKey("5D", "flow_rate", "L/min", "volume_flow_rate", "measurement", 10),
    SensorKey("123", "water_pressure", "bar", "pressure", "measurement", 10),
    # Raw energy counters are 0.1 Wh and only advance above ~30 Hz, so they undercount
    # badly at low modulation. electricity_from_power (derived) is the one to trust.
    SensorKey("54", "electricity_total", "kWh", "energy", "total_increasing", 10000, enabled=False),
    SensorKey("121", "electricity_periodic", "kWh", "energy", "total_increasing", 10000, enabled=False),
    SensorKey("59", "cop", None, None, "measurement", 10),
    SensorKey("5A", "scop", None, None, "measurement", 10),
    SensorKey("52", "work_time", "h", "duration", "total_increasing", 1),
    SensorKey("D9", "work_state", None, "enum", None, 1, {0: "schedule", 1: "on", 2: "off"}),
    SensorKey("2", "three_way_valve", None, "enum", None, 1, {0: "heating", 1: "hot_water"}),
    SensorKey("0", "demand", None, "enum", None, 1, {0: "heating", 1: "cooling", 2: "none"}),
    SensorKey("E", "main_pump", None, "enum", None, 1, {0: "on", 1: "off"}),
    SensorKey("1C", "pump", None, "enum", None, 1, {0: "off", 1: "on"}),
    SensorKey("1D", "thermostat_signal", None, "enum", None, 1, {0: "no_heat", 1: "heat"}),
    SensorKey("F6", "circuit1_calculated_temp", "°C", "temperature", "measurement", 10),
    # Circuit 2 (mixed circuit, e.g. underfloor). Keys from get_defs menu "Circuit 2".
    SensorKey("20", "circuit2_temp", "°C", "temperature", "measurement", 10, requires="1C"),
    SensorKey("21", "circuit2_preset_temp", "°C", "temperature", "measurement", 1, requires="1C"),
    SensorKey("FB", "circuit2_calculated_temp", "°C", "temperature", "measurement", 10,
              requires="1C"),
    SensorKey("22", "circuit2_pump", None, "enum", None, 1, {0: "off", 1: "on"}, requires="1C"),
    SensorKey("24", "circuit2_mixer_valve", "%", None, "measurement", 10, requires="1C"),
    SensorKey("3", "hydraulic_scheme", None, "enum", None, 1,
              {0: "direct", 1: "buffer", 2: "low_loss_header"}, diagnostic=True),
    SensorKey("4D", "controller_fw", divisor=None, diagnostic=True),
    SensorKey("4C", "ecotouch_fw", divisor=None, diagnostic=True),
)


@dataclass(frozen=True)
class SelectKey:
    key: str  # p.prw key
    tkey: str
    options: dict[int, str]
    service: bool = False
    requires: str | None = None


SELECTS: tuple[SelectKey, ...] = (
    SelectKey("E", "hp_mode", {0: "off", 1: "on", 2: "schedule"}),
    SelectKey("D", "season_mode", {0: "winter", 1: "auto", 2: "summer"}),
    SelectKey("13", "circuit1_mode", {0: "schedule", 1: "off", 2: "day", 3: "night"}),
    SelectKey("1C", "circuit2_mode", {0: "schedule", 1: "off", 2: "day", 3: "night"}),
    SelectKey("32", "dhw_mode", {0: "off", 1: "on", 2: "schedule"}),
    SelectKey("96", "circuit1_regulation", {0: "fixed", 1: "weather"}, service=True),
    SelectKey("A6", "circuit2_regulation", {0: "fixed", 1: "weather"}, service=True, requires="1C"),
)


@dataclass(frozen=True)
class NumberKey:
    key: str
    tkey: str
    min: float
    max: float
    step: float
    divisor: int
    unit: str | None = "°C"
    service: bool = False
    requires: str | None = None


NUMBERS: tuple[NumberKey, ...] = (
    NumberKey("14", "circuit1_day_temp", 10, 35, 0.1, 10),
    NumberKey("15", "circuit1_night_temp", 10, 35, 0.1, 10),
    NumberKey("11", "fixed_flow_temp", 24, 75, 1, 1),
    NumberKey("12", "circuit1_hysteresis", 0, 5, 0.1, 10),
    # Weather compensation. The controller shows one of the curve keys depending on the
    # circuit type, so only the one present in p.prw becomes an entity.
    NumberKey("16", "circuit1_curve", 0, 4, 0.1, 10, None),
    NumberKey("17", "circuit1_curve", 0, 4, 0.1, 10, None),
    NumberKey("18", "circuit1_curve_shift", -20, 20, 1, 1),
    NumberKey("1D", "circuit2_day_temp", 10, 35, 0.1, 10),
    NumberKey("1E", "circuit2_night_temp", 10, 35, 0.1, 10),
    NumberKey("1A", "circuit2_fixed_flow_temp", 24, 75, 1, 1),
    NumberKey("1B", "circuit2_hysteresis", 0, 5, 0.1, 10),
    NumberKey("1F", "circuit2_curve", 0, 4, 0.1, 10, None),
    NumberKey("20", "circuit2_curve", 0, 4, 0.1, 10, None),
    NumberKey("21", "circuit2_curve", 0, 4, 0.1, 10, None),
    NumberKey("22", "circuit2_curve_shift", -20, 20, 1, 1),
    NumberKey("2E", "dhw_target", 35, 65, 1, 1),
    NumberKey("2F", "dhw_hysteresis", 5, 18, 1, 1),
    # Installer settings; the controller also reports its own limits for these.
    NumberKey("76", "dhw_flow_correction", 0, 20, 1, 1, service=True),
    NumberKey("77", "circuit_flow_correction", 0, 20, 1, 1, service=True),
    NumberKey("7F", "circuit_critical_ignore_time", 0, 10, 1, 1, "min", service=True),
    NumberKey("71", "summer_start_temp", 17, 30, 1, 1, service=True),
    NumberKey("72", "winter_start_temp", 0, 19, 1, 1, service=True),
    NumberKey("9A", "circuit1_night_flow_reduction", 0, 20, 1, 1, service=True),
    NumberKey("9E", "circuit1_room_correction", 0, 10, 0.1, 10, None, service=True),
    NumberKey("AB", "circuit2_night_flow_reduction", 0, 20, 1, 1, service=True, requires="1C"),
    NumberKey("B6", "circuit2_room_correction", 0, 10, 0.1, 10, None, service=True, requires="1C"),
)


@dataclass(frozen=True)
class SwitchKey:
    """A yes/no setting. The controller uses 0 = yes, 1 = no."""
    key: str
    tkey: str
    service: bool = True
    requires: str | None = None


# Installer settings behind the service password (get_defs "menu_service"). Left out on
# purpose, because a wrong value can stop the heating or damage something: hydraulic
# scheme, heat pump lock, defrost, reboot, circuit and hot water support, screed drying,
# heaters, additional heat source, mixer tuning, flow and power meters.
SWITCHES: tuple[SwitchKey, ...] = (
    SwitchKey("9F", "circuit1_pump_blockade"),
    SwitchKey("B7", "circuit2_pump_blockade", requires="1C"),
    SwitchKey("8E", "heating_off_during_dhw"),
)

SERVICE_KEYS = frozenset(s.key for s in (*SELECTS, *NUMBERS, *SWITCHES) if s.service)
SERVICE_TKEYS = {
    "select": tuple(s.tkey for s in SELECTS if s.service),
    "number": tuple(s.tkey for s in NUMBERS if s.service),
    "switch": tuple(s.tkey for s in SWITCHES if s.service),
}

DHW_SCHEDULE_KEY = "1"  # 7 days x 48 half-hour slots
DHW_BOOST_KEY = "30"  # 0 = boost on, 1 = off
