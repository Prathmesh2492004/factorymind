"""Detector tests on synthetic signals shaped like the simulator's data.

The healthy signals include the same slow load cycle the simulator uses, so the
false-positive test is meaningful: normal load swings must never raise alarms.
"""

import math

import numpy as np
import pytest

from app.anomaly.detectors import MetricSpec, compute_baseline, evaluate_metric

rng = np.random.default_rng(42)

TEMP = MetricSpec("temperature", "Temperature", "°C", 1, warn=70, crit=85)
VIB = MetricSpec("vibration", "Vibration", "mm/s", 2, warn=4.5, crit=7.1)
CURRENT = MetricSpec("current", "Current", "A", 1, warn=18, crit=22)
RPM = MetricSpec("rpm", "Speed", "rpm", 0)

BASELINE_FROM, BASELINE_TO = 900, 120   # seconds before "now", same as the monitor


def healthy(kind: str, seconds: int, phase: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    t = np.arange(seconds, dtype=float)
    load = 0.5 + 0.5 * np.sin(t / 95.0 + phase)
    if kind == "temperature":
        v = 55 + 4 * load + rng.normal(0, 0.25, seconds)
    elif kind == "vibration":
        v = 2.2 * (1 + 0.05 * load) + rng.normal(0, 2.2 * 0.04, seconds)
    elif kind == "current":
        v = 14 * (0.9 + 0.2 * load) + rng.normal(0, 14 * 0.015, seconds)
    else:
        v = 2950 + rng.normal(0, 2950 * 0.002, seconds)
    return t, v


def evaluate_at(spec, t, v, now):
    """Evaluate exactly like the monitor does at time `now` (only data up to now is visible)."""
    seen = t <= now
    t, v = t[seen], v[seen]
    base_mask = (t > now - BASELINE_FROM) & (t <= now - BASELINE_TO)
    return evaluate_metric(spec, t, v, now, compute_baseline(v[base_mask]))


def first_finding(spec, t, v, start, stop, step=5):
    for now in range(start, stop, step):
        f = evaluate_at(spec, t, v, float(now))
        if f is not None:
            return now, f
    return None, None


@pytest.mark.parametrize("spec", [TEMP, VIB, CURRENT, RPM])
@pytest.mark.parametrize("phase", [0.0, 1.5, 3.0, 4.5])
def test_healthy_load_cycle_raises_no_alarms(spec, phase):
    # Evaluate from start-up (including warm-up) through 40 minutes of healthy running.
    t, v = healthy(spec.key, 2400, phase)
    now, finding = first_finding(spec, t, v, 30, 2400)
    assert finding is None, f"false positive at t={now}: {finding}"


def test_baseline_waits_for_a_full_load_cycle():
    # Regression: a baseline learned from 4 minutes saw only half the load cycle,
    # so the other half was flagged as a 5.8σ current drop.
    _, v = healthy("current", 300)
    assert compute_baseline(v) is None
    _, v = healthy("current", 700)
    assert compute_baseline(v) is not None


def test_bearing_wear_detected_before_warning_limit():
    t, v = healthy("vibration", 1500)
    fault_start, ramp = 900, 600
    s = np.clip((t - fault_start) / ramp, 0, 1)
    v = v + 2.2 * 2.5 * s ** 1.5
    now, finding = first_finding(VIB, t, v, fault_start, 1500)
    assert finding is not None
    assert finding.kind in {"statistical_shift", "trend"}
    assert v[int(now)] < VIB.warn, "should be caught while still below the warning limit"


def test_slow_overheating_produces_predictive_trend():
    t, v = healthy("temperature", 1600)
    fault_start = 900
    v = v + np.clip(t - fault_start, 0, None) * 0.02  # +1.2 °C per minute
    kinds = []
    for now in range(fault_start, 1600, 5):
        f = evaluate_at(TEMP, t, v, float(now))
        if f:
            kinds.append(f.kind)
            if f.kind == "trend":
                assert "projected to reach the warning limit" in f.message
                assert f.details["eta_seconds"] > 0
                break
    assert "trend" in kinds


def test_trend_on_extreme_level_is_critical():
    t, v = healthy("temperature", 1200)
    baseline = compute_baseline(v[:900])          # frozen healthy baseline, as the monitor keeps it
    v[-180:] = 60 + np.arange(180) * 0.04 + rng.normal(0, 0.1, 180)   # far above baseline and climbing
    f = evaluate_metric(TEMP, t, v, 1199.0, baseline)
    assert f.kind == "trend" and f.severity == "critical" and f.details["z"] >= 6


def test_limit_breach_is_critical_above_crit():
    t, v = healthy("vibration", 900)
    v[-20:] = 8.0 + rng.normal(0, 0.1, 20)
    f = evaluate_at(VIB, t, v, 899.0)
    assert f.kind == "limit_breach" and f.severity == "critical"


def test_single_spike_does_not_breach():
    t, v = healthy("vibration", 900)
    v[-1] = 9.0   # one impact spike, averaged out over 10 s
    f = evaluate_at(VIB, t, v, 899.0)
    assert f is None or f.kind != "limit_breach"


def test_sensor_dropout():
    t, v = healthy("temperature", 900)
    idx = np.arange(840, 900)
    v[idx[::3]] = np.nan
    f = evaluate_at(TEMP, t, v, 899.0)
    assert f.kind == "sensor_fault" and f.details["failure"] == "dropout"


def test_sensor_stuck():
    t, v = healthy("temperature", 900)
    v[850:900:2] = 57.31
    f = evaluate_at(TEMP, t, v, 899.0)
    assert f.kind == "sensor_fault" and f.details["failure"] == "stuck"


def test_rpm_drop_flagged_as_shift_below():
    t, v = healthy("rpm", 900)
    v[-40:] -= 2950 * 0.03
    f = evaluate_at(RPM, t, v, 899.0)
    assert f.kind == "statistical_shift" and f.details["z"] < 0 and "below" in f.message


def test_no_baseline_during_warmup_only_limits_apply():
    t, v = healthy("vibration", 120)
    v[-30:] += 1.0  # big shift, but no baseline yet
    assert evaluate_at(VIB, t, v, 119.0) is None
    v[-15:] = 5.0 + rng.normal(0, 0.05, 15)
    assert evaluate_at(VIB, t, v, 119.0).kind == "limit_breach"


def test_messages_are_plain_english():
    t, v = healthy("vibration", 900)
    v[-30:] += 1.0
    f = evaluate_at(VIB, t, v, 899.0)
    assert f.message.startswith("Vibration is") and "σ above normal" in f.message
    assert not math.isnan(f.details["z"])
