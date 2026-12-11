---
title: FM-RS22 Rotary Screw Air Compressor: Operation and Maintenance Manual
doc_type: manual
machine_type: compressor
---

> Fictional equipment documentation created for the FactoryMind demo.

# FM-RS22 Rotary Screw Air Compressor

## Overview
The FM-RS22 is an oil-injected rotary screw compressor supplying 7 bar compressed air to the whole plant from the
Utility room. Installed unit: Air Compressor 1 (compressor-1). There is no standby compressor: plan shutdowns for the
weekend shift where possible.

## Specifications
- Motor: 22 kW, 415 V, 3-phase, belt driven
- Motor speed: 1780 rpm
- Rated current: 38 A; normal band 34–42 A depending on air demand
- Normal oil/air discharge temperature: 72–80 °C
- Normal vibration: 3.5–4.5 mm/s RMS (screw compressors run with higher vibration than pumps)
- Drive belts: set of 3, part FM-BLT-SPA1250
- Oil: synthetic compressor oil, 9 litres, part FM-L-SC46
- Oil filter FM-F-OIL22, air/oil separator FM-F-SEP22, intake filter FM-F-AIR22

## Operating Limits
| Parameter | Warning | Critical (stop) |
|---|---|---|
| Discharge temperature | 90 °C | 105 °C |
| Vibration (RMS) | 7.1 mm/s | 11.2 mm/s |
| Motor current | 45 A | 52 A |

## Failure Modes

### High discharge temperature (overheating)
Symptoms: discharge temperature rising steadily, current slightly higher, vibration normal.
Common causes (in order of likelihood): clogged oil cooler fins; low oil level; blocked oil filter; failed
thermostatic valve; high room temperature with poor ventilation.
Diagnosis: check oil level in the sight glass; inspect cooler fins; check the oil filter differential pressure indicator.
Corrective action: blow out the cooler with compressed air from the inside out; top up oil; replace oil filter
(FM-F-OIL22); replace thermostatic valve (FM-V-THERMO). Estimated repair time: 30 minutes to 2 hours.

### Belt slip and belt wear
Symptoms: speed drops slightly under load, squealing at start-up, black belt dust.
Corrective action: re-tension or replace the full belt set (FM-BLT-SPA1250). Always replace all three belts together.

### Air-end bearing wear
Symptoms: vibration rising with impact spikes, discharge temperature rising, metallic noise from the screw block.
This is a serious failure: the screw air-end may seize.
Corrective action: stop the compressor at the critical vibration limit. Air-end bearing replacement is a specialist
job (vendor service, 1–2 days). Arrange a rental compressor.

### Electrical faults
Symptoms: current surges and noisy current, speed drop, temperature rise; star-delta starter chattering.
Common causes: loose connections in the starter panel, failing star-delta contactor, supply voltage dips.
Corrective action: tighten panel connections, replace contactors (FM-K-65A set), log supply voltage.

### Motor/air-end misalignment (pulley misalignment)
Symptoms: oscillating vibration, uneven belt wear, slight current increase.
Corrective action: laser-align pulleys, replace belts if edges are worn.

## Preventive Maintenance Schedule
- Daily: check oil level and drain condensate.
- Every 2,000 hours: replace oil filter and intake filter; check belts.
- Every 4,000 hours: change oil, replace separator.
- Every 24,000 hours: air-end bearing overhaul (vendor).

## Safety
Isolate electrically (LOTO) AND depressurise: close the outlet valve and wait for the internal pressure gauge to read
0 bar before opening any oil or air connection. Oil may be above 80 °C.
