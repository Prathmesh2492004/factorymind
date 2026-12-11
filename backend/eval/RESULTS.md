# Detector evaluation on the CWRU bearing dataset

Real accelerometer recordings of motor bearings with seeded defects, from the
[Case Western Reserve University Bearing Data Center](https://engineering.case.edu/bearingdatacenter).
Drive-end sensor, 12 kHz. The script turns each recording into a FactoryMind-style stream (one feature value
per 50 ms window), learns a baseline from healthy data and runs the unchanged production detectors
(`app/anomaly/detectors.py`). See `cwru_eval.py` for details.

Reproduce (about 28 MB of data, not in git):

```bash
mkdir -p data/cwru && cd data/cwru
for f in 97 98 105 118 130 209 222 234; do curl -sSfLO "https://engineering.case.edu/sites/default/files/$f.mat"; done
cd ../..
docker compose run --rm --no-deps -v ./backend/eval:/app/eval -v ./data:/data:ro backend \
  sh -c "pip install -q scipy && python -m eval.cwru_eval /data/cwru"
```

## Results

| Recording (CWRU, drive end, 0 hp unless noted) | Fault? | RMS detector: windows flagged | Kurtosis detector: windows flagged |
|---|---|---|---|
| Healthy, 0 hp (held out) | no | 0% (0/134 critical) | 0% (0/134 critical) |
| Healthy, 1 hp load (unseen) | no | 0% (0/777 critical) | 0% (0/777 critical) |
| Inner race 0.007" | yes | 100% (173/173 critical), first alarm after 1.50 s | 100% (173/173 critical), first alarm after 1.50 s |
| Ball 0.007" | yes | 100% (175/175 critical), first alarm after 1.50 s | 0% (0/175 critical) |
| Outer race 0.007" | yes | 100% (174/174 critical), first alarm after 1.50 s | 100% (174/174 critical), first alarm after 1.50 s |
| Inner race 0.021" | yes | 100% (174/174 critical), first alarm after 1.50 s | 100% (174/174 critical), first alarm after 1.50 s |
| Ball 0.021" | yes | 100% (174/174 critical), first alarm after 1.50 s | 45% (14/174 critical), first alarm after 2.00 s |
| Outer race 0.021" | yes | 100% (175/175 critical), first alarm after 1.50 s | 100% (175/175 critical), first alarm after 1.50 s |

**rms**: mean detection rate on fault recordings 100%, false-alarm rate on held-out healthy data 0%, fault recordings detected at all: 6/6.

**kurtosis**: mean detection rate on fault recordings 74%, false-alarm rate on held-out healthy data 0%, fault recordings detected at all: 5/6.

Baseline: first 60% of the healthy 0 hp recording (243 readings of 50 ms). Scored windows: every 30-reading window.

## What this does and doesn't show

- **Shows:** the same statistical detector that watches the simulated plant separates healthy from faulty real
  bearings with no tuning: every fault recording raised critical alarms within the first full window, and the
  held-out healthy data, including a load the baseline never saw, raised none.
- **Kurtosis alone misses ball faults** (0/175 windows for 0.007", 45% for 0.021"). Ball defects make weaker,
  irregular impacts. This is why the monitor combines detectors instead of relying on one feature.
- **Caveat:** CWRU faults are machined into the bearing (0.007" to 0.021" holes), so the change is abrupt and
  large. Detecting a fault is easy on this dataset; it does not measure *how early* slow wear is caught. A
  run-to-failure dataset (NASA IMS) would test that, but it is about 6 GB.
- One reading here is 50 ms of signal, so "first alarm after 1.50 s" means 30 readings: the shortest possible
  with a 30-reading window.
