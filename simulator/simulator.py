"""
FactoryMind machine simulator.

Pretends to be a small factory floor: every tick, each machine publishes one
telemetry reading over MQTT, exactly like a real ESP32/PLC gateway would.

Topics
  publish   factory/<machine_id>/telemetry   {"machine_id", "ts", "temperature", "vibration", "current", "rpm"}
  publish   factory/sim/online               sent once at start-up (backend resets active faults)
  subscribe factory/control/inject           {"machine_id", "fault_type", "ramp_seconds"}
  subscribe factory/control/clear            {"machine_id"}

Faults ramp up gradually (severity 0 -> 1 over ramp_seconds) so the agents
have something to detect *early*, not just a sudden jump.
"""

from __future__ import annotations

import json
import logging
import math
import os
import random
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone


log = logging.getLogger("simulator")

MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
TICK_SECONDS = float(os.getenv("TICK_SECONDS", "1"))

# Healthy operating point per machine type.
BASELINES = {
    "pump":       {"temperature": 55.0, "vibration": 2.2, "current": 14.0, "rpm": 2950.0},
    "motor":      {"temperature": 62.0, "vibration": 1.4, "current": 24.0, "rpm": 1470.0},
    "compressor": {"temperature": 75.0, "vibration": 4.0, "current": 38.0, "rpm": 1780.0},
    "fan":        {"temperature": 40.0, "vibration": 2.0, "current": 7.0,  "rpm": 960.0},
}

MACHINES = {
    "pump-1": "pump",
    "pump-2": "pump",
    "motor-1": "motor",
    "motor-2": "motor",
    "compressor-1": "compressor",
    "fan-1": "fan",
}

FAULT_TYPES = ("bearing_wear", "overheating", "electrical_fault", "misalignment", "sensor_failure")


@dataclass
class Fault:
    fault_type: str
    ramp_seconds: float
    started: float = field(default_factory=time.monotonic)

    def severity(self) -> float:
        if self.ramp_seconds <= 0:
            return 1.0
        return min(1.0, (time.monotonic() - self.started) / self.ramp_seconds)


@dataclass
class Machine:
    machine_id: str
    kind: str
    temperature: float = 0.0          # current temperature (has thermal inertia)
    phase: float = field(default_factory=lambda: random.uniform(0, 2 * math.pi))
    fault: Fault | None = None
    stuck_temp: float | None = None   # for sensor_failure

    def __post_init__(self) -> None:
        self.temperature = BASELINES[self.kind]["temperature"]

    def step(self, t: float) -> dict:
        base = BASELINES[self.kind]
        # Slow load cycle (~10 min period) so healthy data is not a flat line.
        load = 0.5 + 0.5 * math.sin(t / 95.0 + self.phase)

        target_temp = base["temperature"] + 4.0 * load
        vibration = base["vibration"] * (1 + 0.05 * load) + random.gauss(0, base["vibration"] * 0.04)
        current = base["current"] * (0.9 + 0.2 * load) + random.gauss(0, base["current"] * 0.015)
        rpm = base["rpm"] + random.gauss(0, base["rpm"] * 0.002)

        s = self.fault.severity() if self.fault else 0.0
        ftype = self.fault.fault_type if self.fault else None

        if ftype == "bearing_wear":
            vibration += base["vibration"] * 2.5 * s ** 1.5
            if random.random() < 0.08 * s:  # impact spikes from damaged races
                vibration += base["vibration"] * random.uniform(1.0, 2.5)
            target_temp += 12.0 * s
        elif ftype == "overheating":
            target_temp += 35.0 * s
            current += base["current"] * 0.08 * s
        elif ftype == "electrical_fault":
            current += base["current"] * 0.35 * s + random.gauss(0, base["current"] * 0.08 * s)
            target_temp += 8.0 * s
            rpm -= base["rpm"] * 0.02 * s
        elif ftype == "misalignment":
            vibration += base["vibration"] * 1.8 * s * (1 + 0.3 * math.sin(t * 1.7))
            current += base["current"] * 0.05 * s

        # Thermal inertia: temperature moves ~5% of the way to target per tick.
        self.temperature += (target_temp - self.temperature) * 0.05
        temperature: float | None = self.temperature + random.gauss(0, 0.25)

        if ftype == "sensor_failure":
            # Temperature probe starts dropping out, then freezes at a stale value.
            if self.stuck_temp is None:
                self.stuck_temp = temperature
            r = random.random()
            if r < 0.4 * s:
                temperature = None
            elif r < 0.8 * s:
                temperature = self.stuck_temp
        else:
            self.stuck_temp = None

        return {
            "machine_id": self.machine_id,
            "ts": datetime.now(timezone.utc).isoformat(),
            "temperature": round(temperature, 2) if temperature is not None else None,
            "vibration": round(max(vibration, 0.0), 3),
            "current": round(max(current, 0.0), 2),
            "rpm": round(max(rpm, 0.0), 1),
        }


class Simulator:
    def __init__(self) -> None:
        self.machines = {mid: Machine(mid, kind) for mid, kind in MACHINES.items()}
        self.lock = threading.Lock()
        import paho.mqtt.client as mqtt  # only the MQTT mode needs it; the backend imports Machine/Fault

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="factorymind-simulator")
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message

    def on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        log.info("connected to MQTT %s:%s (%s)", MQTT_HOST, MQTT_PORT, reason_code)
        client.subscribe("factory/control/#", qos=1)
        client.publish("factory/sim/online", json.dumps({"machines": list(self.machines)}), qos=1)

    def on_message(self, client, userdata, msg) -> None:
        try:
            payload = json.loads(msg.payload or b"{}")
        except json.JSONDecodeError:
            log.warning("bad control payload on %s", msg.topic)
            return
        machine = self.machines.get(payload.get("machine_id", ""))
        if machine is None:
            log.warning("unknown machine in %s: %s", msg.topic, payload)
            return
        with self.lock:
            if msg.topic == "factory/control/inject":
                fault_type = payload.get("fault_type")
                if fault_type not in FAULT_TYPES:
                    log.warning("unknown fault type %s", fault_type)
                    return
                machine.fault = Fault(fault_type, float(payload.get("ramp_seconds", 120)))
                log.info("injected %s on %s", fault_type, machine.machine_id)
            elif msg.topic == "factory/control/clear":
                machine.fault = None
                log.info("cleared fault on %s", machine.machine_id)

    def run(self) -> None:
        self.client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=30)
        self.client.loop_start()
        t = 0.0
        while True:
            started = time.monotonic()
            with self.lock:
                readings = [m.step(t) for m in self.machines.values()]
            for r in readings:
                self.client.publish(f"factory/{r['machine_id']}/telemetry", json.dumps(r), qos=0)
            t += TICK_SECONDS
            time.sleep(max(0.0, TICK_SECONDS - (time.monotonic() - started)))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    Simulator().run()
