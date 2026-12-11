"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AnomalyFeed } from "@/components/AnomalyFeed";
import { AppHeader } from "@/components/AppHeader";
import { FaultPanel } from "@/components/FaultPanel";
import { MachineCard } from "@/components/MachineCard";
import { MetricChart } from "@/components/MetricChart";
import { StatusBadge, StatusIcon } from "@/components/StatusBadge";
import { useLiveStream } from "@/hooks/useLiveStream";
import {
  METRICS,
  api,
  limitsFor,
  toPoint,
  type ActiveFault,
  type Anomaly,
  type Incident,
  OPEN_INCIDENT,
  type FaultType,
  type Machine,
  type Point,
  type Status,
} from "@/lib/api";

const WINDOWS = [
  { label: "5 min", minutes: 5 },
  { label: "15 min", minutes: 15 },
  { label: "1 hour", minutes: 60 },
];
const OFFLINE_AFTER_MS = 10_000;

export default function Dashboard() {
  const [machines, setMachines] = useState<Machine[]>([]);
  const [faultTypes, setFaultTypes] = useState<FaultType[]>([]);
  const [activeFaults, setActiveFaults] = useState<ActiveFault[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [windowMin, setWindowMin] = useState(15);
  const [history, setHistory] = useState<{ key: string; points: Point[] }>({ key: "", points: [] });
  const [loadError, setLoadError] = useState<string | null>(null);
  // Clock for chart x-axis and offline detection; starts after mount (Date.now() is not allowed at prerender).
  const [now, setNow] = useState(0);

  const refreshFaults = useCallback(() => {
    api.activeFaults().then(setActiveFaults).catch(() => {});
  }, []);

  const [anomalies, setAnomalies] = useState<Anomaly[]>([]);
  const [warmingUp, setWarmingUp] = useState(false);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [agentsReady, setAgentsReady] = useState(false);
  const [investigating, setInvestigating] = useState<string | null>(null);

  const onIncident = useCallback((inc: Incident) => {
    setIncidents((prev) => [inc, ...prev.filter((p) => p.id !== inc.id)]);
  }, []);

  async function investigate(machineId: string) {
    setInvestigating(machineId);
    try {
      onIncident(await api.startIncident(machineId));
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : String(e));
    } finally {
      setInvestigating(null);
    }
  }

  const onAnomaly = useCallback((event: string, a: Anomaly) => {
    setAnomalies((prev) => {
      const rest = prev.filter((x) => x.id !== a.id);
      return event === "resolved" ? rest : [...rest, a];
    });
  }, []);

  const { latest, series, connection } = useLiveStream({ onFaultsChanged: refreshFaults, onAnomaly, onIncident });

  // Initial load
  useEffect(() => {
    Promise.all([api.machines(), api.faultTypes(), api.activeFaults(), api.anomalies("open")])
      .then(([m, ft, af, an]) => {
        setMachines(m);
        setFaultTypes(ft);
        setActiveFaults(af);
        setAnomalies(an);
      })
      .then(() => Promise.all([api.incidents(), api.agentsStatus()]))
      .then(([inc, st]) => {
        setIncidents(inc);
        setAgentsReady(st.llm.configured);
      })
      .catch((e) => setLoadError(`Cannot reach the backend (${e.message}). Is docker compose running?`));
  }, []);

  // Is the monitor still learning baselines? Poll until it is ready.
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const check = () =>
      api
        .health()
        .then((h) => {
          const ready = h.monitor.baselines >= h.monitor.expected;
          setWarmingUp(!ready);
          if (!ready) timer = setTimeout(check, 15_000);
        })
        .catch(() => {
          timer = setTimeout(check, 15_000);
        });
    check();
    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    const tick = () => setNow(Date.now());
    const first = setTimeout(tick, 0);
    const id = setInterval(tick, 1000);
    return () => {
      clearTimeout(first);
      clearInterval(id);
    };
  }, []);

  const selected = machines.find((m) => m.id === selectedId) ?? machines[0];

  // History for the selected machine + window, from TimescaleDB
  useEffect(() => {
    if (!selected) return;
    const key = `${selected.id}:${windowMin}`;
    let cancelled = false;
    api
      .readings(selected.id, windowMin)
      .then((res) => !cancelled && setHistory({ key, points: res.points.map(toPoint) }))
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [selected, windowMin]);

  const statusOf = useCallback(
    (m: Machine): Status => {
      const r = latest[m.id];
      if (!r || !now) return m.status;
      return now - new Date(r.ts).getTime() > OFFLINE_AFTER_MS ? "offline" : (r.status ?? "normal");
    },
    [latest, now],
  );

  const chartPoints = useMemo(() => {
    if (!selected) return [];
    const hist = history.key === `${selected.id}:${windowMin}` ? history.points : [];
    const lastHist = hist.length ? hist[hist.length - 1].t : 0;
    const live = (series[selected.id] ?? []).filter((p) => p.t > lastHist);
    return [...hist, ...live];
  }, [selected, history, series, windowMin]);

  const counts = useMemo(() => {
    const c: Record<Status, number> = { normal: 0, warning: 0, critical: 0, offline: 0 };
    for (const m of machines) c[statusOf(m)]++;
    return c;
  }, [machines, statusOf]);

  const faultyIds = new Set(activeFaults.map((f) => f.machine_id));
  const incidentByMachine: Record<string, Incident> = {};
  for (const inc of incidents) {
    if (OPEN_INCIDENT.includes(inc.status) && !incidentByMachine[inc.machine_id]) incidentByMachine[inc.machine_id] = inc;
  }
  const awaitingApproval = incidents.filter((i) => i.status === "awaiting_approval").length;

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--text)]">
      <AppHeader subtitle="Predictive maintenance · Plant floor overview" awaitingApproval={awaitingApproval}>
          <div className="flex flex-wrap items-center gap-4 text-sm">
            {(["normal", "warning", "critical", "offline"] as Status[]).map((s) => (
              <span key={s} className="inline-flex items-center gap-1.5 text-[var(--muted)]">
                <StatusIcon status={s} size={13} />
                <span className="font-mono tabular-nums text-[var(--text)]">{counts[s]}</span>
                {s}
              </span>
            ))}
            <span className="inline-flex items-center gap-2 rounded-full border border-[var(--border)] px-3 py-1 text-xs">
              <span
                className={`h-2 w-2 rounded-full ${connection === "live" ? "animate-pulse" : ""}`}
                style={{ background: connection === "live" ? "var(--status-good)" : "var(--status-warning)" }}
              />
              {connection === "live" ? "Live stream" : connection === "connecting" ? "Connecting…" : "Reconnecting…"}
            </span>
          </div>
      </AppHeader>

      <main className="mx-auto grid max-w-[1400px] gap-6 px-6 py-6 lg:grid-cols-[380px_1fr]">
        {loadError && (
          <div className="rounded-xl border border-[var(--status-critical)] p-4 text-sm lg:col-span-2">{loadError}</div>
        )}

        <aside className="space-y-3">
          <h2 className="text-xs uppercase tracking-wide text-[var(--muted)]">Machines ({machines.length})</h2>
          {machines.map((m) => (
            <MachineCard
              key={m.id}
              machine={m}
              reading={latest[m.id] ?? m.latest}
              status={statusOf(m)}
              hasFault={faultyIds.has(m.id)}
              anomalies={anomalies.filter((a) => a.machine_id === m.id)}
              selected={selected?.id === m.id}
              onSelect={() => setSelectedId(m.id)}
            />
          ))}
        </aside>

        {selected && (
          <section className="min-w-0 space-y-6">
            <AnomalyFeed
              anomalies={anomalies}
              machines={machines}
              warmingUp={warmingUp}
              incidentByMachine={incidentByMachine}
              agentsReady={agentsReady}
              investigating={investigating}
              onSelectMachine={setSelectedId}
              onInvestigate={investigate}
            />

            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <div className="flex items-center gap-3">
                  <h2 className="text-2xl font-semibold">{selected.name}</h2>
                  <StatusBadge status={statusOf(selected)} />
                </div>
                <p className="mt-1 text-sm text-[var(--muted)]">
                  <span className="font-mono">{selected.id}</span> · {selected.type} · {selected.location} · dashed
                  lines mark the warning and critical limits
                </p>
              </div>
              <div role="group" aria-label="Time window" className="flex rounded-lg border border-[var(--border)] p-0.5">
                {WINDOWS.map((w) => (
                  <button
                    key={w.minutes}
                    onClick={() => setWindowMin(w.minutes)}
                    aria-pressed={windowMin === w.minutes}
                    className={`rounded-md px-3 py-1.5 text-sm ${
                      windowMin === w.minutes
                        ? "bg-[var(--surface-2)] text-[var(--text)]"
                        : "text-[var(--muted)] hover:text-[var(--text)]"
                    }`}
                  >
                    {w.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid gap-4 xl:grid-cols-2">
              {now > 0 && METRICS.map((m) => (
                <MetricChart
                  key={m.key}
                  metric={m.key}
                  label={m.label}
                  unit={m.unit}
                  digits={m.digits}
                  points={chartPoints}
                  windowMs={windowMin * 60_000}
                  now={now}
                  limits={limitsFor(selected, m.key)}
                  anomaly={anomalies.find((a) => a.machine_id === selected.id && a.metric === m.key)}
                />
              ))}
            </div>

            <FaultPanel
              machines={machines}
              faultTypes={faultTypes}
              activeFaults={activeFaults}
              defaultMachineId={selected.id}
              onChanged={refreshFaults}
            />
          </section>
        )}
      </main>
    </div>
  );
}
