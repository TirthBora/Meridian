"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { getApiBaseUrl, meridianApi, trustedWsOrigin } from "@/lib/api";
import type { ExecutionLogEntry, StreamEvent } from "@/lib/types";

export type StreamTransport = "websocket" | "sse" | "disconnected";
export type StreamConnectionState =
  | "connecting"
  | "connected"
  | "reconnecting"
  | "closed";

export interface UseExecutionStreamOptions {
  executionId: string;
  enabled?: boolean;
  onEvent?: (event: StreamEvent) => void;
}

export interface UseExecutionStreamResult {
  logs: ExecutionLogEntry[];
  connectionState: StreamConnectionState;
  transport: StreamTransport;
  lastHeartbeat: string | null;
  streamError: string | null;
  clearLogs: () => void;
  appendLogs: (entries: ExecutionLogEntry[]) => void;
}

export function useExecutionStream({
  executionId,
  enabled = true,
  onEvent,
}: UseExecutionStreamOptions): UseExecutionStreamResult {
  const [logs, setLogs] = useState<ExecutionLogEntry[]>([]);
  const [connectionState, setConnectionState] =
    useState<StreamConnectionState>("closed");
  const [transport, setTransport] = useState<StreamTransport>("disconnected");
  const [lastHeartbeat, setLastHeartbeat] = useState<string | null>(null);
  const [streamError, setStreamError] = useState<string | null>(null);

  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;
  const maxSeqRef = useRef<number>(0);

  const appendLogs = useCallback((entries: ExecutionLogEntry[]) => {
    if (entries.length === 0) return;
    setLogs((prev) => {
      const seen = new Set(prev.map((item) => item.seq));
      const merged = [...prev];
      for (const entry of entries) {
        if (!seen.has(entry.seq)) {
          seen.add(entry.seq);
          merged.push(entry);
        }
        if (entry.seq > maxSeqRef.current) {
          maxSeqRef.current = entry.seq;
        }
      }
      return merged.sort((a, b) => a.seq - b.seq);
    });
  }, []);

  const clearLogs = useCallback(() => {
    setLogs([]);
    maxSeqRef.current = 0;
  }, []);

  useEffect(() => {
    if (!enabled || !executionId) {
      setConnectionState("closed");
      setTransport("disconnected");
      setStreamError(null);
      return;
    }

    let disposed = false;
    // Set once the execution reaches a terminal status (or the server closes the
    // stream normally): no further reconnects or ticket requests after that.
    let finished = false;
    let ws: WebSocket | null = null;
    let sse: EventSource | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    const handleStreamEvent = (raw: string) => {
      try {
        const parsed = JSON.parse(raw) as StreamEvent;
        if (parsed.type === "execution_status") {
          const status = (parsed.payload as { status?: unknown }).status;
          if (
            status === "completed" ||
            status === "failed" ||
            status === "cancelled" ||
            status === "interrupted"
          ) {
            finished = true;
          }
        }
        if (parsed.type === "heartbeat") {
          setLastHeartbeat(parsed.timestamp);
        } else if (parsed.type === "log") {
          const payload = parsed.payload as Partial<ExecutionLogEntry>;
          if (typeof payload.message === "string") {
            const seq = typeof payload.seq === "number" ? payload.seq : Date.now();
            appendLogs([
              {
                seq,
                execution_id: executionId,
                step_id: payload.step_id ?? null,
                agent_id: payload.agent_id ?? null,
                stream: payload.stream ?? "stdout",
                message: payload.message,
                timestamp: parsed.timestamp,
              },
            ]);
          }
        }
        onEventRef.current?.(parsed);
      } catch {
        // Ignore malformed stream frames
      }
    };

    const connectSse = () => {
      if (disposed || typeof EventSource === "undefined") {
        setConnectionState("closed");
        setTransport("disconnected");
        return;
      }
      setConnectionState("connecting");
      const afterSeqQuery =
        maxSeqRef.current > 0 ? `?after_seq=${maxSeqRef.current}` : "";
      const sseUrl = `${getApiBaseUrl()}/api/v1/executions/${executionId}/stream${afterSeqQuery}`;
      sse = new EventSource(sseUrl);
      // The backend emits named SSE events; onmessage only sees unnamed ones.
      for (const type of ["log", "step_update", "execution_status", "message", "heartbeat"]) {
        sse.addEventListener(type, (event) => {
          if (disposed) return;
          handleStreamEvent((event as MessageEvent).data);
          if (finished) {
            sse?.close();
            setConnectionState("closed");
            setTransport("disconnected");
          }
        });
      }

      sse.onopen = () => {
        if (disposed) return;
        setConnectionState("connected");
        setTransport("sse");
        setStreamError(null);
      };

      sse.onmessage = (event) => {
        if (disposed) return;
        handleStreamEvent(event.data);
      };

      sse.onerror = () => {
        if (disposed) return;
        sse?.close();
        if (finished) {
          setConnectionState("closed");
          setTransport("disconnected");
          return;
        }
        setConnectionState("reconnecting");
        setTransport("disconnected");
        setStreamError("SSE connection lost. Reconnecting in 3s...");
        reconnectTimer = setTimeout(connectWsOrSse, 3000);
      };
    };

    const connectWsOrSse = async () => {
      if (disposed || finished) return;
      if (typeof WebSocket === "undefined") {
        connectSse();
        return;
      }

      setConnectionState("connecting");
      let ticket: string | null = null;
      let wsOrigin: string | null = null;

      try {
        const ticketRes = await meridianApi.acquireWsTicket(executionId);
        ticket = ticketRes.ticket;
        // Only ever send the ticket to the loopback origin the BFF vouched for.
        wsOrigin = trustedWsOrigin(ticketRes.ws_origin);
        if (!wsOrigin) throw new Error("untrusted WebSocket origin");
      } catch {
        if (disposed) return;
        setStreamError(
          "WebSocket ticket unavailable. Falling back to authenticated SSE stream..."
        );
        connectSse();
        return;
      }

      if (disposed) return;
      let opened = false;
      const afterSeqQuery =
        maxSeqRef.current > 0 ? `?after_seq=${maxSeqRef.current}` : "";
      const wsUrl = `${wsOrigin}/ws/executions/${encodeURIComponent(executionId)}${afterSeqQuery}`;

      try {
        // Authenticate via documented single-use ticket subprotocol
        ws = new WebSocket(wsUrl, ["meridian.v1", `meridian.ticket.${ticket}`]);
      } catch {
        if (disposed) return;
        connectSse();
        return;
      }

      ws.onopen = () => {
        if (disposed) return;
        opened = true;
        setConnectionState("connected");
        setTransport("websocket");
        setStreamError(null);
      };

      ws.onmessage = (event) => {
        if (disposed) return;
        handleStreamEvent(String(event.data));
      };

      ws.onerror = () => {
        if (disposed) return;
        if (!opened) {
          ws?.close();
          setStreamError(
            "WebSocket connection rejected, falling back to authenticated SSE..."
          );
          connectSse();
        }
      };

      ws.onclose = (event: CloseEvent) => {
        if (disposed) return;
        if (event.code === 1000) finished = true; // server ends the stream after a terminal status
        if (finished) {
          setConnectionState("closed");
          setTransport("disconnected");
          return;
        }
        if (opened) {
          setConnectionState("reconnecting");
          setTransport("disconnected");
          setStreamError(
            "WebSocket disconnected. Acquiring fresh ticket and reconnecting in 3s..."
          );
          reconnectTimer = setTimeout(connectWsOrSse, 3000);
        }
      };
    };

    connectWsOrSse();

    return () => {
      disposed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
      sse?.close();
      setConnectionState("closed");
      setTransport("disconnected");
      setStreamError(null);
    };
  }, [executionId, enabled, appendLogs]);

  return {
    logs,
    connectionState,
    transport,
    lastHeartbeat,
    streamError,
    clearLogs,
    appendLogs,
  };
}
