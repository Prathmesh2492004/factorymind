---
title: "Incident report IR-2026-031: Coolant Pump 2 drive-end bearing failure"
doc_type: incident
machine_type: pump
---

> Fictional incident report created for the FactoryMind demo.

# Incident report IR-2026-031: Coolant Pump 2 drive-end bearing failure

## Summary
- Machine: Coolant Pump 2 (pump-2), Line A
- Date: 14 August 2026
- Downtime: 3.5 hours (Line A ran on Coolant Pump 1 as standby, no production loss)
- Root cause: drive-end bearing (6309-2Z) failure caused by coolant ingress from a weeping mechanical seal

## What was observed
Vibration on pump-2 rose from its normal 2.2 mm/s to 3.4 mm/s over about two days, with intermittent impact spikes
above 6 mm/s. Bearing housing temperature rose from 56 °C to 66 °C. Current stayed at 14 A. The warning limit of
4.5 mm/s was crossed on the third morning.

## Diagnosis
The rising vibration with impact spikes and a slow temperature rise matched a bearing defect. The technician heard a
rumble at the drive end and found coolant residue below the seal.

## Actions taken
1. Switched Line A to Coolant Pump 1.
2. LOTO applied; pump drained.
3. Replaced both bearings (FM-B-6309, FM-B-6307) and the mechanical seal (FM-S-CP200).
4. Laser-aligned the coupling (offset was 0.12 mm, corrected to 0.03 mm).
5. Test run: vibration 2.0 mm/s, temperature 55 °C after one hour.

## Lessons learned
- The seal had been weeping for weeks; seal checks were added to the weekly inspection round.
- The early rise in vibration (about 1.5x baseline) was visible 36 hours before the warning limit. Earlier detection
  would have allowed the repair to be planned for a shift change.
- Keep one set of FM-B-6309 / FM-B-6307 bearings and one FM-S-CP200 seal in stores at all times.
