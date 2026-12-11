"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ROLE_LABEL, useSession, type Role } from "@/lib/auth";

/** Explains why an action is unavailable: not signed in, or signed in with the wrong role. */
export function RoleHint({ roles, action }: { roles: Role[]; action: string }) {
  const user = useSession();
  const pathname = usePathname();
  const who = roles.map((r) => ROLE_LABEL[r].toLowerCase()).join(" or ");
  const article = /^[aeiou]/.test(who) ? "an" : "a";
  return (
    <p className="text-xs text-[var(--muted)]">
      {user ? (
        <>Signed in as {ROLE_LABEL[user.role].toLowerCase()}: only {article} {who} can {action}.</>
      ) : (
        <>
          <Link href={`/login?next=${encodeURIComponent(pathname)}`} className="text-[var(--accent)] hover:underline">
            Sign in
          </Link>{" "}
          as {article} {who} to {action}.
        </>
      )}
    </p>
  );
}
