import { useCallback, useEffect, useRef, useState } from "react";
import type { TraceEntry } from "../types";

const BACKEND_URL = import.meta.env.VITE_BACKEND_URL ?? "http://localhost:8000";
const SSE_URL = `${BACKEND_URL}/traces/stream`;

const INITIAL_RETRY_MS = 1_000;
const MAX_RETRY_MS = 10_000;

/**
 * Opens an SSE connection to the MCPTrace backend and appends incoming
 * TraceEntry objects to state.
 *
 * On error the connection is closed and retried with exponential backoff
 * starting at 1 s and capped at 10 s.
 */
export function useTraceStream(): {
  traces: TraceEntry[];
  connected: boolean;
  clearLocal: () => void;
} {
  const [traces, setTraces] = useState<TraceEntry[]>([]);
  const [connected, setConnected] = useState(false);
  const esRef = useRef<EventSource | null>(null);
  const retryMsRef = useRef(INITIAL_RETRY_MS);
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const unmountedRef = useRef(false);

  const connect = useCallback(() => {
    if (unmountedRef.current) return;

    const es = new EventSource(SSE_URL);
    esRef.current = es;

    es.onopen = () => {
      setConnected(true);
      retryMsRef.current = INITIAL_RETRY_MS;
    };

    es.onmessage = (event: MessageEvent) => {
      try {
        const entry: TraceEntry = JSON.parse(event.data as string);
        setTraces((prev) => [...prev, entry]);
      } catch {
        // Malformed SSE payload — skip
      }
    };

    es.onerror = () => {
      setConnected(false);
      es.close();
      esRef.current = null;

      if (unmountedRef.current) return;

      const delay = retryMsRef.current;
      retryMsRef.current = Math.min(delay * 2, MAX_RETRY_MS);
      retryTimerRef.current = setTimeout(connect, delay);
    };
  }, []);

  useEffect(() => {
    unmountedRef.current = false;
    connect();

    return () => {
      unmountedRef.current = true;
      if (retryTimerRef.current !== null) clearTimeout(retryTimerRef.current);
      esRef.current?.close();
    };
  }, [connect]);

  const clearLocal = useCallback(() => setTraces([]), []);

  return { traces, connected, clearLocal };
}
