"""Baseline hygiene: data around anomalies must never be learned as "normal"."""

import numpy as np

from app.anomaly.detectors import compute_baseline
from app.anomaly.monitor import EXCLUDE_AFTER_S, EXCLUDE_BEFORE_S, healthy_mask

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
