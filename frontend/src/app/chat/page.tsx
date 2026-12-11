"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { AppHeader } from "@/components/AppHeader";
import { Markdown } from "@/components/Markdown";
import { RoleHint } from "@/components/RoleHint";
import { api, type ChatToolCall } from "@/lib/api";
import { useSession } from "@/lib/auth";

interface Turn {
  question: string;
  answer?: string;
  tools?: ChatToolCall[];
  tokens?: number;
  ms?: number;
  error?: string;
}

const SUGGESTIONS = [
  "Which machines need attention right now?",
  "What happened with pump-1 today?",
  "Show the vibration trend of motor-2 over the last hour",
  "Which spare parts are running low?",
  "How do I tell bearing wear from misalignment on a pump?",
];

function ToolCalls({ tools }: { tools: ChatToolCall[] }) {
  if (tools.length === 0) return null;
  return (
    <details className="mt-3 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2">
      <summary className="cursor-pointer text-xs text-[var(--muted)]">
        Looked up {tools.length} {tools.length === 1 ? "source" : "sources"}: {tools.map((t) => t.name).join(", ")}
      </summary>
      <ol className="mt-2 space-y-2">
        {tools.map((t, i) => (
          <li key={i} className="text-xs">
            <div className="font-mono">
              {t.name}({Object.entries(t.args).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ")})
              <span className="ml-2 text-[var(--muted)]">{t.ms} ms</span>
            </div>
            <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] text-[var(--muted)]">
              {t.result}
            </pre>
          </li>
        ))}
      </ol>
    </details>
  );
}

export default function ChatPage() {
  const user = useSession();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);

  async function ask(question: string) {
    const q = question.trim();
    if (!q || busy) return;
    const history = turns.filter((t) => t.answer).map((t) => ({ question: t.question, answer: t.answer! }));
    setTurns((prev) => [...prev, { question: q }]);
    setInput("");
    setBusy(true);
    try {
      const r = await api.chat(q, history);
      setTurns((prev) => prev.map((t, i) =>
        i === prev.length - 1 ? { ...t, answer: r.answer, tools: r.tools, tokens: r.tokens, ms: r.duration_ms } : t));
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setTurns((prev) => prev.map((t, i) => (i === prev.length - 1 ? { ...t, error: msg } : t)));
    } finally {
      setBusy(false);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    ask(input);
  }

  return (
    <div className="flex min-h-screen flex-col bg-[var(--bg)] text-[var(--text)]">
      <AppHeader subtitle="Ask questions about the plant" />
      <main className="mx-auto flex w-full max-w-[860px] flex-1 flex-col px-6 py-6">
        <div className="flex-1 space-y-5">
          {turns.length === 0 && (
            <section>
              <h1 className="text-xl font-semibold">Ask the plant</h1>
              <p className="mt-1 text-sm text-[var(--muted)]">
                The assistant answers from live readings, sensor history, anomalies, agent investigations, spare parts and
                the knowledge base. It is read-only: it can&apos;t inject faults or approve work.
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    disabled={!user || busy}
                    onClick={() => ask(s)}
                    className="rounded-full border border-[var(--border)] px-3 py-1.5 text-sm hover:border-[var(--border-strong)] disabled:opacity-50"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </section>
          )}

          {turns.map((t, i) => (
            <div key={i} className="space-y-3">
              <div className="ml-auto w-fit max-w-[85%] rounded-xl bg-[var(--surface-2)] px-4 py-2 text-sm">{t.question}</div>
              <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
                {t.answer ? (
                  <>
                    <Markdown text={t.answer} />
                    <ToolCalls tools={t.tools ?? []} />
                    <p className="mt-2 font-mono text-[11px] text-[var(--muted)]">
                      {((t.ms ?? 0) / 1000).toFixed(1)} s · {t.tokens?.toLocaleString()} tokens
                    </p>
                  </>
                ) : t.error ? (
                  <p className="text-sm text-[var(--status-critical)]">{t.error}</p>
                ) : (
                  <p className="text-sm text-[var(--muted)]">
                    <span className="mr-2 inline-block h-2 w-2 animate-pulse rounded-full bg-[var(--series-1)]" aria-hidden />
                    Looking that up…
                  </p>
                )}
              </div>
            </div>
          ))}
          <div ref={bottom} />
        </div>

        <form onSubmit={submit} className="sticky bottom-0 mt-6 bg-[var(--bg)] pb-2 pt-3">
          {!user && (
            <div className="mb-2">
              <RoleHint roles={["operator", "supervisor", "technician"]} action="use the assistant" />
            </div>
          )}
          <div className="flex gap-2">
            <label htmlFor="question" className="sr-only">Question</label>
            <input
              id="question"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={!user}
              placeholder="e.g. Why was compressor-1 flagged this morning?"
              className="flex-1 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-sm focus:border-[var(--accent)] focus:outline-none disabled:opacity-50"
            />
            <button
              type="submit"
              disabled={!user || busy || !input.trim()}
              className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:brightness-110 disabled:opacity-50"
            >
              Ask
            </button>
          </div>
        </form>
      </main>
    </div>
  );
}
