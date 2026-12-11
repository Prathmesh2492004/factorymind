---
title: "Incident report IR-2026-044: Conveyor Motor 1 overheating trip"
doc_type: incident
machine_type: motor
---

> Fictional incident report created for the FactoryMind demo.

# Incident report IR-2026-044: Conveyor Motor 1 overheating trip

## Summary
- Machine: Conveyor Motor 1 (motor-1), Line B
- Date: 9 October 2026
- Downtime: 1 hour 40 minutes, Line B stopped (no standby conveyor)
- Root cause: cracked cooling fan blade; fan partly detached from the shaft, airflow reduced by about 70%

## What was observed
Frame temperature rose steadily from 63 °C to 95 °C over roughly 40 minutes, at about 0.8 °C per minute. Current rose
from 24 A to 26 A. Vibration was unchanged at 1.4 mm/s. The thermal relay tripped the motor at 95 °C.

## Diagnosis
Steady temperature climb with normal vibration pointed to a cooling problem. Very weak airflow at the fan cover.
After removing the cover (with LOTO), the fan was found cracked and loose.

## Actions taken
1. LOTO applied; fan cover removed.
2. Replaced cooling fan (FM-FAN-IM15) and fan cover clamp.
3. Cleaned packaging film fragments from the cover inlet.
4. Restart: temperature stabilised at 64 °C after 30 minutes.

## Lessons learned
- The temperature trend was clear for over 20 minutes before the trip. A trend alert projecting time-to-limit would
  have allowed a controlled stop instead of a trip with product on the belt.
- Keep one FM-FAN-IM15 in stores (lead time from the supplier is 10 days).
- Added the fan cover inlet to the weekly cleaning checklist.
