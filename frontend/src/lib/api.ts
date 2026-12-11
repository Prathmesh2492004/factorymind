export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
export const WS_URL = API_URL.replace(/^http/, "ws") + "/ws/live";

export type Level = "normal" | "warning" | "critical" | "unknown";
export type Status = "normal" | "warning" | "critical" | "offline";
export type MetricKey = "temperature" | "vibration" | "current" | "rpm";

export interface Reading {
  machine_id: string;
  ts: string;
  temperature: number | null;
  vibration: number | null;
  current: number | null;
  rpm: number | null;
  levels?: Partial<Record<MetricKey, Level>>;
  status?: Status;
}

export interface Machine {
  id: string;
  name: string;
  type: string;
  location: string;
  temp_warn: number;
  temp_crit: number;
  vib_warn: number;
  vib_crit: number;
  current_warn: number;
  current_crit: number;
  status: Status;
  latest: Reading | null;
}

export interface FaultType {
  id: string;
  description: string;
}

export interface ActiveFault {
  id: number;
  machine_id: string;
  fault_type: string;
  ramp_seconds: number;
  started_at: string;
}

export interface Point {
  t: number; // epoch ms
  temperature: number | null;
  vibration: number | null;
  current: number | null;
  rpm: number | null;
}

export const METRICS: { key: MetricKey; label: string; unit: string; digits: number }[] = [
  { key: "temperature", label: "Temperature", unit: "°C", digits: 1 },
  { key: "vibration", label: "Vibration", unit: "mm/s", digits: 2 },
  { key: "current", label: "Current", unit: "A", digits: 1 },
  { key: "rpm", label: "Speed", unit: "rpm", digits: 0 },
];

export function limitsFor(m: Machine, key: MetricKey): { warn: number; crit: number } | null {
  if (key === "temperature") return { warn: m.temp_warn, crit: m.temp_crit };
  if (key === "vibration") return { warn: m.vib_warn, crit: m.vib_crit };
  if (key === "current") return { warn: m.current_warn, crit: m.current_crit };
  return null;
}

export function toPoint(r: Pick<Reading, MetricKey> & { ts: string }): Point {
  return {
    t: new Date(r.ts).getTime(),
    temperature: r.temperature,
    vibration: r.vibration,
    current: r.current,
    rpm: r.rpm,
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(API_URL + path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `${res.status} ${res.statusText}`);
  }
  return res.json();
}

export const api = {
  machines: () => request<Machine[]>("/api/machines"),
  readings: (id: string, minutes: number) =>
    request<{ points: (Pick<Reading, MetricKey> & { ts: string })[] }>(
      `/api/machines/${id}/readings?minutes=${minutes}`,
    ),
  faultTypes: () => request<FaultType[]>("/api/faults/types"),
  activeFaults: () => request<ActiveFault[]>("/api/faults"),
  injectFault: (machine_id: string, fault_type: string, ramp_seconds: number) =>
    request<ActiveFault>("/api/faults", {
      method: "POST",
      body: JSON.stringify({ machine_id, fault_type, ramp_seconds }),
    }),
  clearFault: (machine_id: string) => request(`/api/faults/${machine_id}`, { method: "DELETE" }),
};
