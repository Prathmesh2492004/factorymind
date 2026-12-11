---
title: FM-IM15 Conveyor Drive Motor: Operation and Maintenance Manual
doc_type: manual
machine_type: motor
---

> Fictional equipment documentation created for the FactoryMind demo.

# FM-IM15 Conveyor Drive Motor

## Overview
The FM-IM15 is a totally enclosed fan-cooled (TEFC) induction motor driving the main conveyors on Line B through a
helical gearbox. Installed units: Conveyor Motor 1 (motor-1) and Conveyor Motor 2 (motor-2).

## Specifications
- Power: 15 kW, 415 V, 3-phase, 4-pole, insulation class F
- Rated speed: 1470 rpm
- Rated current: 24 A at full load; 21–27 A normal band as conveyor load changes
- Normal frame temperature: 58–66 °C
- Normal vibration: 1.1–1.8 mm/s RMS
- Bearings: drive end 6310-C3 (part FM-B-6310), non-drive end 6208-C3 (part FM-B-6208)
- Cooling fan: part FM-FAN-IM15; fan cover part FM-COV-IM15

## Operating Limits
| Parameter | Warning | Critical (stop) |
|---|---|---|
| Frame temperature | 80 °C | 95 °C |
| Vibration (RMS) | 2.8 mm/s | 4.5 mm/s |
| Motor current | 30 A | 36 A |

## Failure Modes

### Overheating
Symptoms: frame temperature climbs steadily over 10–60 minutes; current rises slightly (up to 10%); vibration stays
normal. The thermal protection relay trips at 95 °C.
Common causes: the cooling fan is broken or has come loose on the shaft; fan cover inlet blocked by dust or packaging
film; conveyor overloaded or jammed; a phase imbalance in the supply.
Diagnosis: check airflow at the fan cover by hand (with the motor running, never remove the cover); inspect the cover
inlet for blockage; compare current across the three phases (imbalance above 5% points to a supply issue).
Corrective action: clear the fan cover inlet; replace a cracked fan (FM-FAN-IM15); check the conveyor for jams;
call an electrician for phase imbalance. Estimated repair time: 1 hour for a fan replacement.

### Bearing wear
Symptoms: gradual vibration rise with impact spikes, temperature rise at the drive end, audible rumble.
Corrective action: replace both bearings (FM-B-6310, FM-B-6208). Estimated repair time: 4 hours, including motor
removal from the gearbox.

### Electrical faults
Symptoms: current surges and becomes erratic, small drop in speed under load, temperature rise, possible burning
smell.
Common causes: loose terminal connections, damaged supply cable, failing contactor, insulation breakdown in the stator
winding.
Diagnosis: thermal-camera the terminal box; tighten terminals to 4 Nm; insulation resistance test at 500 V DC (must be
above 100 MΩ; below 1 MΩ means the winding has failed).
Corrective action: re-terminate or replace the cable; replace the contactor (part FM-K-40A); rewind or replace the
motor if insulation has failed. Estimated repair time: 1–2 hours, or 1 day for motor replacement.

### Misalignment with the gearbox
Symptoms: vibration oscillating with conveyor load, axial vibration higher than radial, coupling wear.
Corrective action: laser-align the motor to the gearbox input shaft; replace the coupling element (FM-C-JAW38).

## Preventive Maintenance Schedule
- Weekly: clean the fan cover inlet; listen for bearing noise.
- Monthly: thermal image of the terminal box and frame.
- Every 4 months: grease drive-end bearing with 15 g of FM-L-LCX2.
- Yearly: insulation resistance test; check terminal torque.

## Safety
Apply LOTO at the motor control centre and verify zero voltage at the terminals before opening the terminal box.
Conveyors can move under gravity: lock the belt mechanically before working on the drive.
