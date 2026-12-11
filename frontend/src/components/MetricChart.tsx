"use client";

import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { MetricKey, Point } from "@/lib/api";

interface Props {
  metric: MetricKey;
  label: string;
  unit: string;
  digits: number;
  points: Point[];
  windowMs: number;
  now: number;
  limits: { warn: number; crit: number } | null;
}

const timeFmt = (t: number) =>
  new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });

function yDomain(points: Point[], metric: MetricKey, limits: Props["limits"]): [number, number] {
  const values = points.map((p) => p[metric]).filter((v): v is number => v != null);
  if (!values.length) return limits ? [0, limits.crit * 1.1] : [0, 1];
  const lo = Math.min(...values);
  let hi = Math.max(...values);
  if (limits) {
    // Always show the warning line for headroom; show the critical line once data is past warning.
    hi = Math.max(hi, limits.warn);
    if (hi > limits.warn) hi = Math.max(hi, limits.crit);
  }
  const pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.05 || 1;
  return [Math.max(0, lo - pad), hi + pad];
}

export function MetricChart({ metric, label, unit, digits, points, windowMs, now, limits }: Props) {
  const visible = points.filter((p) => p.t >= now - windowMs);
  const latest = [...visible].reverse().find((p) => p[metric] != null)?.[metric];

  return (
    <figure className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
      <figcaption className="mb-2 flex items-baseline justify-between gap-2">
        <span className="text-sm font-medium text-[var(--text)]">
          {label} <span className="text-[var(--muted)]">({unit})</span>
        </span>
        <span className="font-mono text-lg tabular-nums text-[var(--text)]">
          {latest == null ? "—" : latest.toFixed(digits)}
        </span>
      </figcaption>
      <div className="h-44">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={visible} margin={{ top: 6, right: 44, bottom: 0, left: -8 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis
              dataKey="t"
              type="number"
              scale="time"
              domain={[now - windowMs, now]}
              tickFormatter={timeFmt}
              tick={{ fill: "var(--muted)", fontSize: 11 }}
              axisLine={{ stroke: "var(--border)" }}
              tickLine={false}
              minTickGap={48}
            />
            <YAxis
              domain={yDomain(visible, metric, limits)}
              tick={{ fill: "var(--muted)", fontSize: 11 }}
              tickFormatter={(v: number) => v.toFixed(digits > 1 ? 1 : 0)}
              axisLine={false}
              tickLine={false}
              width={48}
            />
            {limits && (
              <ReferenceLine
                y={limits.warn}
                stroke="var(--status-warning)"
                strokeDasharray="5 4"
                label={{ value: "warn", position: "right", fill: "var(--muted)", fontSize: 11 }}
              />
            )}
            {limits && (
              <ReferenceLine
                y={limits.crit}
                stroke="var(--status-critical)"
                strokeDasharray="5 4"
                label={{ value: "crit", position: "right", fill: "var(--muted)", fontSize: 11 }}
              />
            )}
            <Tooltip
              cursor={{ stroke: "var(--border-strong)" }}
              contentStyle={{
                background: "var(--surface-2)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                color: "var(--text)",
                fontSize: 12,
              }}
              labelFormatter={(t) => timeFmt(Number(t))}
              formatter={(v) => [`${Number(v).toFixed(digits)} ${unit}`, label]}
            />
            <Line
              type="monotone"
              dataKey={metric}
              stroke="var(--series-1)"
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4, stroke: "var(--surface)", strokeWidth: 2 }}
              isAnimationActive={false}
              connectNulls={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}
