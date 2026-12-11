"use client";

import { useSyncExternalStore } from "react";

export type Role = "operator" | "supervisor" | "technician" | "admin";
export interface SessionUser {
  id: number;
  username: string;
  name: string;
  role: Role;
}
interface Session {
  token: string;
  user: SessionUser;
}

const KEY = "factorymind.session";
const listeners = new Set<() => void>();
let cachedRaw: string | null = null;
let cached: Session | null = null;

function read(): Session | null {
  const raw = typeof window === "undefined" ? null : window.localStorage.getItem(KEY);
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    try {
      cached = raw ? (JSON.parse(raw) as Session) : null;
    } catch {
      cached = null;
    }
  }
  return cached;
}

function emit() {
  listeners.forEach((l) => l());
}

export function setSession(session: Session) {
  window.localStorage.setItem(KEY, JSON.stringify(session));
  emit();
}

export function clearSession() {
  window.localStorage.removeItem(KEY);
  emit();
}

export function getToken(): string | null {
  return read()?.token ?? null;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  const onStorage = (e: StorageEvent) => e.key === KEY && listener();
  window.addEventListener("storage", onStorage); // sign-in / sign-out in another tab
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

/** The signed-in user, or null. Null during server rendering. */
export function useSession(): SessionUser | null {
  return useSyncExternalStore(subscribe, () => read()?.user ?? null, () => null);
}

/** Mirrors the backend's role rules (admin can do everything). */
export function can(user: SessionUser | null, ...roles: Role[]): boolean {
  return !!user && (user.role === "admin" || roles.includes(user.role));
}

export const ROLE_LABEL: Record<Role, string> = {
  operator: "Operator",
  supervisor: "Supervisor",
  technician: "Technician",
  admin: "Admin",
};
