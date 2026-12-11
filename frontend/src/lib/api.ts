import { clearSession, getToken, type SessionUser } from "./auth";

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

export type AnomalyKind = "limit_breach" | "statistical_shift" | "trend" | "sensor_fault";

export interface Anomaly {
  id: number;
  machine_id: string;
  kind: AnomalyKind;
  metric: MetricKey;
  severity: "warning" | "critical";
  message: string;
  details: Record<string, unknown> & { history?: { kind: AnomalyKind; severity: string; at: string }[] };
  started_at: string;
  last_seen_at: string;
  resolved_at: string | null;
}

export const ANOMALY_KIND_LABEL: Record<AnomalyKind, string> = {
  limit_breach: "Limit breach",
  statistical_shift: "Unusual level",
  trend: "Rising trend",
  sensor_fault: "Sensor fault",
};

export interface KnowledgeDocument {
  slug: string;
  title: string;
  doc_type: "manual" | "guide" | "incident";
  machine_type: string | null;
  source: "file" | "agent";
  chunks: number;
  updated_at: string;
}

export interface SearchResult {
  chunk_id: number;
  score: number;
  semantic_rank: number | null;
  keyword_rank: number | null;
  similarity: number | null;
  heading: string;
  content: string;
  slug: string;
  title: string;
  doc_type: KnowledgeDocument["doc_type"];
  machine_type: string | null;
}

export type IncidentStatus = "investigating" | "awaiting_approval" | "approved" | "rejected" | "completed" | "failed";
export const OPEN_INCIDENT: IncidentStatus[] = ["investigating", "awaiting_approval", "approved"];

export interface Diagnosis {
  fault_type: string;
  confidence: number;
  summary: string;
  root_cause: string;
  evidence: string[];
  urgency: "monitor" | "plan_repair" | "repair_now" | "stop_now";
  sources: string[];
}

export interface Incident {
  id: number;
  machine_id: string;
  machine_name?: string;
  machine_type?: string;
  status: IncidentStatus;
  trigger: "auto" | "manual";
  diagnosis: Diagnosis | null;
  evaluation: { expected: string | null; predicted: string; correct: boolean } | null;
  report?: string | null;
  error: string | null;
  work_order_title?: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface WorkOrder {
  id: number;
  revision: number;
  title: string;
  priority: "low" | "medium" | "high" | "urgent";
  status: "pending_approval" | "approved" | "rejected" | "superseded" | "completed";
  stop_machine: boolean;
  steps: string[];
  parts: { part_number: string; quantity: number; in_stock: boolean; description?: string; available?: number; location?: string }[];
  technician_id: number | null;
  technician_name: string | null;
  estimated_hours: number | null;
  safety_notes: string | null;
  decision_note: string | null;
  decided_by?: string | null;
  completed_by?: string | null;
  created_at: string;
}

export interface AgentStep {
  id: number;
  incident_id: number;
  agent: string;
  kind: "tool_call" | "tool_result" | "output" | "decision" | "error" | "info";
  name: string | null;
  content: Record<string, unknown>;
  duration_ms: number | null;
  tokens: number | null;
  created_at: string;
}

export interface IncidentDetail extends Incident {
  work_orders: WorkOrder[];
  steps: AgentStep[];
}

export interface AgentsStatus {
  llm: { provider: string; model: string; configured: boolean };
  auto_trigger: boolean;
  running: boolean;
  queued: number;
  accuracy: { scored: number; correct: number };
}

export const INCIDENT_STATUS_LABEL: Record<IncidentStatus, string> = {
  investigating: "Agents investigating",
  awaiting_approval: "Awaiting approval",
  approved: "Approved · repair in progress",
  rejected: "Rejected",
  completed: "Completed",
  failed: "Failed",
};

export const prettyFault = (f: string) => f.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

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
  const token = getToken();
  const res = await fetch(API_URL + path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    if (res.status === 401 && token) clearSession(); // expired or signed by an old secret
    const body = await res.json().catch(() => ({}));
    const detail = typeof body.detail === "string" ? body.detail : `${res.status} ${res.statusText}`;
    throw new Error(detail);
  }
  return res.json();
}

export interface ChatToolCall {
  name: string;
  args: Record<string, unknown>;
  result: string;
  ms: number;
}
export interface ChatAnswer {
  answer: string;
  tools: ChatToolCall[];
  tokens: number;
  duration_ms: number;
}

export const api = {
  login: (username: string, password: string) =>
    request<{ token: string; user: SessionUser }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  chat: (question: string, history: { question: string; answer: string }[]) =>
    request<ChatAnswer>("/api/chat", { method: "POST", body: JSON.stringify({ question, history }) }),
  health: () =>
    request<{ status: string; mqtt_connected: boolean; monitor: { baselines: number; expected: number } }>(
      "/api/health",
    ),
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
  agentsStatus: () => request<AgentsStatus>("/api/agents/status"),
  incidents: () => request<Incident[]>("/api/incidents"),
  incident: (id: number) => request<IncidentDetail>(`/api/incidents/${id}`),
  startIncident: (machine_id: string) =>
    request<Incident>("/api/incidents", { method: "POST", body: JSON.stringify({ machine_id }) }),
  decide: (id: number, action: "approve" | "revise" | "reject", note: string) =>
    request(`/api/incidents/${id}/decision`, { method: "POST", body: JSON.stringify({ action, note }) }),
  complete: (id: number, notes: string) =>
    request(`/api/incidents/${id}/complete`, { method: "POST", body: JSON.stringify({ notes }) }),
  retry: (id: number) => request(`/api/incidents/${id}/retry`, { method: "POST" }),
  anomalies: (status: "open" | "all" = "open") => request<Anomaly[]>(`/api/anomalies?status=${status}`),
  documents: () =>
    request<{ state: string; error: string | null; documents: KnowledgeDocument[] }>("/api/knowledge/documents"),
  search: (q: string, machineType: string | null, k = 6) => {
    const params = new URLSearchParams({ q, k: String(k) });
    if (machineType) params.set("machine_type", machineType);
    return request<{ state: string; error?: string | null; results: SearchResult[] }>(
      `/api/knowledge/search?${params}`,
    );
  },
};
