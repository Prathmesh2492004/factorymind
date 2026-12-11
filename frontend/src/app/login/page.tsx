"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { AppHeader } from "@/components/AppHeader";
import { api } from "@/lib/api";
import { ROLE_LABEL, setSession, type Role } from "@/lib/auth";

const DEMO: { username: Role; name: string; can: string }[] = [
  { username: "operator", name: "Neha Rao", can: "Inject demo faults, start investigations, chat" },
  { username: "supervisor", name: "Arjun Mehta", can: "Everything an operator can, plus approve work orders" },
  { username: "technician", name: "Ravi Kulkarni", can: "Mark approved work done, chat" },
  { username: "admin", name: "Plant Admin", can: "Everything, plus re-index the knowledge base" },
];

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setSession(await api.login(username, password));
      const next = new URLSearchParams(window.location.search).get("next");
      router.push(next && next.startsWith("/") && !next.startsWith("//") ? next : "/");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--text)]">
      <AppHeader subtitle="Sign in" />
      <main className="mx-auto grid max-w-[900px] gap-8 px-6 py-10 md:grid-cols-[1fr_1fr]">
        <form onSubmit={submit} className="space-y-4 rounded-xl border border-[var(--border)] bg-[var(--surface)] p-6">
          <h1 className="text-xl font-semibold">Sign in</h1>
          <div>
            <label htmlFor="username" className="text-xs text-[var(--muted)]">Username</label>
            <input
              id="username"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="mt-1 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-sm focus:border-[var(--accent)] focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="password" className="text-xs text-[var(--muted)]">Password</label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-sm focus:border-[var(--accent)] focus:outline-none"
            />
          </div>
          {error && <p className="text-sm text-[var(--status-critical)]">{error}</p>}
          <button
            type="submit"
            disabled={busy || !username || !password}
            className="w-full rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:brightness-110 disabled:opacity-50"
          >
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>

        <section>
          <h2 className="text-xs uppercase tracking-wide text-[var(--muted)]">Demo accounts</h2>
          <p className="mt-1 text-sm text-[var(--muted)]">
            Each role sees different actions. The demo password is set by <code className="font-mono">DEMO_PASSWORD</code> (default in the README).
          </p>
          <ul className="mt-3 space-y-2">
            {DEMO.map((d) => (
              <li key={d.username}>
                <button
                  type="button"
                  onClick={() => setUsername(d.username)}
                  className={`w-full rounded-xl border p-3 text-left ${
                    username === d.username ? "border-[var(--accent)] bg-[var(--surface-2)]" : "border-[var(--border)] bg-[var(--surface)] hover:border-[var(--border-strong)]"
                  }`}
                >
                  <div className="flex items-baseline justify-between">
                    <span className="font-medium">{ROLE_LABEL[d.username]}</span>
                    <span className="font-mono text-xs text-[var(--muted)]">{d.username}</span>
                  </div>
                  <div className="text-xs text-[var(--muted)]">{d.name} · {d.can}</div>
                </button>
              </li>
            ))}
          </ul>
        </section>
      </main>
    </div>
  );
}
