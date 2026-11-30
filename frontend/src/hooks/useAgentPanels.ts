"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { meridianApi, trustedWsOrigin } from "@/lib/api";
import type { AgentPanelState } from "@/lib/types";

const FALLBACK_POLL_MS = 5_000;
const RECONNECT_MS = 4_000;
const MAX_LOG_LINES = 300;

type Frame =
  | { type: "panels_update"; panels: AgentPanelState[] }
  | {
      type: "terminal_log";
      agent_id: string;
      stream: "stdout" | "stderr" | "system";
      text: string;
      timestamp: string;
    };

/**
 * Live agent panels. Uses the ticketed /ws/terminal WebSocket (frames pushed by
 * the backend as processes start, stream and finish); falls back to polling
 * GET /agents/panels every few seconds while the socket is unavailable.
 */
export function useAgentPanels() {
  const [panels, setPanels] = useState<AgentPanelState[]>([]);
  const [loading, setLoading] = useState(true);
  const [transport, setTransport] = useState<"websocket" | "polling">("polling");
  const [error, setError] = useState<string | null>(null);
  const disposed = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const res = await meridianApi.getAgentPanels();
      if (!disposed.current) {
        setPanels(res.panels);
        setError(null);
      }
    } catch (err) {
      if (!disposed.current) setError(err instanceof Error ? err.message : "Failed to load agent panels");
    } finally {
      if (!disposed.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    disposed.current = false;
    let ws: WebSocket | null = null;
    let poll: ReturnType<typeof setInterval> | null = null;
    let reconnect: ReturnType<typeof setTimeout> | null = null;

    const startPolling = () => {
      setTransport("polling");
      if (!poll) poll = setInterval(refresh, FALLBACK_POLL_MS);
    };
    const stopPolling = () => {
      if (poll) clearInterval(poll);
      poll = null;
    };

    const applyFrame = (frame: Frame) => {
      if (frame.type === "panels_update") {
        setPanels(frame.panels);
      } else if (frame.type === "terminal_log") {
        setPanels((prev) =>
          prev.map((p) =>
            p.agent_id === frame.agent_id
              ? {
                  ...p,
                  recent_logs: [
                    ...p.recent_logs,
                    { stream: frame.stream, text: frame.text, timestamp: frame.timestamp },
                  ].slice(-MAX_LOG_LINES),
                }
              : p
          )
        );
      }
    };

    const connect = async () => {
      if (disposed.current || typeof WebSocket === "undefined") return startPolling();
      try {
        const ticket = await meridianApi.acquireTerminalWsTicket();
        const origin = trustedWsOrigin(ticket.ws_origin);
        if (!origin) throw new Error("untrusted WebSocket origin");
        if (disposed.current) return;
        ws = new WebSocket(`${origin}/ws/terminal`, ["meridian.v1", `meridian.ticket.${ticket.ticket}`]);
      } catch {
        startPolling();
        reconnect = setTimeout(connect, RECONNECT_MS * 3);
        return;
      }
      ws.onopen = () => {
        if (disposed.current) return;
        stopPolling();
        setTransport("websocket");
      };
      ws.onmessage = (event) => {
        if (disposed.current) return;
        try {
          applyFrame(JSON.parse(String(event.data)) as Frame);
          setLoading(false);
        } catch {
          // ignore malformed frames
        }
      };
      ws.onclose = () => {
        if (disposed.current) return;
        startPolling();
        reconnect = setTimeout(connect, RECONNECT_MS);
      };
    };

    refresh();
    connect();
    return () => {
      disposed.current = true;
      stopPolling();
      if (reconnect) clearTimeout(reconnect);
      ws?.close();
    };
  }, [refresh]);

  return { panels, loading, transport, error, refresh };
}
