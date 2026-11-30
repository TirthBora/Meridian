"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Card } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ApiError, meridianApi } from "@/lib/api";
import { formatTimestamp } from "@/lib/formatters";
import type { AgentMessage, MessageType } from "@/lib/types";

const TYPE_LABEL: Record<MessageType, string> = {
  task_assignment: "Assignment",
  plan: "Plan",
  finding: "Finding",
  review: "Review",
  question: "Question",
  response: "Response",
  decision: "Decision",
  test_result: "Test result",
  integration_result: "Worktree changes",
  escalation: "Escalation",
};

export interface ExecutionMessagesProps {
  executionId: string;
  taskId: string;
  /** Bumped by the parent when the stream reports a new message. */
  refreshKey?: number;
}

/** The structured agent-to-agent thread of one execution, plus a reply box. */
export function ExecutionMessages({ executionId, taskId, refreshKey = 0 }: ExecutionMessagesProps) {
  const [messages, setMessages] = useState<AgentMessage[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [showAssignments, setShowAssignments] = useState(false);
  const [recipient, setRecipient] = useState("all");
  const [draft, setDraft] = useState("");
  const [posting, setPosting] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await meridianApi.listMessages({ execution_id: executionId, limit: 500 });
      setMessages(res.messages);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load messages.");
    }
  }, [executionId]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const post = async () => {
    if (!draft.trim()) return;
    setPosting(true);
    try {
      await meridianApi.postMessage({
        task_id: taskId,
        execution_id: executionId,
        sender: "user",
        recipient,
        message_type: "response",
        content: draft.trim(),
      });
      setDraft("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to post message.");
    } finally {
      setPosting(false);
    }
  };

  const visible = messages.filter((m) => showAssignments || m.message_type !== "task_assignment");

  return (
    <section className="space-y-3" data-testid="execution-messages">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-mono text-xs font-semibold uppercase tracking-wider text-muted">
          Agent Communication ({messages.length})
        </h3>
        <label className="flex items-center gap-2 font-mono text-[11px] text-subtle">
          <input
            type="checkbox"
            checked={showAssignments}
            onChange={(e) => setShowAssignments(e.target.checked)}
          />
          Show assignments
        </label>
      </div>
      {error ? <p className="font-mono text-[11px] text-zinc-400">{error}</p> : null}
      {visible.length === 0 ? (
        <p className="font-mono text-[11px] text-subtle">No messages yet.</p>
      ) : (
        <div className="space-y-2">
          {visible.map((m) => (
            <Card key={m.id} className="p-3">
              <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                <Badge variant={m.message_type === "finding" || m.message_type === "question" ? "solid" : "outline"}>
                  {TYPE_LABEL[m.message_type] ?? m.message_type}
                </Badge>
                <span className="text-foreground">{m.sender}</span>
                <span className="text-subtle">→</span>
                <span className="text-foreground">{m.recipient}</span>
                <span className="ml-auto text-subtle">{formatTimestamp(m.created_at)}</span>
              </div>
              <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words font-mono text-xs text-foreground">
                {m.content}
              </pre>
              {m.related_files.length > 0 ? (
                <p className="mt-1 font-mono text-[11px] text-subtle">
                  Files: {m.related_files.slice(0, 12).join(", ")}
                  {m.related_files.length > 12 ? " ..." : ""}
                </p>
              ) : null}
            </Card>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="Message recipient"
          value={recipient}
          onChange={(e) => setRecipient(e.target.value)}
          className="rounded border border-border bg-background px-2 py-1 font-mono text-xs text-foreground"
        >
          <option value="all">to all agents</option>
          <option value="claude">to claude</option>
          <option value="gemini">to gemini</option>
        </select>
        <input
          aria-label="Message to agents"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Note for the agents' next step (e.g. answer a question)"
          className="min-w-[16rem] flex-1 rounded border border-border bg-background px-2 py-1 font-mono text-xs text-foreground"
        />
        <Button size="sm" variant="secondary" disabled={posting || !draft.trim()} onClick={post}>
          {posting ? "Posting..." : "Post"}
        </Button>
      </div>
    </section>
  );
}
