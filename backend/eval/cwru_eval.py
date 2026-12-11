"""Evaluate FactoryMind's anomaly detectors on real bearing faults (CWRU Bearing Data Center).

The production detectors run on per-second telemetry. Here each CWRU recording (drive-end
accelerometer, 12 kHz, 0 hp load) becomes the same kind of stream: one feature value per
50 ms window, treated as one "reading". Two features:
  - RMS acceleration: what a simple vibration transmitter reports (FactoryMind's `vibration` metric)
  - kurtosis: how impulsive the signal is; bearing defects make sharp impacts

A baseline is learned from the first 60% of the healthy recording; the rest is held out to
measure false alarms. Every 30-reading window of each fault recording is then scored with the
unchanged `evaluate_metric` (z >= 4 warning, z >= 6 critical).

Usage (inside the backend container, data mounted at /data):
    python -m eval.cwru_eval /data/cwru
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.io import loadmat
from scipy.stats import kurtosis

from app.anomaly.detectors import SHIFT_WINDOW_S, Baseline, MetricSpec, evaluate_metric

FS = 12_000
WINDOW = 600            # 50 ms per feature value (~1.5 shaft revolutions at 1797 rpm)
TRAIN_FRACTION = 0.6

# file -> (label, fault location, defect diameter in inches); all at 0 hp motor load
FILES = {
    "97": ("Healthy", None, None),
    "105": ("Inner race 0.007\"", "inner race", 0.007),
    "118": ("Ball 0.007\"", "ball", 0.007),
    "130": ("Outer race 0.007\"", "outer race", 0.007),
    "209": ("Inner race 0.021\"", "inner race", 0.021),
    "222": ("Ball 0.021\"", "ball", 0.021),
    "234": ("Outer race 0.021\"", "outer race", 0.021),
}
# Extra check: healthy bearing at a different motor load (1 hp), never seen in training.
OTHER_LOAD = ("98", "Healthy, 1 hp load (unseen)")


def drive_end_signal(path: Path) -> np.ndarray:
    mat = loadmat(path)
    key = next(k for k in mat if k.endswith("_DE_time"))
    return mat[key].ravel().astype(float)


def features(signal: np.ndarray) -> dict[str, np.ndarray]:
    n = signal.size // WINDOW
    w = signal[: n * WINDOW].reshape(n, WINDOW)
    return {"rms": np.sqrt((w ** 2).mean(axis=1)), "kurtosis": kurtosis(w, axis=1, fisher=False)}


def baseline_of(values: np.ndarray) -> Baseline:
    # The production rule of 600 points exists to cover the simulator's 10-minute load cycle;
    # a CWRU recording has a constant load, so the shorter healthy segment is used as is.
    return Baseline(mean=float(values.mean()), std=max(float(values.std()), abs(float(values.mean())) * 0.005),
                    n=int(values.size))


@dataclass
class Score:
    windows: int
    flagged: int
    critical: int
    first_s: float | None   # seconds of signal until the first alarm

    @property
    def rate(self) -> float:
        return self.flagged / self.windows if self.windows else 0.0


def score(values: np.ndarray, baseline: Baseline, spec: MetricSpec) -> Score:
    t = np.arange(values.size, dtype=float)
    flagged = critical = 0
    first = None
    windows = 0
    for end in range(SHIFT_WINDOW_S, values.size + 1):
        now = float(end - 1)
        f = evaluate_metric(spec, t[:end], values[:end], now, baseline)
        windows += 1
        if f is not None:
            flagged += 1
            critical += f.severity == "critical"
            if first is None:
                first = end * WINDOW / FS
    return Score(windows, flagged, critical, first)


def main(data_dir: Path) -> str:
    healthy = features(drive_end_signal(data_dir / "97.mat"))
    split = int(healthy["rms"].size * TRAIN_FRACTION)
    specs = {"rms": MetricSpec("vibration", "Vibration RMS", "g", 3),
             "kurtosis": MetricSpec("vibration", "Kurtosis", "", 2)}
    baselines = {k: baseline_of(v[:split]) for k, v in healthy.items()}

    rows = []
    held_out = {k: score(v[split:], baselines[k], specs[k]) for k, v in healthy.items()}
    rows.append(("Healthy, 0 hp (held out)", False, held_out))
    other = features(drive_end_signal(data_dir / f"{OTHER_LOAD[0]}.mat"))
    rows.append((OTHER_LOAD[1], False, {k: score(other[k], baselines[k], specs[k]) for k in specs}))
    for fid, (label, _, _) in FILES.items():
        if fid == "97":
            continue
        feats = features(drive_end_signal(data_dir / f"{fid}.mat"))
        rows.append((label, True, {k: score(feats[k], baselines[k], specs[k]) for k in specs}))

    def cell(s: Score, faulty: bool) -> str:
        first = f", first alarm after {s.first_s:.2f} s" if faulty and s.first_s is not None else ""
        return f"{s.rate:.0%} ({s.critical}/{s.windows} critical){first}"

    lines = [
        "| Recording (CWRU, drive end, 0 hp unless noted) | Fault? | RMS detector: windows flagged | Kurtosis detector: windows flagged |",
        "|---|---|---|---|",
    ]
    for label, faulty, s in rows:
        lines.append(f"| {label} | {'yes' if faulty else 'no'} | {cell(s['rms'], faulty)} | {cell(s['kurtosis'], faulty)} |")

    faults = [r for r in rows if r[1]]
    for k in specs:
        recall = np.mean([r[2][k].rate for r in faults])
        fp = held_out[k].rate
        lines.append("")
        lines.append(f"**{k}**: mean detection rate on fault recordings {recall:.0%}, "
                     f"false-alarm rate on held-out healthy data {fp:.0%}, "
                     f"fault recordings detected at all: {sum(r[2][k].flagged > 0 for r in faults)}/{len(faults)}.")
    lines.append("")
    lines.append(f"Baseline: first {TRAIN_FRACTION:.0%} of the healthy 0 hp recording ({split} readings of "
                 f"{WINDOW / FS * 1000:.0f} ms). Scored windows: every {SHIFT_WINDOW_S}-reading window.")
    return "\n".join(lines)


if __name__ == "__main__":
    out = main(Path(sys.argv[1] if len(sys.argv) > 1 else "/data/cwru"))
    print(out)
