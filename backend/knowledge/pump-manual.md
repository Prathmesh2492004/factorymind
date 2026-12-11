---
title: FM-CP200 Centrifugal Coolant Pump: Operation and Maintenance Manual
doc_type: manual
machine_type: pump
---

> Fictional equipment documentation created for the FactoryMind demo.

# FM-CP200 Centrifugal Coolant Pump

## Overview
The FM-CP200 is a single-stage, end-suction centrifugal pump that circulates machine coolant on production Line A.
Installed units: Coolant Pump 1 (pump-1) and Coolant Pump 2 (pump-2).

## Specifications
- Motor: 7.5 kW, 415 V, 3-phase, 2-pole, direct coupled through a flexible jaw coupling
- Rated speed: 2950 rpm
- Rated current: 14 A (full load), 12–16 A normal operating band depending on flow demand
- Normal bearing housing temperature: 52–60 °C
- Normal vibration: 1.8–2.6 mm/s RMS at the drive-end bearing housing
- Bearings: drive end 6309-2Z (part FM-B-6309), non-drive end 6307-2Z (part FM-B-6307)
- Mechanical seal: part FM-S-CP200, cartridge type

## Operating Limits
| Parameter | Warning | Critical (stop) |
|---|---|---|
| Bearing housing temperature | 70 °C | 85 °C |
| Vibration (RMS) | 4.5 mm/s | 7.1 mm/s |
| Motor current | 18 A | 22 A |

Above a critical limit, stop the pump within 15 minutes and switch the line to the standby pump.

## Failure Modes

### Bearing wear
Symptoms: vibration rises gradually over hours or days, often with short impact spikes; a slow rise in bearing
housing temperature (5–15 °C above normal); a grinding or rumbling noise at the drive end.
Common causes: lubricant breakdown, coolant ingress through a worn seal, misalignment, running beyond service life
(typical bearing life on this pump is 20,000 hours).
Diagnosis: confirm the vibration rise is at the drive end; check for high-frequency impact spikes; feel and listen at
the housing; check for coolant traces around the seal.
Corrective action: replace both bearings as a set (FM-B-6309 and FM-B-6307). Inspect the mechanical seal and replace if
weeping. Re-check coupling alignment after reassembly. Estimated repair time: 3 hours, two technicians.

### Cavitation
Symptoms: noisy, erratic vibration, fluctuating current, a crackling sound like gravel in the casing.
Common causes: clogged suction strainer, low coolant tank level, suction valve partly closed.
Corrective action: clean the suction strainer (part FM-F-STR40), restore tank level, fully open the suction valve.
Estimated repair time: 45 minutes.

### Mechanical seal leak
Symptoms: visible coolant at the seal area; later, bearing problems if coolant reaches the bearings.
Corrective action: replace cartridge seal FM-S-CP200. Estimated repair time: 2 hours.

### Motor overheating
Symptoms: steady temperature rise with slightly higher current, vibration normal.
Common causes: blocked motor cooling fins, failed motor cooling fan, high ambient temperature, overloading from a
closed discharge valve.
Corrective action: clean cooling fins, check the motor fan cover and fan, verify discharge valve position.

### Shaft misalignment
Symptoms: elevated vibration that oscillates with load, slight current increase, coupling element wear (rubber dust
under the coupling guard).
Corrective action: laser-align pump and motor shafts to within 0.05 mm offset; replace coupling spider FM-C-JAW28 if worn.
Estimated repair time: 1.5 hours.

## Preventive Maintenance Schedule
- Weekly: check for leaks and unusual noise; record vibration and temperature.
- Every 3 months: grease bearings with 12 g of lithium-complex grease (FM-L-LCX2) per bearing.
- Every 6 months: check coupling alignment and condition.
- Every 20,000 operating hours: replace bearings and mechanical seal.

## Safety
Always apply lockout/tagout (LOTO) at the motor isolator before any work. Close suction and discharge valves and drain
the casing before opening the pump. Coolant may be hot: allow 30 minutes to cool.
