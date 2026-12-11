import { ANOMALY_KIND_LABEL, type Anomaly, type Machine } from "@/lib/api";
import { StatusIcon } from "./StatusBadge";

interface Props {
  anomalies: Anomaly[];
  machines: Machine[];
  warmingUp: boolean;
  onSelectMachine: (id: string) => void;
}

const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour12: false });

export function AnomalyFeed({ anomalies, machines, warmingUp, onSelectMachine }: Props) {
  const nameOf = (id: string) => machines.find((m) => m.id === id)?.name ?? id;
  const sorted = [...anomalies].sort(
    (a, b) =>
      Number(b.severity === "critical") - Number(a.severity === "critical") ||
      b.started_at.localeCompare(a.started_at),
  );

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
            return (
              <li key={a.id}>
                <button
                  onClick={() => onSelectMachine(a.machine_id)}
                  className="flex w-full items-start gap-3 py-2.5 text-left hover:bg-[var(--surface-2)]"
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
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
