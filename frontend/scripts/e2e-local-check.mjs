#!/usr/bin/env node
/**
 * End-to-end check of a locally running Meridian stack (dashboard BFF + backend).
 * Run ONLY against the fake-adapter harness (backend/tests/fakes/serve_fake_backend.py):
 * it creates and runs executions, which with real adapters would be paid agent runs.
 *
 *   MERIDIAN_HOME=<harness home> node scripts/e2e-local-check.mjs \
 *     --dashboard http://127.0.0.1:3100 --backend http://127.0.0.1:8765
 *
 * Prints one line per check and exits non-zero if any check fails. Never prints the token.
 */
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import WebSocket from "ws";

const arg = (name, fallback) => {
  const i = process.argv.indexOf(`--${name}`);
  return i > 0 ? process.argv[i + 1] : fallback;
};
const DASH = arg("dashboard", "http://127.0.0.1:3100");
const BACKEND = arg("backend", "http://127.0.0.1:8765");
const TOKEN = fs.readFileSync(path.join(process.env.MERIDIAN_HOME, "auth", "api_token"), "utf8").trim();
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  (${detail})` : ""}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// fetch() treats Host as a forbidden header and silently replaces it, so
// DNS-rebinding checks must use node:http, which sends the header as given.
const rawStatus = (url, headers) => new Promise((resolve, reject) => {
  const req = http.request(url, { headers }, (res) => { res.resume(); resolve(res.statusCode); });
  req.on("error", reject);
  req.end();
});

// --- a "browser" calling the BFF (same-origin headers, no token) ---------------
const browser = (method, apiPath, body, extra = {}) =>
  fetch(`${DASH}/api/proxy${apiPath}`, {
    method,
    headers: {
      "content-type": "application/json",
      "x-meridian-client": "dashboard",
      "sec-fetch-site": "same-origin",
      ...(method === "GET" ? {} : { origin: DASH }),
      ...extra,
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
const bjson = async (method, apiPath, body) => {
  const res = await browser(method, apiPath, body);
  const text = await res.text();
  if (text.includes(TOKEN)) throw new Error(`token leaked in ${apiPath}`);
  return { status: res.status, body: text ? JSON.parse(text) : null };
};
const waitTerminal = async (id, timeoutMs = 30000) => {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    const { body } = await bjson("GET", `/api/v1/executions/${id}`);
    if (["completed", "failed", "cancelled"].includes(body.status)) return body;
    await sleep(200);
  }
  throw new Error(`execution ${id} not terminal`);
};
const createTask = async (fields) =>
  bjson("POST", "/api/v1/tasks", { title: "e2e", prompt: "e2e prompt", mode: "single", target_agents: [], auto_start: true, ...fields });

// ---------------------------------------------------------------------------
const health = await bjson("GET", "/health");
check("health via BFF", health.status === 200 && health.body.database === "connected");

const agents = await bjson("GET", "/api/v1/agents");
check("agents via BFF", agents.status === 200 && agents.body.agents.length === 3,
  agents.body.agents.map((a) => `${a.id}->${a.cli_command}`).join(","));
check("agent worktree paths are display paths", agents.body.agents.every((a) => a.worktree_path.startsWith("~/")));
const probe = await bjson("POST", "/api/v1/agents/antigravity/probe");
check("cheap probe via BFF", probe.status === 200 && probe.body.available === true);

for (const mode of ["single", "parallel", "pipeline", "cross_review", "consensus"]) {
  const created = await createTask({ mode, primary_agent: mode === "consensus" || mode === "single" ? "claude" : undefined });
  const detail = await waitTerminal(created.body.execution.id);
  check(`mode ${mode} runs to completion`, created.status === 201 && detail.status === "completed",
    `${detail.steps.length} step(s)`);
  if (mode === "cross_review") {
    const r = detail.reviews[0];
    check("cross-review recorded by an independent agent", r && r.author_agent !== r.reviewer_agent && r.decision === "approved");
  }
}

const sleeper = await createTask({ prompt: "[[SLEEP]]", primary_agent: "claude" });
await sleep(1500);
const cancelled = await bjson("POST", `/api/v1/executions/${sleeper.body.execution.id}/cancel`);
const afterCancel = await waitTerminal(sleeper.body.execution.id);
check("cancel stops a running execution", cancelled.status === 200 && afterCancel.status === "cancelled");
const again = await bjson("POST", `/api/v1/executions/${sleeper.body.execution.id}/cancel`);
check("invalid transition returns 409", again.status === 409);
const retried = await bjson("POST", `/api/v1/executions/${sleeper.body.execution.id}/retry`);
check("retry creates a new execution", retried.status === 200 && retried.body.id !== sleeper.body.execution.id);
await bjson("POST", `/api/v1/executions/${retried.body.id}/cancel`);
await waitTerminal(retried.body.id);

const pipe = await createTask({ mode: "pipeline", prompt: "[[SLEEP]]", target_agents: ["claude", "gemini"] });
await sleep(1500);
const paused = await bjson("POST", `/api/v1/executions/${pipe.body.execution.id}/pause`);
check("pause reports running steps continue", paused.status === 200 && paused.body.status === "paused" &&
  (paused.body.lifecycle_note ?? "").includes("cancel"));
const resumed = await bjson("POST", `/api/v1/executions/${pipe.body.execution.id}/resume`);
check("resume", resumed.status === 200 && resumed.body.status === "running");
await bjson("POST", `/api/v1/executions/${pipe.body.execution.id}/cancel`);
await waitTerminal(pipe.body.execution.id);

const manual = await bjson("POST", "/api/v1/reviews", {
  execution_id: sleeper.body.execution.id, step_id: null, author_agent: "claude", reviewer_agent: "antigravity",
  decision: "changes_requested", summary: "e2e", findings: [{ severity: "warning", message: "m" }],
});
check("manual review with null step_id", manual.status === 201 && manual.body.step_id === null);
const patched = await bjson("PATCH", `/api/v1/reviews/${manual.body.id}`, { decision: "approved" });
check("review update", patched.status === 200 && patched.body.decision === "approved");
const selfReview = await bjson("POST", "/api/v1/reviews", { execution_id: sleeper.body.execution.id, author_agent: "gemini", reviewer_agent: "gemini" });
check("self-review rejected", selfReview.status === 422);
const reviews = await bjson("GET", "/api/v1/reviews");
check("reviews list", reviews.status === 200 && reviews.body.total >= 2);

const analytics = await bjson("GET", "/api/v1/analytics/summary");
check("analytics with partial-cost flag", analytics.status === 200 && analytics.body.cost_is_partial === true &&
  analytics.body.total_executions >= 7);
const ctx = await bjson("POST", "/api/v1/context", { execution_id: null, author_agent: "antigravity", topic: "e2e", content: "hello" });
const ctxList = await bjson("GET", "/api/v1/context?topic=e2e");
check("shared context post/list", ctx.status === 201 && ctxList.body.entries.some((e) => e.id === ctx.body.id));

// Streaming: SSE through the BFF, then a ticketed WebSocket to the backend.
const streamed = await createTask({ mode: "cross_review", primary_agent: "antigravity", auto_start: false });
const sid = streamed.body.execution.id;
const ticketRes = await bjson("POST", `/api/v1/executions/${sid}/ws-ticket`);
check("ws ticket via BFF carries trusted ws_origin", ticketRes.status === 200 &&
  ticketRes.body.ws_origin === BACKEND.replace("http", "ws"));
const wsFrames = await new Promise((resolve, reject) => {
  const frames = [];
  const ws = new WebSocket(`${ticketRes.body.ws_origin}/ws/executions/${sid}`,
    ["meridian.v1", `meridian.ticket.${ticketRes.body.ticket}`], { headers: { Origin: DASH } });
  ws.on("open", () => browser("POST", `/api/v1/executions/${sid}/start`, undefined));
  ws.on("message", (d) => frames.push(JSON.parse(String(d))));
  ws.on("close", () => resolve(frames));
  ws.on("error", reject);
  setTimeout(() => reject(new Error("ws timeout")), 30000);
});
const last = wsFrames[wsFrames.length - 1];
check("ticketed WebSocket streams live frames to completion",
  wsFrames.some((f) => f.type === "log") && last.type === "execution_status" && last.payload.status === "completed",
  `${wsFrames.length} frames`);
const sse = await browser("GET", `/api/v1/executions/${sid}/stream`, undefined, { accept: "text/event-stream" });
const sseText = await sse.text();
check("SSE through BFF replays named events and ends", sse.status === 200 && sseText.includes("event: log") &&
  sseText.includes('"status": "completed"') && !sseText.includes(TOKEN));

// --- negative / security checks --------------------------------------------
const direct = await fetch(`${BACKEND}/api/v1/tasks`);
check("backend rejects requests without token", direct.status === 401);
const wrong = await fetch(`${BACKEND}/api/v1/tasks`, { headers: { authorization: "Bearer wrong" } });
check("backend rejects an invalid token", wrong.status === 401);
const evilDirect = await fetch(`${BACKEND}/api/v1/tasks`, { headers: { authorization: `Bearer ${TOKEN}`, origin: "http://evil.example" } });
check("backend rejects a hostile Origin even with the token", evilDirect.status === 403);
check("backend rejects DNS-rebinding Host",
  (await rawStatus(`${BACKEND}/api/v1/tasks`, { host: "evil.example:8765", authorization: `Bearer ${TOKEN}` })) === 400);
const csrf = await browser("POST", "/api/v1/tasks", { title: "x", prompt: "y" }, { origin: "http://evil.example", "sec-fetch-site": "cross-site" });
check("BFF rejects cross-site POST (CSRF)", csrf.status === 403);
const noHeader = await fetch(`${DASH}/api/proxy/api/v1/tasks`, { method: "POST", headers: { origin: DASH, "content-type": "text/plain" }, body: "{}" });
check("BFF rejects POST without client header", noHeader.status === 403);
check("BFF rejects DNS-rebinding Host",
  (await rawStatus(`${DASH}/api/proxy/api/v1/tasks`, { host: "evil.example:3100", "sec-fetch-site": "same-origin" })) === 403);
const traversal = await fetch(`${DASH}/api/proxy/..%2f..%2fadmin`, { headers: { "sec-fetch-site": "same-origin" } });
check("BFF rejects non-allow-listed paths", traversal.status === 403 || traversal.status === 404);
const tasksBefore = (await bjson("GET", "/api/v1/tasks")).body.total;
await browser("POST", "/api/v1/tasks", { title: "x", prompt: "y" }, { origin: "http://evil.example" });
check("forged cross-origin POST created nothing", (await bjson("GET", "/api/v1/tasks")).body.total === tasksBefore);

const wsReject = (url, protocols, headers) => new Promise((resolve) => {
  const ws = new WebSocket(url, protocols, { headers });
  ws.on("open", () => { ws.close(); resolve("opened"); });
  ws.on("unexpected-response", (_req, res) => resolve(res.statusCode));
  ws.on("error", () => resolve("error"));
});
const t2 = (await bjson("POST", `/api/v1/executions/${sid}/ws-ticket`)).body.ticket;
const wsUrl = `${BACKEND.replace("http", "ws")}/ws/executions/${sid}`;
check("WebSocket with hostile Origin rejected", (await wsReject(wsUrl, ["meridian.v1", `meridian.ticket.${t2}`], { Origin: "http://evil.example" })) === 403);
check("WebSocket without ticket rejected", (await wsReject(wsUrl, ["meridian.v1"], { Origin: DASH })) === 403);
const t3 = (await bjson("POST", `/api/v1/executions/${sid}/ws-ticket`)).body.ticket;
await new Promise((resolve) => {
  const ws = new WebSocket(wsUrl, ["meridian.v1", `meridian.ticket.${t3}`], { headers: { Origin: DASH } });
  ws.on("open", () => ws.close());
  ws.on("close", resolve);
  ws.on("error", resolve);
});
check("WebSocket ticket cannot be reused", (await wsReject(wsUrl, ["meridian.v1", `meridian.ticket.${t3}`], { Origin: DASH })) === 403);
check("WebSocket rejects the long-lived token as a ticket",
  (await wsReject(`${wsUrl}?token=${TOKEN}`, ["meridian.v1", `meridian.ticket.${TOKEN}`], { Origin: DASH })) === 403);

// --- token exposure --------------------------------------------------------
for (const page of ["/", "/agents", "/executions", "/workspace", "/reviews", "/analytics", "/context"]) {
  const html = await (await fetch(`${DASH}${page}`)).text();
  if (html.includes(TOKEN)) check(`token absent from ${page}`, false);
}
check("token absent from all rendered pages", true);
const staticDir = path.resolve(".next/static");
const leaks = [];
const walk = (dir) => {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, e.name);
    if (e.isDirectory()) walk(full);
    else if (fs.readFileSync(full, "utf8").includes(TOKEN) ||
             /api_token|MERIDIAN_HOME|getServerApiToken|Authorization/.test(fs.readFileSync(full, "utf8"))) leaks.push(full);
  }
};
walk(staticDir);
check("client bundles contain no token or server-side token code", leaks.length === 0, leaks.slice(0, 3).join(", "));

const failed = results.filter((ok) => !ok).length;
console.log(`\n${results.length - failed}/${results.length} checks passed`);
process.exit(failed ? 1 : 0);
