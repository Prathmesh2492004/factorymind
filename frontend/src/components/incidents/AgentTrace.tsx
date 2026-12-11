"use client";

import { useState } from "react";
import type { AgentStep } from "@/lib/api";

const AGENT_LABEL: Record<string, string> = {
  triage: "Triage",
  diagnosis: "Diagnosis agent",
  planner: "Planner agent",
  supervisor: "Supervisor",
  technician: "Technician",
  reporter: "Reporter agent",
  system: "System",
};

const KIND_LABEL: Record<AgentStep["kind"], string> = {
  tool_call: "called",
  tool_result: "result",
  output: "submitted",
  decision: "decided",
  error: "error",
  info: "note",
};

function summary(step: AgentStep): string {
  const c = step.content as Record<string, unknown>;
  if (step.kind === "tool_call") return Object.entries(c).map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join(", ");
  if (typeof c.text === "string") return c.text;
  if (typeof c.problem === "string") return c.problem;
  if (typeof c.error === "string") return c.error;
  if (typeof c.markdown === "string") return c.markdown;
  return JSON.stringify(c, null, 2);
}

function Step({ step }: { step: AgentStep }) {
  const [open, setOpen] = useState(false);
  const text = summary(step);
  const long = text.length > 160 || text.includes("\n");
  const human = step.agent === "supervisor" || step.agent === "technician";
  return (
    <li className="relative pl-5">
      <span
        className="absolute left-0 top-1.5 h-2 w-2 rounded-full"
        style={{
          background:
            step.kind === "error" ? "var(--status-critical)" : human ? "var(--status-warning)" : "var(--series-1)",
        }}
        aria-hidden
      />
      <div className="flex flex-wrap items-baseline gap-x-2 text-sm">
        <span className="font-medium">{AGENT_LABEL[step.agent] ?? step.agent}</span>
        <span className="text-[var(--muted)]">{KIND_LABEL[step.kind]}</span>
        {step.name && <span className="font-mono text-xs">{step.name}</span>}
        <span className="ml-auto font-mono text-[11px] text-[var(--muted)]">
          {new Date(step.created_at).toLocaleTimeString([], { hour12: false })}
          {step.duration_ms != null && ` · ${(step.duration_ms / 1000).toFixed(1)} s`}
          {step.tokens != null && ` · ${step.tokens} tok`}
        </span>
      </div>
      {text && (
        <>
          <pre
            className={`mt-1 whitespace-pre-wrap break-words font-mono text-xs text-[var(--muted)] ${
              long && !open ? "line-clamp-2" : ""
            }`}
          >
            {text}
          </pre>
          {long && (
            <button onClick={() => setOpen(!open)} className="text-xs text-[var(--accent)] hover:underline">
              {open ? "Show less" : "Show more"}
            </button>
          )}
        </>
      )}
    </li>
  );
}

export function AgentTrace({ steps }: { steps: AgentStep[] }) {
  const tokens = steps.reduce((sum, s) => sum + (s.tokens ?? 0), 0);
  const toolCalls = steps.filter((s) => s.kind === "tool_call").length;
  return (
    <section className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-xs uppercase tracking-wide text-[var(--muted)]">Agent trace</h3>
        <span className="font-mono text-xs text-[var(--muted)]">
          {steps.length} steps · {toolCalls} tool calls · {tokens.toLocaleString()} tokens
        </span>
      </div>
      {steps.length === 0 ? (
        <p className="mt-2 text-sm text-[var(--muted)]">No steps yet.</p>
      ) : (
        <ol className="mt-3 space-y-3 border-l border-[var(--border)] pl-3">
          {steps.map((s) => <Step key={s.id} step={s} />)}
        </ol>
      )}
    </section>
  );
}
