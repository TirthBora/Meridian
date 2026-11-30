"use client";

import React from "react";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import type { PlanPreview } from "@/lib/types";

/** Server-side dry run of a task: what Meridian will run, on which agent, and why. */
export function PlanPreviewPanel({ preview, onClose }: { preview: PlanPreview; onClose: () => void }) {
  const a = preview.analysis;
  return (
    <Card aria-label="Plan preview">
      <CardHeader>
        <CardTitle>Plan Preview (server)</CardTitle>
        <div className="flex items-center gap-2">
          <Badge variant="solid">{preview.mode}</Badge>
          <Button type="button" variant="ghost" onClick={onClose}>
            Close
          </Button>
        </div>
      </CardHeader>

      {a ? (
        <div className="mb-4 space-y-1 rounded border border-border bg-background p-3 font-mono text-xs">
          <div className="text-muted">
            kind <span className="text-foreground">{a.kind}</span> · complexity{" "}
            <span className="text-foreground">{a.complexity}</span>
          </div>
          <ul className="list-inside list-disc text-zinc-300">
            {a.rationale.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <ol className="space-y-2">
        {preview.steps.map((s) => (
          <li
            key={s.order}
            className="flex items-center justify-between rounded border border-border bg-background px-3 py-2 font-mono text-xs"
          >
            <span>
              <span className="text-muted">{s.order}.</span> {s.step_type}
              {s.depends_on.length ? (
                <span className="text-muted"> ← after {s.depends_on.join(", ")}</span>
              ) : null}
            </span>
            <Badge variant="outline">{s.agent_id}</Badge>
          </li>
        ))}
      </ol>

      {preview.approval_reasons.length ? (
        <p className="mt-4 border-l-2 border-zinc-300 pl-3 font-mono text-xs text-foreground">
          Needs your approval before it starts: {preview.approval_reasons.join(", ")}
        </p>
      ) : (
        <p className="mt-4 font-mono text-xs text-muted">No approval gate for this task.</p>
      )}

      {preview.relevant_files.length ? (
        <div className="mt-3 font-mono text-[11px] text-muted">
          Relevant files: {preview.relevant_files.join(", ")}
        </div>
      ) : null}
    </Card>
  );
}
