import Link from "next/link";
import { ANOMALY_KIND_LABEL, INCIDENT_STATUS_LABEL, type Anomaly, type Incident, type Machine } from "@/lib/api";
import { can, useSession } from "@/lib/auth";
import { StatusIcon } from "./StatusBadge";

interface Props {
  anomalies: Anomaly[];
  machines: Machine[];
  warmingUp: boolean;
  /** Open incident per machine, if the agents are on it. */
  incidentByMachine: Record<string, Incident>;
  agentsReady: boolean;
  investigating: string | null;
  onSelectMachine: (id: string) => void;
  onInvestigate: (machineId: string) => void;
}

const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour12: false });

export function AnomalyFeed({
  anomalies, machines, warmingUp, incidentByMachine, agentsReady, investigating, onSelectMachine, onInvestigate,
}: Props) {
  const user = useSession();
  const mayInvestigate = can(user, "operator", "supervisor");
  const nameOf = (id: string) => machines.find((m) => m.id === id)?.name ?? id;
  const sorted = [...anomalies].sort(
    (a, b) =>
      Number(b.severity === "critical") - Number(a.severity === "critical") ||
      b.started_at.localeCompare(a.started_at),
  );
  const shownAction = new Set<string>(); // one agent action per machine

  return (
    <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="font-semibold">
          Active anomalies <span className="font-mono text-[var(--muted)]">({anomalies.length})</span>
        </h2>
        <span className="text-xs text-[var(--muted)]">Statistical monitor · checks every 5 s</span>
      </div>

      {sorted.length === 0 ? (
        <p className="mt-2 text-sm text-[var(--muted)]">
          {warmingUp
            ? "No anomalies. The monitor is still learning each machine's normal behaviour; limit and sensor checks are already active."
            : "No anomalies. Every machine is within its learned normal range."}
        </p>
      ) : (
        <ul className="mt-3 divide-y divide-[var(--border)]">
          {sorted.map((a) => {
            const steps = a.details.history ?? [];
            const incident = incidentByMachine[a.machine_id];
            const showAction = !shownAction.has(a.machine_id);
            shownAction.add(a.machine_id);
            return (
              <li key={a.id} className="flex items-start gap-3 py-2.5">
                <button
                  onClick={() => onSelectMachine(a.machine_id)}
                  className="flex min-w-0 flex-1 items-start gap-3 text-left hover:opacity-90"
                >
                  <span className="mt-0.5">
                    <StatusIcon status={a.severity} size={14} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-baseline gap-x-2 text-sm">
                      <span className="font-medium">{nameOf(a.machine_id)}</span>
                      <span className="rounded border border-[var(--border)] px-1.5 text-[11px] text-[var(--muted)]">
                        {ANOMALY_KIND_LABEL[a.kind]}
                      </span>
                      <span className="text-[11px] capitalize text-[var(--muted)]">{a.severity}</span>
                    </span>
                    <span className="mt-0.5 block text-sm text-[var(--text)]">{a.message}</span>
                    <span className="mt-0.5 block text-xs text-[var(--muted)]">
                      since {time(a.started_at)}
                      {steps.length > 1 && (
                        <> · escalated: {steps.map((s) => `${ANOMALY_KIND_LABEL[s.kind]} (${s.severity})`).join(" → ")}</>
                      )}
                    </span>
                  </span>
                </button>
                {showAction && (
                  <div className="shrink-0 pt-0.5">
                    {incident ? (
                      <Link
                        href={`/incidents?id=${incident.id}`}
                        className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] px-2.5 py-1 text-xs hover:border-[var(--border-strong)]"
                      >
                        {incident.status === "investigating" && (
                          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[var(--series-1)]" aria-hidden />
                        )}
                        {INCIDENT_STATUS_LABEL[incident.status]} →
                      </Link>
                    ) : (
                      <button
                        disabled={!agentsReady || !mayInvestigate || investigating === a.machine_id}
                        onClick={() => onInvestigate(a.machine_id)}
                        title={!agentsReady ? "Add a Groq API key in .env to enable agents"
                          : !mayInvestigate ? "Sign in as an operator or supervisor" : "Start an agent investigation"}
                        className="rounded-md border border-[var(--border-strong)] px-2.5 py-1 text-xs hover:bg-[var(--surface-2)] disabled:opacity-50"
                      >
                        {investigating === a.machine_id ? "Starting…" : "Investigate"}
                      </button>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
