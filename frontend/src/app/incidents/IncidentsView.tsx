"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { AgentTrace } from "@/components/incidents/AgentTrace";
import { DiagnosisCard } from "@/components/incidents/DiagnosisCard";
import { WorkOrderCard } from "@/components/incidents/WorkOrderCard";
import { Markdown } from "@/components/Markdown";
import { useLiveStream } from "@/hooks/useLiveStream";
import { can, useSession } from "@/lib/auth";
import {
  INCIDENT_STATUS_LABEL,
  api,
  prettyFault,
  type AgentStep,
  type AgentsStatus,
  type Incident,
  type IncidentDetail,
  type IncidentStatus,
} from "@/lib/api";

const time = (iso: string) =>
  new Date(iso).toLocaleString([], { hour12: false, month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

function StatusChip({ status }: { status: IncidentStatus }) {
  const active = status === "investigating";
  const attention = status === "awaiting_approval";
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs ${
        attention ? "border-[var(--accent)] text-[var(--text)]" : "border-[var(--border)] text-[var(--muted)]"
      }`}
    >
      {active && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[var(--series-1)]" aria-hidden />}
      {INCIDENT_STATUS_LABEL[status]}
    </span>
  );
}

export function IncidentsView() {
  const params = useSearchParams();
  const user = useSession();
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [chosenId, setChosenId] = useState<number | null>(null);
  const [detail, setDetail] = useState<IncidentDetail | null>(null);
  const [status, setStatus] = useState<AgentsStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const urlId = Number(params.get("id")) || null;
  const selectedId = chosenId ?? urlId ?? incidents[0]?.id ?? null;

  const loadList = useCallback(() => {
    api.incidents().then(setIncidents).catch((e) => setError(`Cannot reach the backend (${e.message}).`));
    api.agentsStatus().then(setStatus).catch(() => {});
  }, []);

  const loadDetail = useCallback((id: number) => {
    api.incident(id).then(setDetail).catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    if (selectedId != null) loadDetail(selectedId);
  }, [selectedId, loadDetail]);

  useLiveStream({
    readings: false,
    onIncident: (inc) => {
      setIncidents((prev) => {
        const i = prev.findIndex((p) => p.id === inc.id);
        if (i === -1) return [{ ...inc }, ...prev];
        const next = [...prev];
        next[i] = { ...next[i], ...inc };
        return next;
      });
      if (inc.id === selectedId) loadDetail(inc.id);
      api.agentsStatus().then(setStatus).catch(() => {});
    },
    onAgentStep: (step: AgentStep) => {
      setDetail((d) => (d && d.id === step.incident_id && !d.steps.some((s) => s.id === step.id)
        ? { ...d, steps: [...d.steps, step] }
        : d));
    },
  });

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const awaiting = incidents.filter((i) => i.status === "awaiting_approval").length;
  const current = detail && detail.id === selectedId ? detail : null;
  const [latestWo, ...olderWos] = current?.work_orders ?? [];
  const lastStep = current?.steps[current.steps.length - 1];

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--text)]">
      <AppHeader subtitle="Agent investigations and work orders" awaitingApproval={awaiting} />

      <main className="mx-auto grid max-w-[1400px] gap-6 px-6 py-6 lg:grid-cols-[340px_1fr]">
        <aside className="space-y-4">
          {status && (
            <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 text-sm">
              <div className="flex items-baseline justify-between">
                <span className="text-xs uppercase tracking-wide text-[var(--muted)]">Agents</span>
                <span className="text-xs text-[var(--muted)]">
                  {status.running ? "working" : "idle"}
                  {status.queued > 0 && ` · ${status.queued} queued`}
                </span>
              </div>
              <p className="mt-1">
                {status.llm.provider === "groq" ? "Groq" : "Ollama"} ·{" "}
                <span className="font-mono text-xs">{status.llm.model}</span>
              </p>
              {!status.llm.configured && (
                <p className="mt-2 text-xs text-[var(--status-warning)]">
                  No API key yet. Add a free Groq key to GROQ_API_KEY in .env, then restart the backend.
                </p>
              )}
              <p className="mt-2 text-xs text-[var(--muted)]">
                Auto-investigate anomalies: {status.auto_trigger ? "on" : "off"}
                {status.accuracy.scored > 0 && (
                  <>
                    {" "}· Diagnosis accuracy on injected faults:{" "}
                    <span className="font-mono text-[var(--text)]">
                      {status.accuracy.correct}/{status.accuracy.scored}
                    </span>
                  </>
                )}
              </p>
            </section>
          )}

          <h2 className="text-xs uppercase tracking-wide text-[var(--muted)]">Incidents ({incidents.length})</h2>
          {incidents.length === 0 && (
            <p className="text-sm text-[var(--muted)]">
              None yet. Inject a fault on the Plant floor page: the agents start when an anomaly persists, or click
              “Investigate” on an anomaly.
            </p>
          )}
          <ul className="space-y-2">
            {incidents.map((inc) => (
              <li key={inc.id}>
                <button
                  onClick={() => setChosenId(inc.id)}
                  aria-pressed={inc.id === selectedId}
                  className={`w-full rounded-xl border p-3 text-left ${
                    inc.id === selectedId
                      ? "border-[var(--accent)] bg-[var(--surface-2)]"
                      : "border-[var(--border)] bg-[var(--surface)] hover:border-[var(--border-strong)]"
                  }`}
                >
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="font-medium">{inc.machine_name ?? inc.machine_id}</span>
                    <span className="font-mono text-xs text-[var(--muted)]">FM-{inc.id}</span>
                  </div>
                  <div className="mt-1 text-sm text-[var(--muted)]">
                    {inc.diagnosis ? prettyFault(inc.diagnosis.fault_type) : "Diagnosing…"}
                    {inc.work_order_title && <> · {inc.work_order_title}</>}
                  </div>
                  <div className="mt-2 flex items-center justify-between gap-2">
                    <StatusChip status={inc.status} />
                    <span className="text-[11px] text-[var(--muted)]">{time(inc.created_at)}</span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </aside>

        <section className="min-w-0 space-y-5">
          {error && <p className="text-sm text-[var(--status-critical)]">{error}</p>}
          {current ? (
            <>
              <div>
                <div className="flex flex-wrap items-center gap-3">
                  <h1 className="text-2xl font-semibold">
                    {current.machine_name} <span className="font-mono text-base text-[var(--muted)]">FM-{current.id}</span>
                  </h1>
                  <StatusChip status={current.status} />
                </div>
                <p className="mt-1 text-sm text-[var(--muted)]">
                  Opened {time(current.created_at)} · {current.trigger === "auto" ? "started automatically from an anomaly" : "started manually"}
                  {current.completed_at && <> · closed {time(current.completed_at)}</>}
                </p>
              </div>

              {current.status === "investigating" && (
                <p className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 text-sm">
                  <span className="mr-2 inline-block h-2 w-2 animate-pulse rounded-full bg-[var(--series-1)]" aria-hidden />
                  Agents are working
                  {lastStep && (
                    <span className="text-[var(--muted)]">
                      {" "}· last step: {lastStep.agent} {lastStep.name ?? lastStep.kind}
                    </span>
                  )}
                </p>
              )}

              {current.status === "failed" && (
                <div className="rounded-xl border border-[var(--status-critical)] bg-[var(--surface)] p-4 text-sm">
                  <p className="font-medium">The investigation failed</p>
                  <p className="mt-1 break-words text-[var(--muted)]">{current.error}</p>
                  <button
                    disabled={busy || !can(user, "operator", "supervisor")}
                    title={can(user, "operator", "supervisor") ? undefined : "Sign in as an operator or supervisor"}
                    onClick={() => act(() => api.retry(current.id))}
                    className="mt-3 rounded-lg border border-[var(--border-strong)] px-3 py-1.5 text-sm hover:bg-[var(--surface-2)] disabled:opacity-50"
                  >
                    Retry from last step
                  </button>
                </div>
              )}

              <DiagnosisCard incident={current} />

              {latestWo && (
                <WorkOrderCard
                  workOrder={latestWo}
                  incidentStatus={current.status}
                  busy={busy}
                  onDecide={(action, note) => act(() => api.decide(current.id, action, note))}
                  onComplete={(notes) => act(() => api.complete(current.id, notes))}
                />
              )}

              {current.report && (
                <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-5">
                  <h3 className="text-xs uppercase tracking-wide text-[var(--muted)]">
                    Incident report · Reporter agent · added to the knowledge base
                  </h3>
                  <Markdown text={current.report} />
                </section>
              )}

              {olderWos.length > 0 && (
                <details className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
                  <summary className="cursor-pointer text-sm text-[var(--muted)]">
                    Earlier revisions ({olderWos.length})
                  </summary>
                  <div className="mt-3 space-y-3">
                    {olderWos.map((wo) => (
                      <WorkOrderCard key={wo.id} workOrder={wo} incidentStatus={current.status} busy
                        onDecide={() => {}} onComplete={() => {}} />
                    ))}
                  </div>
                </details>
              )}

              <AgentTrace steps={current.steps} />
            </>
          ) : (
            selectedId == null && (
              <p className="text-sm text-[var(--muted)]">Select an incident to see the agents&apos; work.</p>
            )
          )}
        </section>
      </main>
    </div>
  );
}
