"""Explainable anomaly detectors for one metric of one machine.

All functions are pure (arrays in, findings out) so they are easy to unit test
and their output is plain English the agents can reason over in week 3.

Detectors, in order of precedence per metric:
  sensor_fault       readings missing or frozen: the data itself can't be trusted
  limit_breach       sustained value above the machine's warning / critical limit
  trend              steady rise that is already outside the normal envelope,
                     projected to hit the next limit soon (the "predictive" part)
  statistical_shift  recent level is far from the learned healthy baseline (z-score)
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

# Tunables, kept together so they can be documented and tuned.
SENSOR_WINDOW_S = 60
DROPOUT_RATIO = 0.2          # >= 20% missing readings in the last minute
STUCK_RATIO = 0.3            # >= 30% of readings share one exact value
LIMIT_WINDOW_S = 10          # average over 10 s so single spikes don't trigger
SHIFT_WINDOW_S = 30
SHIFT_Z_WARN = 4.0
SHIFT_Z_CRIT = 6.0
TREND_WINDOW_S = 180
TREND_MIN_R2 = 0.5
TREND_MIN_Z = 2.5            # must already be outside the normal envelope
TREND_HORIZON_S = 15 * 60    # only report if the limit is reached within 15 min
# The baseline must span at least one full load cycle (~10 min on this plant). A shorter one
# only sees part of the cycle, and the other part then looks like a shift (false alarm).
BASELINE_MIN_POINTS = 600
STD_FLOOR_RATIO = 0.005      # std never below 0.5% of the mean (avoids huge z on ultra-quiet signals)


@dataclass
class Baseline:
    mean: float
    std: float
    n: int


@dataclass
class Finding:
    kind: str
    metric: str
    severity: str            # warning | critical
    message: str
    details: dict = field(default_factory=dict)


@dataclass
class MetricSpec:
    key: str
    label: str
    unit: str
    digits: int
    warn: float | None = None
    crit: float | None = None


def compute_baseline(values: np.ndarray) -> Baseline | None:
    v = values[~np.isnan(values)]
    if v.size < BASELINE_MIN_POINTS:
        return None
    mean = float(v.mean())
    std = max(float(v.std()), abs(mean) * STD_FLOOR_RATIO, 1e-6)
    return Baseline(mean=mean, std=std, n=int(v.size))


def _fmt(spec: MetricSpec, value: float) -> str:
    return f"{value:.{spec.digits}f} {spec.unit}"


def _window(t: np.ndarray, v: np.ndarray, now: float, seconds: float) -> tuple[np.ndarray, np.ndarray]:
    mask = t > now - seconds
    return t[mask], v[mask]


def detect_sensor_fault(spec: MetricSpec, v: np.ndarray) -> Finding | None:
    if v.size < SENSOR_WINDOW_S // 2:
        return None
    missing = np.isnan(v)
    ratio = float(missing.mean())
    if ratio >= DROPOUT_RATIO:
        return Finding("sensor_fault", spec.key, "warning",
                       f"{spec.label} sensor dropping out: {ratio:.0%} of readings missing in the last minute",
                       {"failure": "dropout", "missing_ratio": round(ratio, 3)})
    present = v[~missing]
    if present.size >= 10:
        values, counts = np.unique(present, return_counts=True)
        top = int(counts.argmax())
        stuck_ratio = counts[top] / present.size
        if counts[top] >= 10 and stuck_ratio >= STUCK_RATIO:
            return Finding("sensor_fault", spec.key, "warning",
                           f"{spec.label} sensor appears stuck at {_fmt(spec, float(values[top]))} "
                           f"({stuck_ratio:.0%} identical readings)",
                           {"failure": "stuck", "stuck_value": float(values[top]), "stuck_ratio": round(float(stuck_ratio), 3)})
    return None


def detect_limit_breach(spec: MetricSpec, v_recent: np.ndarray) -> Finding | None:
    if spec.warn is None or spec.crit is None:
        return None
    v = v_recent[~np.isnan(v_recent)]
    if v.size < LIMIT_WINDOW_S // 2:
        return None
    level = float(v.mean())
    if level >= spec.crit:
        sev, name, limit = "critical", "critical", spec.crit
    elif level >= spec.warn:
        sev, name, limit = "warning", "warning", spec.warn
    else:
        return None
    return Finding("limit_breach", spec.key, sev,
                   f"{spec.label} at {_fmt(spec, level)}, above the {name} limit ({_fmt(spec, limit)})",
                   {"value": round(level, 4), "limit": limit, "limit_name": name})


def zscore(v_recent: np.ndarray, baseline: Baseline) -> tuple[float, float] | None:
    v = v_recent[~np.isnan(v_recent)]
    if v.size < SHIFT_WINDOW_S // 2:
        return None
    level = float(v.mean())
    return (level - baseline.mean) / baseline.std, level


def detect_shift(spec: MetricSpec, v_recent: np.ndarray, baseline: Baseline | None) -> Finding | None:
    if baseline is None:
        return None
    zs = zscore(v_recent, baseline)
    if zs is None:
        return None
    z, level = zs
    if abs(z) < SHIFT_Z_WARN:
        return None
    direction = "above" if z > 0 else "below"
    return Finding("statistical_shift", spec.key, "critical" if abs(z) >= SHIFT_Z_CRIT else "warning",
                   f"{spec.label} is {abs(z):.1f}σ {direction} normal "
                   f"({_fmt(spec, baseline.mean)} → {_fmt(spec, level)})",
                   {"z": round(z, 2), "value": round(level, 4), "baseline_mean": round(baseline.mean, 4),
                    "baseline_std": round(baseline.std, 4)})


def detect_trend(spec: MetricSpec, t: np.ndarray, v: np.ndarray, v_recent: np.ndarray,
                 baseline: Baseline | None) -> Finding | None:
    if baseline is None or spec.warn is None or spec.crit is None:
        return None
    mask = ~np.isnan(v)
    t, v = t[mask], v[mask]
    if v.size < TREND_WINDOW_S * 2 // 3:
        return None
    zs = zscore(v_recent, baseline)
    if zs is None or zs[0] < TREND_MIN_Z:
        return None

    slope, intercept = np.polyfit(t - t[-1], v, 1)   # value per second, fitted value at "now" = intercept
    if slope <= 0:
        return None
    fitted = slope * (t - t[-1]) + intercept
    ss_res = float(((v - fitted) ** 2).sum())
    ss_tot = float(((v - v.mean()) ** 2).sum()) or 1e-9
    r2 = 1 - ss_res / ss_tot
    if r2 < TREND_MIN_R2:
        return None

    now_value = float(intercept)
    if now_value < spec.warn:
        limit, name = spec.warn, "warning"
    elif now_value < spec.crit:
        limit, name = spec.crit, "critical"
    else:
        return None
    eta = (limit - now_value) / slope
    if eta > TREND_HORIZON_S:
        return None
    minutes = max(1, round(eta / 60))
    per_min = slope * 60
    # A trend replaces a shift for the same metric, so it must not downgrade an already extreme level.
    severity = "critical" if zs[0] >= SHIFT_Z_CRIT else "warning"
    return Finding("trend", spec.key, severity,
                   f"{spec.label} rising {per_min:.{spec.digits + 1}f} {spec.unit}/min, projected to reach the "
                   f"{name} limit ({_fmt(spec, limit)}) in ~{minutes} min",
                   {"slope_per_min": round(per_min, 5), "r2": round(r2, 3), "eta_seconds": round(eta),
                    "target_limit": limit, "limit_name": name, "z": round(zs[0], 2), "value": round(now_value, 4)})


def evaluate_metric(spec: MetricSpec, t: np.ndarray, v: np.ndarray, now: float,
                    baseline: Baseline | None) -> Finding | None:
    """Run all detectors for one metric and return the single most relevant finding."""
    _, v_sensor = _window(t, v, now, SENSOR_WINDOW_S)
    if (f := detect_sensor_fault(spec, v_sensor)) is not None:
        return f
    _, v_limit = _window(t, v, now, LIMIT_WINDOW_S)
    if (f := detect_limit_breach(spec, v_limit)) is not None:
        return f
    _, v_shift = _window(t, v, now, SHIFT_WINDOW_S)
    t_trend, v_trend = _window(t, v, now, TREND_WINDOW_S)
    if (f := detect_trend(spec, t_trend, v_trend, v_shift, baseline)) is not None:
        return f
    return detect_shift(spec, v_shift, baseline)
