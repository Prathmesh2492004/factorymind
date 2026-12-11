"use client";

import { useEffect, useRef, useState } from "react";
import { WS_URL, type AgentStep, type Anomaly, type Incident, type Point, type Reading, toPoint } from "@/lib/api";

export type AnomalyEvent = "opened" | "updated" | "escalated" | "resolved";

interface Handlers {
  onFaultsChanged?: () => void;
  onAnomaly?: (event: AnomalyEvent, anomaly: Anomaly) => void;
  onIncident?: (incident: Incident) => void;
  onAgentStep?: (step: AgentStep) => void;
  /** Set false on pages that don't show sensor data, to skip ~6 readings/s. */
  readings?: boolean;
}

const BUFFER_SECONDS = 60 * 60; // keep up to 1h of live points per machine in memory

export type Connection = "connecting" | "live" | "reconnecting";

/**
 * Subscribes to the backend WebSocket. Readings arrive ~6/s; we collect them in a
 * ref and flush to React state once per second so the UI stays smooth.
 */
export function useLiveStream(handlers: Handlers) {
  const [latest, setLatest] = useState<Record<string, Reading>>({});
  const [series, setSeries] = useState<Record<string, Point[]>>({});
  const [connection, setConnection] = useState<Connection>("connecting");

  const pending = useRef<Reading[]>([]);
  const lastMessageAt = useRef<number>(0);
  const handlersRef = useRef(handlers);
  useEffect(() => {
    handlersRef.current = handlers;
  });

  useEffect(() => {
    let ws: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let closed = false;

    const connect = () => {
      ws = new WebSocket(WS_URL);
      ws.onopen = () => setConnection("live");
      ws.onmessage = (ev) => {
        lastMessageAt.current = Date.now();
        const msg = JSON.parse(ev.data);
        const h = handlersRef.current;
        if (msg.type === "reading") {
          if (h.readings !== false) pending.current.push(msg.data as Reading);
        } else if (msg.type === "faults_changed") h.onFaultsChanged?.();
        else if (msg.type === "anomaly" && msg.data) h.onAnomaly?.(msg.event, msg.data as Anomaly);
        else if (msg.type === "incident") h.onIncident?.(msg.data as Incident);
        else if (msg.type === "agent_step") h.onAgentStep?.(msg.data as AgentStep);
      };
      ws.onclose = () => {
        if (closed) return;
        setConnection("reconnecting");
        retry = setTimeout(connect, 2000);
      };
      ws.onerror = () => ws?.close();
    };
    connect();

    const flush = setInterval(() => {
      const batch = pending.current;
      if (!batch.length) return;
      pending.current = [];

      setLatest((prev) => {
        const next = { ...prev };
        for (const r of batch) next[r.machine_id] = r;
        return next;
      });
      setSeries((prev) => {
        const next = { ...prev };
        const cutoff = Date.now() - BUFFER_SECONDS * 1000;
        for (const r of batch) {
          const arr = next[r.machine_id] ? [...next[r.machine_id]] : [];
          arr.push(toPoint(r));
          next[r.machine_id] = arr;
        }
        for (const id of Object.keys(next)) {
          if (next[id].length && next[id][0].t < cutoff) next[id] = next[id].filter((p) => p.t >= cutoff);
        }
        return next;
      });
    }, 1000);

    return () => {
      closed = true;
      clearInterval(flush);
      clearTimeout(retry);
      ws?.close();
    };
  }, []);

  return { latest, series, connection, lastMessageAt };
}
