---
title: "Incident report IR-2026-052: Air Compressor 1 star-delta contactor failure"
doc_type: incident
machine_type: compressor
---

> Fictional incident report created for the FactoryMind demo.

# Incident report IR-2026-052: Air Compressor 1 star-delta contactor failure

## Summary
- Machine: Air Compressor 1 (compressor-1), Utility room
- Date: 21 November 2026
- Downtime: 2 hours; plant air pressure dropped below 5 bar and two lines paused
- Root cause: burnt main contactor contacts in the star-delta starter, causing a high-resistance connection on one phase

## What was observed
Motor current became noisy and rose from 38 A to 49 A over about 15 minutes, with spikes above 52 A. Motor speed fell
by around 2% under load. Discharge temperature rose by 7 °C. Vibration was normal. Operators reported the starter
panel humming loudly.

## Diagnosis
Surging, noisy current with a speed drop and normal vibration pointed to an electrical fault. A thermal camera showed
the main contactor at 110 °C on phase L2.

## Actions taken
1. Stopped the compressor and applied LOTO at the main isolator; depressurised the receiver.
2. Replaced the main, delta and star contactors as a set (FM-K-65A).
3. Re-terminated the L2 supply cable and torqued all panel terminals.
4. Restart: current 37 A, stable; thermal image normal after one hour.

## Lessons learned
- Contactor contacts had not been inspected for over two years; added a yearly thermal survey of the starter panel.
- Because there is no standby compressor, an early electrical alert should trigger a controlled shutdown at the
  next break instead of running to failure.
- Keep one FM-K-65A contactor set in stores.
