"use client";

import React, { useState, useRef, useEffect } from "react";
import type { AgentPanelState } from "@/lib/types";
import { Button } from "@/components/ui/Button";
import { Badge } from "@/components/ui/Badge";
import {
  Terminal,
  Play,
  Square,
  RotateCw,
  ExternalLink,
  Send,
  AlertTriangle,
  Cpu,
  FolderGit2,
  CheckCircle2,
  Clock,
  Trash2,
} from "lucide-react";

interface AgentPanelProps {
  panel: AgentPanelState;
  onStop: (agentId: string) => Promise<void>;
  onRestart: (agentId: string) => Promise<void>;
  onLaunchTerminal: (agentId: string) => Promise<void>;
  onSendInstruction: (agentId: string, instruction: string) => Promise<void>;
}

export function AgentPanel({
  panel,
  onStop,
  onRestart,
  onLaunchTerminal,
  onSendInstruction,
}: AgentPanelProps) {
  const [inlineInput, setInlineInput] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const [autoScroll, setAutoScroll] = useState(true);
  const [clearedLogsCount, setClearedLogsCount] = useState(0);

  const logsEndRef = useRef<HTMLDivElement>(null);
  const terminalScrollRef = useRef<HTMLDivElement>(null);

  const displayedLogs = panel.recent_logs.slice(clearedLogsCount);

  useEffect(() => {
    if (autoScroll && logsEndRef.current) {
      logsEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [displayedLogs, autoScroll]);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inlineInput.trim() || isSubmitting) return;

    const text = inlineInput.trim();
    setInlineInput("");
    setIsSubmitting(true);
    try {
      await onSendInstruction(panel.agent_id, text);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleAction = async (action: string, fn: () => Promise<void>) => {
    setActionLoading(action);
    try {
      await fn();
    } finally {
      setActionLoading(null);
    }
  };

  // Status visual variants
  const statusColors: Record<string, string> = {
    running: "bg-zinc-500/10 text-zinc-400 border-zinc-500/30",
    idle: "bg-slate-500/10 text-slate-400 border-slate-500/30",
    paused: "bg-zinc-500/10 text-zinc-400 border-zinc-500/30",
    stopped: "bg-zinc-500/10 text-zinc-400 border-zinc-500/30",
    error: "bg-zinc-500/10 text-zinc-400 border-zinc-500/30",
  };

  const statusDot: Record<string, string> = {
    running: "bg-zinc-400 animate-pulse",
    idle: "bg-slate-400",
    paused: "bg-zinc-400",
    stopped: "bg-zinc-400",
    error: "bg-zinc-400",
  };

  const agentThemeColors: Record<string, { border: string; header: string; badge: string }> = {
    claude: {
      border: "border-zinc-500/30 hover:border-zinc-500/50",
      header: "bg-zinc-950/20 text-zinc-300",
      badge: "bg-zinc-500/10 text-zinc-400 border-zinc-500/30",
    },
    gemini: {
      border: "border-zinc-500/30 hover:border-zinc-500/50",
      header: "bg-zinc-950/20 text-zinc-300",
      badge: "bg-zinc-500/10 text-zinc-400 border-zinc-500/30",
    },
    antigravity: {
      border: "border-zinc-500/30 hover:border-zinc-500/50",
      header: "bg-zinc-950/20 text-zinc-300",
      badge: "bg-zinc-500/10 text-zinc-400 border-zinc-500/30",
    },
  };

  const theme = agentThemeColors[panel.agent_id] || {
    border: "border-slate-800",
    header: "bg-slate-900 text-slate-300",
    badge: "bg-slate-800 text-slate-400 border-slate-700",
  };

  return (
    <div
      className={`flex flex-col bg-slate-900/90 rounded-xl border ${theme.border} shadow-xl overflow-hidden transition-all duration-200 h-[680px]`}
    >
      {/* 1. Panel Header */}
      <div className={`p-4 border-b border-slate-800 flex items-center justify-between ${theme.header}`}>
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-slate-800/80 border border-slate-700">
            <Terminal className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="font-semibold text-slate-100 text-base">{panel.name}</h3>
              <span className={`px-2 py-0.5 text-xs font-mono rounded border ${theme.badge}`}>
                {panel.cli_command}
              </span>
            </div>
            <p className="text-xs text-slate-400 truncate max-w-[220px]" title={panel.account}>
              {panel.account}
            </p>
          </div>
        </div>

        {/* Status Pill */}
        <div className="flex items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${
              statusColors[panel.status] || statusColors.idle
            }`}
          >
            <span className={`w-2 h-2 rounded-full ${statusDot[panel.status] || statusDot.idle}`} />
            {panel.agent_id === "antigravity" || panel.status === "paused"
              ? "PAUSED (QUOTA LIMIT)"
              : panel.status.toUpperCase()}
          </span>
        </div>
      </div>

      {/* 2. Process Metadata & Workspace Details */}
      <div className="px-4 py-2 bg-slate-950/60 border-b border-slate-800/80 text-xs text-slate-400 grid grid-cols-3 gap-2">
        <div className="flex items-center gap-1.5 truncate">
          <Cpu className="w-3.5 h-3.5 text-slate-500 shrink-0" />
          <span>PID:</span>
          {panel.pid ? (
            <span className="font-mono text-zinc-400 font-semibold">{panel.pid}</span>
          ) : (
            <span className="font-mono text-slate-500">—</span>
          )}
        </div>

        <div className="flex items-center gap-1.5 truncate">
          <FolderGit2 className="w-3.5 h-3.5 text-slate-500 shrink-0" />
          <span className="truncate" title={panel.branch}>
            {panel.branch}
          </span>
        </div>

        <div className="flex items-center gap-1.5 truncate">
          <span className="text-slate-500 font-mono text-[10px] uppercase">CFG:</span>
          <span className="truncate font-mono text-[11px] text-slate-300" title={panel.config_dir || "default"}>
            {panel.config_dir || "default"}
          </span>
        </div>
      </div>

      {/* 3. Active Task & Current Activity */}
      <div className="px-4 py-2.5 bg-slate-950/40 border-b border-slate-800 text-xs flex flex-col gap-1">
        <div className="flex items-center justify-between">
          <span className="text-slate-400 font-medium">Active Task:</span>
          {panel.active_task_title ? (
            <span className="text-slate-200 font-medium truncate max-w-[200px]" title={panel.active_task_title}>
              {panel.active_task_title}
            </span>
          ) : (
            <span className="text-slate-500 italic">None (Awaiting instruction)</span>
          )}
        </div>

        <div className="flex items-center gap-1.5 text-slate-300">
          {panel.status === "running" ? (
            <Clock className="w-3.5 h-3.5 text-zinc-400 animate-spin" />
          ) : (
            <CheckCircle2 className="w-3.5 h-3.5 text-slate-500" />
          )}
          <span className="truncate font-mono text-[11px] text-slate-300">
            {panel.current_activity}
          </span>
        </div>
      </div>

      {/* 4. Error Alert (if present) */}
      {panel.last_error && (
        <div className="px-4 py-2 bg-zinc-950/40 border-b border-zinc-800/50 text-zinc-300 text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0 text-zinc-400" />
          <span className="truncate">{panel.last_error}</span>
        </div>
      )}

      {/* 5. Live Terminal Output */}
      <div className="flex-1 flex flex-col bg-black/80 relative min-h-0">
        {/* Terminal Header Bar */}
        <div className="px-3 py-1 bg-slate-950 border-b border-slate-800/80 flex items-center justify-between text-[11px] text-slate-400">
          <span className="font-mono text-slate-500">LIVE PROCESS OUTPUT</span>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setAutoScroll(!autoScroll)}
              className={`px-1.5 py-0.5 rounded text-[10px] ${
                autoScroll ? "bg-slate-800 text-slate-300" : "text-slate-500"
              }`}
              title="Toggle Auto Scroll"
            >
              Auto-scroll: {autoScroll ? "ON" : "OFF"}
            </button>
            <button
              onClick={() => setClearedLogsCount(panel.recent_logs.length)}
              className="p-1 hover:text-slate-200 text-slate-500 rounded"
              title="Clear View"
            >
              <Trash2 className="w-3 h-3" />
            </button>
          </div>
        </div>

        {/* Terminal Scroll View */}
        <div
          ref={terminalScrollRef}
          className="flex-1 p-3 font-mono text-xs overflow-y-auto space-y-1 select-text scrollbar-thin scrollbar-thumb-slate-800"
        >
          {displayedLogs.length === 0 ? (
            <div className="text-slate-600 text-center py-8 italic font-sans text-xs">
              No recent process output. Send an instruction below or launch the process.
            </div>
          ) : (
            displayedLogs.map((log, idx) => {
              const isErr = log.stream === "stderr";
              const isSys = log.stream === "system";

              return (
                <div key={idx} className="leading-relaxed break-words">
                  <span className="text-slate-600 mr-2 text-[10px]">
                    {new Date(log.timestamp).toLocaleTimeString()}
                  </span>
                  {isSys ? (
                    <span className="text-zinc-400/90 font-medium">{log.text}</span>
                  ) : isErr ? (
                    <span className="text-zinc-400">{log.text}</span>
                  ) : (
                    <span className="text-slate-300">{log.text}</span>
                  )}
                </div>
              );
            })
          )}
          <div ref={logsEndRef} />
        </div>
      </div>

      {/* 6. Control Actions & Interactive Input */}
      <div className="p-3 bg-slate-950 border-t border-slate-800 flex flex-col gap-2">
        {/* Antigravity Quota Notice Banner */}
        {panel.agent_id === "antigravity" && (
          <div className="px-3 py-1.5 rounded-lg bg-zinc-950/40 border border-zinc-800/40 text-[11px] text-zinc-300 flex items-center gap-2">
            <AlertTriangle className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
            <span>Temporarily paused due to quota limits. Ready for reactivation once quota resets.</span>
          </div>
        )}

        {/* Quick Toolbar */}
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            {panel.status === "running" ? (
              <Button
                size="sm"
                variant="danger"
                disabled={actionLoading !== null}
                onClick={() => handleAction("stop", () => onStop(panel.agent_id))}
                className="h-7 text-xs px-2.5"
              >
                <Square className="w-3 h-3 mr-1" /> Stop
              </Button>
            ) : (
              <Button
                size="sm"
                variant="secondary"
                disabled={actionLoading !== null}
                onClick={() => handleAction("restart", () => onRestart(panel.agent_id))}
                className="h-7 text-xs px-2.5"
              >
                <RotateCw className="w-3 h-3 mr-1" /> Restart
              </Button>
            )}
          </div>

          <Button
            size="sm"
            variant="ghost"
            disabled={actionLoading !== null || panel.agent_id === "antigravity"}
            onClick={() => handleAction("terminal", () => onLaunchTerminal(panel.agent_id))}
            className="h-7 text-xs px-2 text-zinc-400 hover:text-zinc-300 hover:bg-zinc-950/30 disabled:opacity-40 disabled:hover:bg-transparent"
            title={
              panel.agent_id === "antigravity"
                ? "Terminal launch disabled while Antigravity is paused"
                : "Open Dedicated Native PowerShell Terminal Window on Windows"
            }
          >
            <ExternalLink className="w-3.5 h-3.5 mr-1" /> Open Terminal Window
          </Button>
        </div>

        {/* Direct Inline Instruction Input */}
        <form onSubmit={handleSend} className="flex gap-2">
          <input
            type="text"
            value={inlineInput}
            onChange={(e) => setInlineInput(e.target.value)}
            disabled={isSubmitting || panel.status === "running" || panel.agent_id === "antigravity"}
            placeholder={
              panel.agent_id === "antigravity"
                ? "Antigravity paused due to quota limitations"
                : `Send instruction to ${panel.cli_command}...`
            }
            className="flex-1 px-3 py-1.5 text-xs bg-slate-900 border border-slate-700/80 rounded-lg text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-zinc-500 disabled:opacity-50 disabled:cursor-not-allowed"
          />
          <Button
            type="submit"
            size="sm"
            variant="primary"
            disabled={!inlineInput.trim() || isSubmitting || panel.status === "running" || panel.agent_id === "antigravity"}
            className="h-8 px-3 disabled:opacity-40"
          >
            <Send className="w-3.5 h-3.5" />
          </Button>
        </form>
      </div>
    </div>
  );
}
