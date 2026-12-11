---
title: Vibration and Thermal Troubleshooting Guide
doc_type: guide
---

> Plant-wide reference written for the FactoryMind demo.

# Vibration and Thermal Troubleshooting Guide

## Reading vibration levels
Vibration is measured as RMS velocity in mm/s at the bearing housings. As a general rule for rigidly mounted machines:
below 2.8 mm/s is good, 2.8–4.5 mm/s is acceptable, 4.5–7.1 mm/s needs planned attention, and above 7.1 mm/s risks
damage. Always compare with the machine's own normal level: a doubling of vibration from its own baseline matters
more than the absolute number. Screw compressors normally run higher than pumps and motors.

## Telling faults apart by their signature

### Bearing defect
- Vibration rises gradually (hours to weeks), and the rise accelerates as damage spreads.
- Short, sharp impact spikes appear on top of the trend as rolling elements hit damaged races.
- Temperature at the affected bearing rises slowly, usually 5–15 °C.
- Current is mostly unchanged.

### Misalignment
- Vibration is elevated and oscillates with load or speed instead of rising smoothly.
- Current rises slightly (around 5%) because the coupling is fighting the misalignment.
- Coupling elements wear quickly (rubber dust under the guard).

### Imbalance
- Vibration is high but steady, at running speed, and does not trend upward quickly.

### Cooling failure (overheating)
- Temperature climbs steadily with little or no change in vibration.
- Current increases slightly as winding resistance rises with temperature.
- Check the cooling path first: fans, fins, oil coolers, room ventilation.

### Electrical fault
- Current increases sharply and becomes noisy or erratic.
- Speed drops slightly under load; temperature follows the current upward.
- Look for loose terminals, failing contactors, supply imbalance or insulation breakdown.

### Sensor fault (not a machine fault)
- Readings drop out (missing values) or freeze at one value while other signals stay normal.
- A physically impossible jump (for example, temperature changing 20 °C in one second) is almost always the sensor.
- Confirm with a handheld instrument before taking the machine out of service.

## Combined symptoms quick table
| Vibration | Temperature | Current | Speed | Most likely cause |
|---|---|---|---|---|
| Rising + spikes | Slow rise | Normal | Normal | Bearing wear |
| Oscillating | Normal | Slightly up | Normal | Misalignment |
| Normal | Steady climb | Slightly up | Normal | Cooling failure |
| Normal | Rise | Surging, noisy | Drops | Electrical fault |
| Normal | Missing/frozen | Normal | Normal | Temperature sensor fault |

## Escalation rules
- Warning limit: create a work order, schedule the repair within 48 hours, increase monitoring.
- Critical limit: notify the shift supervisor immediately; stop the machine within 15 minutes unless the supervisor
  approves a controlled run-down; switch to standby equipment where available.
- Sensor fault: create a low-priority instrument work order; do not stop the machine on sensor data alone.
