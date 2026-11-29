import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { useExecutionStream } from "@/hooks/useExecutionStream";

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((e: { code: number }) => void) | null = null;
  closed = false;
  constructor(public url: string, public protocols: string[]) {
    FakeWebSocket.instances.push(this);
  }
  close() {
    this.closed = true;
  }
}

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  listeners: Record<string, ((e: { data: string }) => void)[]> = {};
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(public url: string) {
    FakeEventSource.instances.push(this);
  }
  addEventListener(type: string, fn: (e: { data: string }) => void) {
    (this.listeners[type] ??= []).push(fn);
  }
  emit(type: string, payload: Record<string, unknown>) {
    const data = JSON.stringify({ type, payload, timestamp: "2026-11-29T00:00:00Z" });
    for (const fn of this.listeners[type] ?? []) fn({ data });
  }
  close() {
    this.closed = true;
  }
}

const frame = (type: string, payload: Record<string, unknown>) =>
  JSON.stringify({ type, payload, timestamp: "2026-11-29T00:00:00Z" });

beforeEach(() => {
  vi.useFakeTimers();
  FakeWebSocket.instances = [];
  FakeEventSource.instances = [];
  vi.stubGlobal("WebSocket", FakeWebSocket);
  vi.stubGlobal("EventSource", FakeEventSource);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

describe("useExecutionStream", () => {
  it("sends the ticket only to the trusted ws_origin from the BFF", async () => {
    vi.spyOn(api.meridianApi, "acquireWsTicket").mockResolvedValue({
      ticket: "tkt", expires_in: 60, subprotocols: [], url: "", ws_origin: "ws://127.0.0.1:8000",
    });
    renderHook(() => useExecutionStream({ executionId: "e-1" }));
    await flush();
    expect(FakeWebSocket.instances).toHaveLength(1);
    expect(FakeWebSocket.instances[0].url).toBe("ws://127.0.0.1:8000/ws/executions/e-1");
    expect(FakeWebSocket.instances[0].protocols).toEqual(["meridian.v1", "meridian.ticket.tkt"]);
  });

  it("never sends the ticket to an untrusted origin and falls back to SSE via the BFF", async () => {
    vi.spyOn(api.meridianApi, "acquireWsTicket").mockResolvedValue({
      ticket: "tkt", expires_in: 60, subprotocols: [], url: "", ws_origin: "wss://evil.example",
    });
    renderHook(() => useExecutionStream({ executionId: "e-1" }));
    await flush();
    expect(FakeWebSocket.instances).toHaveLength(0);
    expect(FakeEventSource.instances).toHaveLength(1);
    expect(FakeEventSource.instances[0].url).toBe("/api/proxy/api/v1/executions/e-1/stream");
  });

  it("handles the backend's named SSE events", async () => {
    vi.spyOn(api.meridianApi, "acquireWsTicket").mockRejectedValue(new Error("no ticket"));
    const { result } = renderHook(() => useExecutionStream({ executionId: "e-1" }));
    await flush();
    const es = FakeEventSource.instances[0];
    act(() => es.emit("log", { seq: 1, message: "hello", stream: "stdout" }));
    expect(result.current.logs.map((l) => l.message)).toEqual(["hello"]);
    act(() => es.emit("execution_status", { status: "completed" }));
    expect(es.closed).toBe(true);
    act(() => es.onerror?.());
    await act(async () => {
      vi.advanceTimersByTime(10_000);
    });
    expect(FakeEventSource.instances).toHaveLength(1); // no reconnect after completion
  });

  it("stops reconnecting after a terminal status or a normal close", async () => {
    const ticket = vi.spyOn(api.meridianApi, "acquireWsTicket").mockResolvedValue({
      ticket: "tkt", expires_in: 60, subprotocols: [], url: "", ws_origin: "ws://127.0.0.1:8000",
    });
    renderHook(() => useExecutionStream({ executionId: "e-1" }));
    await flush();
    const ws = FakeWebSocket.instances[0];
    act(() => {
      ws.onopen?.();
      ws.onmessage?.({ data: frame("execution_status", { status: "cancelled" }) });
      ws.onclose?.({ code: 1000 });
    });
    await act(async () => {
      vi.advanceTimersByTime(30_000);
    });
    expect(ticket).toHaveBeenCalledTimes(1);
    expect(FakeWebSocket.instances).toHaveLength(1);
  });

  it("still reconnects (with a fresh ticket) after an unexpected drop", async () => {
    const ticket = vi.spyOn(api.meridianApi, "acquireWsTicket").mockResolvedValue({
      ticket: "tkt", expires_in: 60, subprotocols: [], url: "", ws_origin: "ws://127.0.0.1:8000",
    });
    renderHook(() => useExecutionStream({ executionId: "e-1" }));
    await flush();
    act(() => {
      FakeWebSocket.instances[0].onopen?.();
      FakeWebSocket.instances[0].onclose?.({ code: 1006 });
    });
    await act(async () => {
      vi.advanceTimersByTime(3_000);
    });
    await flush();
    expect(ticket).toHaveBeenCalledTimes(2);
    expect(FakeWebSocket.instances).toHaveLength(2);
  });
});
