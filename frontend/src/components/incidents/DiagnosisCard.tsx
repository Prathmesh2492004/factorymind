import { prettyFault, type Incident } from "@/lib/api";

const URGENCY: Record<string, string> = {
  monitor: "Monitor",
  plan_repair: "Plan a repair",
  repair_now: "Repair now",
  stop_now: "Stop now",
};

export function DiagnosisCard({ incident }: { incident: Incident }) {
  const d = incident.diagnosis;
  if (!d) return null;
  const ev = incident.evaluation;
  return (
    <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-xs uppercase tracking-wide text-[var(--muted)]">Diagnosis · Diagnosis agent</h3>
        {ev && ev.expected && (
          <span
            className="rounded border border-dashed border-[var(--border-strong)] px-2 py-0.5 text-[11px] text-[var(--muted)]"
            title="Compared with the fault injected in the simulator. The agents never see this."
          >
            Demo check: {ev.correct ? "matches" : "does not match"} injected fault ({prettyFault(ev.expected)})
          </span>
        )}
      </div>
      <div className="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <span className="text-xl font-semibold">{prettyFault(d.fault_type)}</span>
        <span className="font-mono text-sm text-[var(--muted)]">{Math.round(d.confidence * 100)}% confidence</span>
        <span className="text-sm text-[var(--muted)]">Urgency: <span className="text-[var(--text)]">{URGENCY[d.urgency] ?? d.urgency}</span></span>
      </div>
      <p className="mt-2 text-sm">{d.summary}</p>
      <dl className="mt-4 grid gap-4 md:grid-cols-2">
        <div>
          <dt className="text-xs uppercase tracking-wide text-[var(--muted)]">Root cause</dt>
          <dd className="mt-1 text-sm">{d.root_cause}</dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-[var(--muted)]">Evidence</dt>
          <dd className="mt-1">
            <ul className="list-disc space-y-0.5 pl-4 text-sm">
              {d.evidence.map((e, i) => <li key={i}>{e}</li>)}
            </ul>
          </dd>
        </div>
      </dl>
      {d.sources.length > 0 && (
        <p className="mt-4 text-xs text-[var(--muted)]">Sources: {d.sources.join(" · ")}</p>
      )}
    </section>
  );
}
