import { METRICS, type Machine, type Reading, type Status } from "@/lib/api";
import { StatusBadge, StatusIcon } from "./StatusBadge";

interface Props {
  machine: Machine;
  reading: Reading | null;
  status: Status;
  hasFault: boolean;
  selected: boolean;
  onSelect: () => void;
}

export function MachineCard({ machine, reading, status, hasFault, selected, onSelect }: Props) {
  return (
    <button
      onClick={onSelect}
      aria-pressed={selected}
      className={`w-full rounded-xl border p-4 text-left transition-colors ${
        selected
          ? "border-[var(--accent)] bg-[var(--surface-2)]"
          : "border-[var(--border)] bg-[var(--surface)] hover:border-[var(--border-strong)]"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="truncate font-semibold text-[var(--text)]">{machine.name}</div>
          <div className="mt-0.5 font-mono text-xs text-[var(--muted)]">
            {machine.id} · {machine.location}
          </div>
        </div>
        <StatusBadge status={status} />
      </div>

      <dl className="mt-4 grid grid-cols-4 gap-2">
        {METRICS.map(({ key, label, unit, digits }) => {
          const value = reading?.[key];
          const level = reading?.levels?.[key];
          const flagged = level === "warning" || level === "critical";
          return (
            <div key={key} className="min-w-0">
              <dt className="truncate text-[11px] uppercase tracking-wide text-[var(--muted)]">{label}</dt>
              <dd className="mt-0.5 flex items-center gap-1 font-mono text-sm tabular-nums text-[var(--text)]">
                {flagged && <StatusIcon status={level} size={11} />}
                <span className="truncate">{value == null ? "—" : value.toFixed(digits)}</span>
              </dd>
              <div className="text-[10px] text-[var(--muted)]">{unit}</div>
            </div>
          );
        })}
      </dl>

      {hasFault && (
        <div className="mt-3 inline-flex items-center gap-1.5 rounded-md border border-dashed border-[var(--border-strong)] px-2 py-0.5 text-[11px] text-[var(--muted)]">
          <span aria-hidden>⚡</span> Simulated fault active
        </div>
      )}
    </button>
  );
}
