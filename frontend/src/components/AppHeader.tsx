"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ROLE_LABEL, clearSession, useSession } from "@/lib/auth";
import type { ReactNode } from "react";

const NAV = [
  { href: "/", label: "Plant floor" },
  { href: "/incidents", label: "Incidents" },
  { href: "/chat", label: "Ask the plant" },
  { href: "/knowledge", label: "Knowledge base" },
];

interface Props {
  subtitle: string;
  /** Number of work orders waiting for approval, shown on the Incidents tab. */
  awaitingApproval?: number;
  children?: ReactNode;
}

export function AppHeader({ subtitle, awaitingApproval = 0, children }: Props) {
  const pathname = usePathname();
  const router = useRouter();
  const user = useSession();
  return (
    <header className="border-b border-[var(--border)] bg-[var(--surface)]">
      <div className="mx-auto flex max-w-[1400px] flex-wrap items-center justify-between gap-4 px-6 py-3">
        <div className="flex items-center gap-6">
          <Link href="/" className="flex items-center gap-3">
            <div className="grid h-9 w-9 place-items-center rounded-lg bg-[var(--accent)] font-bold text-white">F</div>
            <div>
              <div className="text-lg font-semibold leading-tight">FactoryMind</div>
              <p className="text-xs text-[var(--muted)]">{subtitle}</p>
            </div>
          </Link>
          <nav className="flex gap-1">
            {NAV.map((item) => {
              const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={`inline-flex items-center gap-2 rounded-md px-3 py-1.5 text-sm ${
                    active ? "bg-[var(--surface-2)] text-[var(--text)]" : "text-[var(--muted)] hover:text-[var(--text)]"
                  }`}
                >
                  {item.label}
                  {item.href === "/incidents" && awaitingApproval > 0 && (
                    <span
                      className="rounded-full bg-[var(--status-warning)] px-1.5 font-mono text-[11px] font-semibold text-[#0b0b0b]"
                      aria-label={`${awaitingApproval} awaiting approval`}
                    >
                      {awaitingApproval}
                    </span>
                  )}
                </Link>
              );
            })}
          </nav>
        </div>
        <div className="flex flex-wrap items-center gap-4">
          {children}
          {user ? (
            <div className="flex items-center gap-2 text-sm">
              <span className="text-right leading-tight">
                <span className="block">{user.name}</span>
                <span className="block text-[11px] text-[var(--muted)]">{ROLE_LABEL[user.role]}</span>
              </span>
              <button
                onClick={() => {
                  clearSession();
                  router.refresh();
                }}
                className="rounded-md border border-[var(--border)] px-2.5 py-1 text-xs text-[var(--muted)] hover:text-[var(--text)]"
              >
                Sign out
              </button>
            </div>
          ) : (
            pathname !== "/login" && (
              <Link
                href={`/login?next=${encodeURIComponent(pathname)}`}
                className="rounded-md border border-[var(--border-strong)] px-3 py-1.5 text-sm hover:bg-[var(--surface-2)]"
              >
                Sign in
              </Link>
            )
          )}
        </div>
      </div>
    </header>
  );
}
