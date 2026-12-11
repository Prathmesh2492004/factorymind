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

interface Phase {
  agent: string;
  start: number;
  end: number;
  steps: number;
  tools: number;
  tokens: number;
  error: boolean;
}

/** Consecutive steps by the same agent form a phase. Gaps between phases are waits (e.g. for approval). */
function phases(steps: AgentStep[]): Phase[] {
  const out: Phase[] = [];
  for (const s of steps) {
    const t = new Date(s.created_at).getTime();
    const begin = t - (s.duration_ms ?? 0);
    const last = out[out.length - 1];
    if (last && last.agent === s.agent) {
      last.end = Math.max(last.end, t);
      last.steps++;
    } else {
      out.push({ agent: s.agent, start: begin, end: t, steps: 1, tools: 0, tokens: 0, error: false });
    }
    const cur = out[out.length - 1];
    cur.start = Math.min(cur.start, begin);
    if (s.kind === "tool_call") cur.tools++;
    cur.tokens += s.tokens ?? 0;
    if (s.kind === "error") cur.error = true;
  }
  return out.filter((p) => p.agent !== "system" || p.error);
}

const fmtDuration = (ms: number) =>
  ms < 1000 ? `${ms} ms` : ms < 60_000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.floor(ms / 60_000)} min ${Math.round((ms % 60_000) / 1000)} s`;

function Timeline({ steps }: { steps: AgentStep[] }) {
  const list = phases(steps);
  if (list.length === 0) return null;
  const t0 = Math.min(...list.map((p) => p.start));
  const span = Math.max(1, Math.max(...list.map((p) => p.end)) - t0);
  return (
    <div className="mt-4">
      <h4 className="text-xs text-[var(--muted)]">Timeline (bars to scale; gaps are waits for people)</h4>
      <ul className="mt-2 space-y-1.5">
        {list.map((p, i) => {
          const human = p.agent === "supervisor" || p.agent === "technician";
          const left = ((p.start - t0) / span) * 100;
          const width = Math.max(0.8, ((p.end - p.start) / span) * 100);
          return (
            <li key={i} className="grid grid-cols-[120px_1fr_190px] items-center gap-3 text-xs">
              <span className="truncate">{AGENT_LABEL[p.agent] ?? p.agent}</span>
              <span className="relative h-2.5 rounded-full bg-[var(--surface-2)]" aria-hidden>
                <span
                  className="absolute top-0 h-2.5 rounded-full"
                  style={{
                    left: `${left}%`,
                    width: `${Math.min(width, 100 - left)}%`,
                    background: p.error ? "var(--status-critical)" : human ? "var(--status-warning)" : "var(--series-1)",
                  }}
                />
              </span>
              <span className="text-right font-mono text-[var(--muted)]">
                {human ? "decision" : fmtDuration(p.end - p.start)}
                {p.tools > 0 && ` · ${p.tools} tools`}
                {p.tokens > 0 && ` · ${(p.tokens / 1000).toFixed(1)}k tok`}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

type Filter = "all" | "tool_call" | "output" | "decision" | "error";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "tool_call", label: "Tool calls" },
  { id: "output", label: "Outputs" },
  { id: "decision", label: "Decisions" },
  { id: "error", label: "Errors" },
];

export function AgentTrace({ steps }: { steps: AgentStep[] }) {
  const [filter, setFilter] = useState<Filter>("all");
  const [agent, setAgent] = useState<string>("all");
  const tokens = steps.reduce((sum, s) => sum + (s.tokens ?? 0), 0);
  const toolCalls = steps.filter((s) => s.kind === "tool_call").length;
  const agents = [...new Set(steps.map((s) => s.agent))];
  const shown = steps.filter((s) =>
    (filter === "all" || s.kind === filter || (filter === "tool_call" && s.kind === "tool_result"))
    && (agent === "all" || s.agent === agent));
  const count = (f: Filter) => (f === "all" ? steps.length : steps.filter((s) => s.kind === f).length);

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
        <>
          <Timeline steps={steps} />
          <div className="mt-5 flex flex-wrap items-center gap-2" role="group" aria-label="Filter steps">
            {FILTERS.map((f) => (
              <button
                key={f.id}
                onClick={() => setFilter(f.id)}
                aria-pressed={filter === f.id}
                disabled={f.id !== "all" && count(f.id) === 0}
                className={`rounded-full border px-2.5 py-0.5 text-xs disabled:opacity-40 ${
                  filter === f.id ? "border-[var(--accent)] text-[var(--text)]" : "border-[var(--border)] text-[var(--muted)] hover:text-[var(--text)]"
                }`}
              >
                {f.label} <span className="font-mono">{count(f.id)}</span>
              </button>
            ))}
            <label className="ml-auto text-xs text-[var(--muted)]">
              Agent{" "}
              <select
                value={agent}
                onChange={(e) => setAgent(e.target.value)}
                className="ml-1 rounded-md border border-[var(--border)] bg-[var(--surface-2)] px-2 py-0.5 text-xs text-[var(--text)]"
              >
                <option value="all">All</option>
                {agents.map((a) => <option key={a} value={a}>{AGENT_LABEL[a] ?? a}</option>)}
              </select>
            </label>
          </div>
          {shown.length === 0 ? (
            <p className="mt-3 text-sm text-[var(--muted)]">No steps match.</p>
          ) : (
            <ol className="mt-3 space-y-3 border-l border-[var(--border)] pl-3">
              {shown.map((s) => <Step key={s.id} step={s} />)}
            </ol>
          )}
        </>
      )}
    </section>
  );
}
