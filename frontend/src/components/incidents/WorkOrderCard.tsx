"use client";

import { useState } from "react";
import type { IncidentStatus, WorkOrder } from "@/lib/api";
import { can, useSession } from "@/lib/auth";
import { RoleHint } from "../RoleHint";

interface Props {
  workOrder: WorkOrder;
  incidentStatus: IncidentStatus;
  busy: boolean;
  onDecide: (action: "approve" | "revise" | "reject", note: string) => void;
  onComplete: (notes: string) => void;
}

const PRIORITY_LABEL = { low: "Low", medium: "Medium", high: "High", urgent: "Urgent" } as const;
const WO_STATUS: Record<WorkOrder["status"], string> = {
  pending_approval: "Waiting for your approval",
  approved: "Approved",
  rejected: "Rejected",
  superseded: "Replaced by a revision",
  completed: "Completed",
};

export function WorkOrderCard({ workOrder: wo, incidentStatus, busy, onDecide, onComplete }: Props) {
  const [note, setNote] = useState("");
  const [notes, setNotes] = useState("");
  const user = useSession();
  const mayDecide = can(user, "supervisor");
  const mayComplete = can(user, "technician", "supervisor");
  const pending = wo.status === "pending_approval" && incidentStatus === "awaiting_approval";
  const inRepair = wo.status === "approved" && incidentStatus === "approved";

  return (
    <section
      className={`rounded-xl border bg-[var(--surface)] p-5 ${pending ? "border-[var(--accent)]" : "border-[var(--border)]"}`}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-xs uppercase tracking-wide text-[var(--muted)]">
          Work order WO-{wo.id} · revision {wo.revision} · Planner agent
        </h3>
        <span className="text-xs text-[var(--muted)]">{WO_STATUS[wo.status]}</span>
      </div>
      <h4 className="mt-2 text-lg font-semibold">{wo.title}</h4>

      <dl className="mt-3 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <div>
          <dt className="text-xs text-[var(--muted)]">Priority</dt>
          <dd className="font-medium">{PRIORITY_LABEL[wo.priority]}</dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--muted)]">Stop machine</dt>
          <dd className="font-medium">{wo.stop_machine ? "Yes, before repair" : "No"}</dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--muted)]">Technician</dt>
          <dd className="font-medium">{wo.technician_name ?? "Unassigned"}</dd>
        </div>
        <div>
          <dt className="text-xs text-[var(--muted)]">Estimate</dt>
          <dd className="font-mono">{wo.estimated_hours != null ? `${wo.estimated_hours} h` : "—"}</dd>
        </div>
      </dl>

      <h5 className="mt-5 text-xs uppercase tracking-wide text-[var(--muted)]">Steps</h5>
      <ol className="mt-1 list-decimal space-y-1 pl-5 text-sm">
        {wo.steps.map((s, i) => <li key={i}>{s}</li>)}
      </ol>

      {wo.parts.length > 0 && (
        <>
          <h5 className="mt-5 text-xs uppercase tracking-wide text-[var(--muted)]">Parts</h5>
          <table className="mt-1 w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-[var(--muted)]">
                <th className="py-1 font-normal">Part</th>
                <th className="py-1 font-normal">Description</th>
                <th className="py-1 text-right font-normal">Qty</th>
                <th className="py-1 pl-4 font-normal">Stock</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {wo.parts.map((p) => (
                <tr key={p.part_number}>
                  <td className="py-1.5 font-mono text-xs">{p.part_number}</td>
                  <td className="py-1.5">{p.description ?? "—"}</td>
                  <td className="py-1.5 text-right font-mono">{p.quantity}</td>
                  <td className="py-1.5 pl-4 text-xs">
                    {p.in_stock ? (
                      <span>In stock · {p.location}</span>
                    ) : (
                      <span className="font-medium text-[var(--status-warning)]">Out of stock, order needed</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      {wo.safety_notes && (
        <p className="mt-4 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] p-3 text-sm">
          <span className="font-medium">Safety: </span>
          {wo.safety_notes}
        </p>
      )}
      {wo.decision_note && (
        <p className="mt-3 text-sm text-[var(--muted)]">
          Supervisor note{wo.decided_by ? ` (${wo.decided_by})` : ""}: “{wo.decision_note}”
        </p>
      )}
      {(wo.decided_by || wo.completed_by) && !wo.decision_note && (
        <p className="mt-3 text-xs text-[var(--muted)]">
          {wo.decided_by && <>Decided by {wo.decided_by}. </>}
          {wo.completed_by && <>Completed by {wo.completed_by}.</>}
        </p>
      )}

      {pending && !mayDecide && (
        <div className="mt-5 border-t border-[var(--border)] pt-4">
          <RoleHint roles={["supervisor"]} action="approve, revise or reject work orders" />
        </div>
      )}

      {pending && mayDecide && (
        <div className="mt-5 border-t border-[var(--border)] pt-4">
          <label className="text-xs text-[var(--muted)]" htmlFor={`note-${wo.id}`}>
            Note (required to request changes)
          </label>
          <textarea
            id={`note-${wo.id}`}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            rows={2}
            placeholder="e.g. Assign Sameer instead and schedule for the night shift"
            className="mt-1 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-sm focus:border-[var(--accent)] focus:outline-none"
          />
          <div className="mt-3 flex flex-wrap gap-2">
            <button
              disabled={busy}
              onClick={() => onDecide("approve", note)}
              className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:brightness-110 disabled:opacity-50"
            >
              Approve work order
            </button>
            <button
              disabled={busy || !note.trim()}
              onClick={() => onDecide("revise", note)}
              className="rounded-lg border border-[var(--border-strong)] px-4 py-2 text-sm hover:bg-[var(--surface-2)] disabled:opacity-50"
            >
              Request changes
            </button>
            <button
              disabled={busy}
              onClick={() => onDecide("reject", note)}
              className="rounded-lg border border-[var(--border-strong)] px-4 py-2 text-sm text-[var(--muted)] hover:bg-[var(--surface-2)] disabled:opacity-50"
            >
              Reject
            </button>
          </div>
        </div>
      )}

      {inRepair && !mayComplete && (
        <div className="mt-5 border-t border-[var(--border)] pt-4">
          <RoleHint roles={["technician", "supervisor"]} action="mark the work done" />
        </div>
      )}

      {inRepair && mayComplete && (
        <div className="mt-5 border-t border-[var(--border)] pt-4">
          <label className="text-xs text-[var(--muted)]" htmlFor={`done-${wo.id}`}>
            Technician notes
          </label>
          <textarea
            id={`done-${wo.id}`}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            rows={2}
            placeholder="What was found and done"
            className="mt-1 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-sm focus:border-[var(--accent)] focus:outline-none"
          />
          <button
            disabled={busy}
            onClick={() => onComplete(notes)}
            className="mt-3 rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:brightness-110 disabled:opacity-50"
          >
            Mark work done
          </button>
          <p className="mt-2 text-xs text-[var(--muted)]">
            In the demo this also repairs the simulated machine. The Reporter agent then writes the incident report.
          </p>
        </div>
      )}
    </section>
  );
}
