---
title: Condition Monitoring Sensor Troubleshooting Guide
doc_type: guide
---

> Plant-wide reference written for the FactoryMind demo.

# Condition Monitoring Sensor Troubleshooting Guide

## Sensors installed
Each machine has a PT100 temperature probe on the drive-end bearing housing (or discharge line for the compressor),
a piezoelectric vibration sensor (velocity, mm/s RMS), a current transformer on one motor phase, and a speed sensor.
All sensors connect to an IoT gateway that publishes one reading per second per machine over MQTT.

## Dropouts (missing readings)
Symptoms: values intermittently missing for one sensor while the others keep reporting.
Common causes: loose M12 connector at the sensor, damaged cable (often near moving parts or hot surfaces), water in the
connector, gateway input card fault.
Fix: reseat and inspect the connector; check cable continuity; replace the cable (part FM-CBL-M12-5M); if all sensors
on one gateway drop out, check the gateway power supply and network first.

## Stuck or frozen values
Symptoms: one sensor repeats exactly the same value many times, or alternates between a frozen value and real readings.
Common causes: PT100 element open-circuit with the transmitter holding the last value, gateway firmware buffering
issue, sensor transmitter failure.
Fix: compare against a handheld thermometer; replace the PT100 probe (part FM-PT100-6MM) or the transmitter
(part FM-TX-420); reboot the gateway if several values are frozen at once.

## Calibration drift
Symptoms: a slow, steady offset compared with a reference instrument over months, without any change in other signals.
Fix: recalibrate yearly; replace probes that drift more than 2 °C.

## Important
A sensor fault is not a machine fault. Never stop production based on a single faulty sensor; verify with an
independent measurement first and raise an instrument work order.
