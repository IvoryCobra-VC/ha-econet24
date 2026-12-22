"""The recommender may only give figures near temperatures it has seen."""
from __future__ import annotations

import pytest

from custom_components.econet24_cloud.recommender import _analyse

HOUR = 3600


def run(outs, flow_of, target=18.0):
    """One steady heating hour per outdoor temperature, rooms exactly on target."""
    series = {k: [] for k in ("out", "flow", "ret", "valve", "comp", "room")}
    for i, out in enumerate(outs):
        flow = flow_of(out)
        for k, v in (("out", out), ("flow", flow), ("ret", flow - 5), ("valve", "heating"),
                     ("comp", 40), ("room", target)):
            series[k].append({"last_changed": float((i + 1) * HOUR), "state": str(v)})
    return _analyse(series, float(HOUR), float((len(outs) + 1) * HOUR), list(series), target, ["room"], None,
                    "out", "flow", "ret", None, None, "valve", "comp")


def test_no_figures_far_outside_the_seen_range():
    outs = [4 + (i % 9) for i in range(45)]  # 4 to 12 °C
    text, attrs = run(outs, lambda o: 65 - 2.5 * (o - 4))
    assert "flow_at_-3C" not in attrs and "flow_at_0C" not in attrs
    assert attrs["flow_at_5C"] == pytest.approx(62.5, abs=0.2)
    assert "-3 °C" not in text
    assert text.startswith("62.5 °C @ 5 °C")


def test_cold_figures_once_it_has_been_cold():
    outs = [-2 + (i % 13) for i in range(52)]
    text, attrs = run(outs, lambda o: 45 - o)
    assert attrs["flow_at_-3C"] == pytest.approx(48, abs=0.2)
    assert text.startswith("48.0 °C @ -3 °C, 35.0 °C @ 10 °C")


def test_never_above_what_the_controller_allows():
    outs = [(i % 9) for i in range(45)]
    _, attrs = run(outs, lambda o: 74 - 3 * o)
    assert max(v for k, v in attrs.items() if k.startswith("flow_at_")) == 75


def test_rising_curve_is_not_believed():
    """Noise can make the fit say warmer weather needs hotter water."""
    outs = [5 + (i % 6) for i in range(48)]
    _, attrs = run(outs, lambda o: 35 + o)
    assert attrs["slope_per_degC"] > 0
    assert attrs["method"].startswith("slope only")
