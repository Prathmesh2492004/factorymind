"""Baseline hygiene: data around anomalies must never be learned as "normal"."""

import asyncio
import time
from datetime import datetime, timezone

import numpy as np

from app.anomaly.detectors import compute_baseline
from app.anomaly.monitor import EXCLUDE_AFTER_S, EXCLUDE_BEFORE_S, Monitor, healthy_mask

NOW = 10_000.0
T = np.arange(NOW - 960, NOW + 1, 1.0)


def test_mask_is_baseline_window_without_anomalies():
    mask = healthy_mask(T, NOW, [])
    assert mask.sum() == 780                       # 15 min ago .. 2 min ago
    assert T[mask].min() > NOW - 900 and T[mask].max() <= NOW - 120


def test_resolved_anomaly_period_is_excluded_with_margins():
    start, end = NOW - 700, NOW - 500
    mask = healthy_mask(T, NOW, [(start, end)])
    excluded = T[(T >= start - EXCLUDE_BEFORE_S) & (T <= end + EXCLUDE_AFTER_S)]
    assert not np.isin(excluded, T[mask]).any()
    assert mask.sum() == 780 - len(excluded)


def test_open_anomaly_excludes_up_to_now():
    mask = healthy_mask(T, NOW, [(NOW - 400, None)])
    assert T[mask].max() < NOW - 400 - EXCLUDE_BEFORE_S


def test_restart_during_fault_does_not_learn_the_fault():
    # Regression: the backend restarted while a bearing fault had run for 10 minutes. The new
    # baseline was learned from faulty data, so after the repair the healthy pump looked
    # "7.8σ below normal" and the false alarm could never clear.
    rng = np.random.default_rng(1)
    vib = 2.2 + rng.normal(0, 0.09, T.size)
    fault = (T >= NOW - 800) & (T < NOW - 150)
    vib[fault] = 8.0 + rng.normal(0, 0.3, fault.sum())
    windows = [(NOW - 780, NOW - 160)]  # anomaly opened ~20 s after the fault began; closed at restart

    naive = compute_baseline(vib[healthy_mask(T, NOW, [])])
    assert naive is not None and naive.mean > 5      # the bug: "normal" is the fault

    safe = compute_baseline(vib[healthy_mask(T, NOW, windows)])
    assert safe is None                              # not enough healthy data yet: learn nothing


# ---------- restarts: the baseline must come from one continuous run ----------
# The simulator starts again at another point of its load cycle. If the baseline mixes readings
# from before and after a restart, 600 readings can still miss part of the normal range, and a
# healthy machine then raises a false alarm (seen on the live site on 11 December 2026).
RESTART = NOW - 450.0


def _two_quiet_runs() -> np.ndarray:
    """Healthy current of a fan: both runs are near the low point of the load cycle."""
    rng = np.random.default_rng(7)
    age = np.where(T < RESTART, T - (RESTART - 450), T - RESTART)
    load = 0.5 + 0.5 * np.sin(age / 95.0 + 3.4)
    return 7 * (0.9 + 0.2 * load) + rng.normal(0, 0.02, T.size)


def test_readings_before_a_restart_are_not_used():
    mask = healthy_mask(T, NOW, [], since=RESTART)
    assert mask.any()
    assert T[mask].min() >= RESTART
    assert T[mask].max() <= NOW - 120

    values = _two_quiet_runs()
    assert compute_baseline(values[healthy_mask(T, NOW, [])]) is not None   # the bug: a mixed baseline
    assert compute_baseline(values[mask]) is None                          # one run, still too short: wait


def test_monitor_learns_nothing_until_the_new_run_is_long_enough(monkeypatch):
    machine = {"id": "fan-1", "temp_warn": 60, "temp_crit": 75, "vib_warn": 4.5, "vib_crit": 7.1,
               "current_warn": 10, "current_crit": 13}
    mon = Monitor(None, {"fan-1": machine})     # no database needed: nothing is wrong, so nothing is saved
    current = _two_quiet_runs()
    for t, c in zip(T, current):
        noise = 0.05 * np.sin(t * 12.9)
        mon.add("fan-1", datetime.fromtimestamp(t, timezone.utc),
                {"temperature": 41 + noise, "vibration": 2 + noise, "current": c, "rpm": 960 + noise})
    monkeypatch.setattr("app.anomaly.monitor.time.time", lambda: NOW)

    mon.note_restart(RESTART)
    asyncio.run(mon.evaluate_all())
    assert mon.baselines == {}


def test_simulator_restart_message_reaches_the_monitor():
    from app.ingest import Ingestor

    class FakePool:
        async def execute(self, *args):
            return "UPDATE 0"

    mon = Monitor(None, {})
    ingestor = Ingestor(FakePool())
    ingestor.on_restart = mon.note_restart
    before = time.time()
    asyncio.run(ingestor.handle_payload("factory/sim/online", {"machines": []}))
    assert before <= mon.run_started <= time.time()   # wall-clock time, like the readings
