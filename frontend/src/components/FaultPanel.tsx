"use client";

import { useState } from "react";
import { api, type ActiveFault, type FaultType, type Machine } from "@/lib/api";
import { can, useSession } from "@/lib/auth";
import { RoleHint } from "./RoleHint";

interface Props {
  machines: Machine[];
  faultTypes: FaultType[];
  activeFaults: ActiveFault[];
  defaultMachineId: string;
  onChanged: () => void;
}

const pretty = (id: string) => id.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

export function FaultPanel({ machines, faultTypes, activeFaults, defaultMachineId, onChanged }: Props) {
  const [machineId, setMachineId] = useState<string | null>(null);
  const [faultType, setFaultType] = useState("bearing_wear");
  const [ramp, setRamp] = useState(120);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const user = useSession();
  const mayInject = can(user, "operator", "supervisor");
  const mayRepair = can(user, "operator", "supervisor", "technician");
  const target = machineId ?? defaultMachineId;
  const description = faultTypes.find((f) => f.id === faultType)?.description;

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const field =
    "w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-sm text-[var(--text)] focus:border-[var(--accent)] focus:outline-none";

  return (
    <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-5">
      <div className="flex items-baseline justify-between">
        <h2 className="font-semibold text-[var(--text)]">Fault injection</h2>
        <span className="text-xs text-[var(--muted)]">Demo control · simulator only</span>
      </div>
      <p className="mt-1 text-sm text-[var(--muted)]">
        Break a machine on purpose and watch the readings drift. The fault grows gradually over the ramp time.
      </p>

      <div className="mt-4 grid gap-3 sm:grid-cols-[1fr_1fr_auto]">
        <label className="text-xs text-[var(--muted)]">
          Machine
          <select className={field + " mt-1"} value={target} onChange={(e) => setMachineId(e.target.value)}>
            {machines.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name} ({m.id})
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-[var(--muted)]">
          Fault
          <select className={field + " mt-1"} value={faultType} onChange={(e) => setFaultType(e.target.value)}>
            {faultTypes.map((f) => (
              <option key={f.id} value={f.id}>
                {pretty(f.id)}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-[var(--muted)]">
          Ramp: <span className="font-mono text-[var(--text)]">{ramp}s</span>
          <input
            type="range"
            min={0}
            max={600}
            step={30}
            value={ramp}
            onChange={(e) => setRamp(Number(e.target.value))}
            className="mt-3 block w-full accent-[var(--accent)] sm:w-40"
          />
        </label>
      </div>
      {description && <p className="mt-2 text-xs text-[var(--muted)]">{description}</p>}

      <div className="mt-4 flex items-center gap-3">
        <button
          disabled={busy || !mayInject}
          onClick={() => run(() => api.injectFault(target, faultType, ramp))}
          className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:brightness-110 disabled:opacity-50"
        >
          Inject fault
        </button>
        {error && <span className="text-sm text-[var(--status-critical)]">{error}</span>}
        {!mayInject && <RoleHint roles={["operator", "supervisor"]} action="inject faults" />}
      </div>

      <div className="mt-5 border-t border-[var(--border)] pt-4">
        <h3 className="text-xs uppercase tracking-wide text-[var(--muted)]">Active faults</h3>
        {activeFaults.length === 0 ? (
          <p className="mt-2 text-sm text-[var(--muted)]">None. All machines running healthy.</p>
        ) : (
          <ul className="mt-2 divide-y divide-[var(--border)]">
            {activeFaults.map((f) => (
              <li key={f.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                <span className="text-[var(--text)]">
                  <span className="font-mono">{f.machine_id}</span> · {pretty(f.fault_type)}
                  <span className="ml-2 text-xs text-[var(--muted)]">
                    since {new Date(f.started_at).toLocaleTimeString([], { hour12: false })}
                  </span>
                </span>
                <button
                  disabled={busy || !mayRepair}
                  title={mayRepair ? undefined : "Sign in as an operator, supervisor or technician"}
                  onClick={() => run(() => api.clearFault(f.machine_id))}
                  className="rounded-md border border-[var(--border-strong)] px-2.5 py-1 text-xs text-[var(--text)] hover:bg-[var(--surface-2)] disabled:opacity-50"
                >
                  Repair
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
