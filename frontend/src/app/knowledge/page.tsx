"use client";

import { useEffect, useState, type FormEvent } from "react";
import { AppHeader } from "@/components/AppHeader";
import { api, type KnowledgeDocument, type SearchResult } from "@/lib/api";

const MACHINE_TYPES = [
  { id: null, label: "All machines" },
  { id: "pump", label: "Pumps" },
  { id: "motor", label: "Motors" },
  { id: "compressor", label: "Compressor" },
  { id: "fan", label: "Fan" },
] as const;

const EXAMPLES = [
  "Vibration rising with impact spikes",
  "Motor getting hot but vibration is normal",
  "Current surging and speed dropping",
  "Temperature readings frozen",
  "FM-B-6309",
];

const DOC_TYPE_LABEL: Record<KnowledgeDocument["doc_type"], string> = {
  manual: "Manual",
  guide: "Guide",
  incident: "Incident report",
};

export default function KnowledgePage() {
  const [query, setQuery] = useState("");
  const [machineType, setMachineType] = useState<string | null>(null);
  const [results, setResults] = useState<SearchResult[] | null>(null);
  const [lastQuery, setLastQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [docs, setDocs] = useState<KnowledgeDocument[]>([]);
  const [kbState, setKbState] = useState("loading");

  useEffect(() => {
    api
      .documents()
      .then((d) => {
        setDocs(d.documents);
        setKbState(d.state);
      })
      .catch((e) => setError(`Cannot reach the backend (${e.message}).`));
  }, []);

  async function run(q: string, type: string | null) {
    if (q.trim().length < 2) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.search(q.trim(), type);
      if (res.state !== "ready") setError(`Knowledge base is ${res.state}${res.error ? `: ${res.error}` : ""}. Try again shortly.`);
      setResults(res.results);
      setLastQuery(q.trim());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    run(query, machineType);
  }

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--text)]">
      <AppHeader subtitle="Manuals, guides and past incidents the agents can search" />

      <main className="mx-auto grid max-w-[1400px] gap-6 px-6 py-6 lg:grid-cols-[1fr_320px]">
        <section className="min-w-0 space-y-5">
          <div>
            <h1 className="text-2xl font-semibold">Knowledge base</h1>
            <p className="mt-1 text-sm text-[var(--muted)]">
              Hybrid search: meaning-based (local embeddings, pgvector) combined with keyword search (Postgres full
              text), merged by reciprocal rank fusion. This is the retrieval step the diagnosis agent will use.
            </p>
          </div>

          <form onSubmit={onSubmit} className="space-y-3">
            <div className="flex gap-2">
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Describe a symptom, or search a part number…"
                aria-label="Search the knowledge base"
                className="min-w-0 flex-1 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-4 py-2.5 text-sm focus:border-[var(--accent)] focus:outline-none"
              />
              <button
                disabled={busy || query.trim().length < 2}
                className="rounded-lg bg-[var(--accent)] px-5 text-sm font-semibold text-white hover:brightness-110 disabled:opacity-50"
              >
                {busy ? "Searching…" : "Search"}
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div role="group" aria-label="Machine type" className="flex rounded-lg border border-[var(--border)] p-0.5">
                {MACHINE_TYPES.map((t) => (
                  <button
                    type="button"
                    key={t.label}
                    aria-pressed={machineType === t.id}
                    onClick={() => {
                      setMachineType(t.id);
                      if (lastQuery) run(lastQuery, t.id);
                    }}
                    className={`rounded-md px-2.5 py-1 text-xs ${
                      machineType === t.id ? "bg-[var(--surface-2)] text-[var(--text)]" : "text-[var(--muted)] hover:text-[var(--text)]"
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
              <span className="text-xs text-[var(--muted)]">Try:</span>
              {EXAMPLES.map((ex) => (
                <button
                  type="button"
                  key={ex}
                  onClick={() => {
                    setQuery(ex);
                    run(ex, machineType);
                  }}
                  className="rounded-full border border-[var(--border)] px-2.5 py-0.5 text-xs text-[var(--muted)] hover:border-[var(--border-strong)] hover:text-[var(--text)]"
                >
                  {ex}
                </button>
              ))}
            </div>
          </form>

          {error && <p className="text-sm text-[var(--status-critical)]">{error}</p>}

          {results && (
            <div className="space-y-3">
              <p className="text-xs text-[var(--muted)]">
                {results.length} results for “{lastQuery}”
              </p>
              {results.map((r, i) => (
                <article key={r.chunk_id} className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <div className="min-w-0">
                      <span className="mr-2 font-mono text-xs text-[var(--muted)]">#{i + 1}</span>
                      <span className="font-medium">{r.heading}</span>
                    </div>
                    <span className="font-mono text-xs text-[var(--muted)]">
                      {r.semantic_rank ? `semantic #${r.semantic_rank}` : "semantic –"} ·{" "}
                      {r.keyword_rank ? `keyword #${r.keyword_rank}` : "keyword –"}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-[var(--muted)]">
                    <span className="rounded border border-[var(--border)] px-1.5">{DOC_TYPE_LABEL[r.doc_type]}</span>
                    <span>{r.title}</span>
                  </div>
                  <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-[var(--text)]">{r.content}</p>
                </article>
              ))}
            </div>
          )}
        </section>

        <aside className="space-y-3">
          <h2 className="text-xs uppercase tracking-wide text-[var(--muted)]">
            Indexed documents ({docs.length}) · {kbState}
          </h2>
          <ul className="divide-y divide-[var(--border)] rounded-xl border border-[var(--border)] bg-[var(--surface)]">
            {docs.map((d) => (
              <li key={d.slug} className="px-4 py-3">
                <div className="text-sm">{d.title}</div>
                <div className="mt-0.5 text-xs text-[var(--muted)]">
                  {DOC_TYPE_LABEL[d.doc_type]} · {d.machine_type ?? "all machines"} · {d.chunks} chunks
                  {d.source === "agent" && <> · written by the Reporter agent</>}
                </div>
              </li>
            ))}
          </ul>
        </aside>
      </main>
    </div>
  );
}
