import type { Level, Status } from "@/lib/api";

// Status colours are reserved for machine state and always paired with an icon + label.
const STYLE: Record<Status | Level, { color: string; label: string }> = {
  normal: { color: "var(--status-good)", label: "Normal" },
  warning: { color: "var(--status-warning)", label: "Warning" },
  critical: { color: "var(--status-critical)", label: "Critical" },
  offline: { color: "var(--muted)", label: "Offline" },
  unknown: { color: "var(--muted)", label: "No data" },
};

export function StatusIcon({ status, size = 14 }: { status: Status | Level; size?: number }) {
  const color = STYLE[status].color;
  const common = { width: size, height: size, viewBox: "0 0 16 16", "aria-hidden": true } as const;
  if (status === "normal")
    return (
      <svg {...common}>
        <circle cx="8" cy="8" r="7" fill={color} />
        <path d="M4.8 8.2 7 10.3l4.2-4.4" stroke="#0b0b0b" strokeWidth="1.8" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  if (status === "warning")
    return (
      <svg {...common}>
        <path d="M8 1.2 15.2 14H.8Z" fill={color} />
        <rect x="7.2" y="5.5" width="1.6" height="4.6" rx=".8" fill="#0b0b0b" />
        <circle cx="8" cy="12" r=".95" fill="#0b0b0b" />
      </svg>
    );
  if (status === "critical")
    return (
      <svg {...common}>
        <path d="M5 1h6l4 4v6l-4 4H5l-4-4V5Z" fill={color} />
        <path d="m5.6 5.6 4.8 4.8m0-4.8-4.8 4.8" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" />
      </svg>
    );
  return (
    <svg {...common}>
      <circle cx="8" cy="8" r="6.2" fill="none" stroke={color} strokeWidth="1.6" strokeDasharray="2.5 2" />
    </svg>
  );
}

export function StatusBadge({ status }: { status: Status | Level }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface-2)] px-2 py-0.5 text-xs font-medium text-[var(--text)]">
      <StatusIcon status={status} size={12} />
      {STYLE[status].label}
    </span>
  );
}
