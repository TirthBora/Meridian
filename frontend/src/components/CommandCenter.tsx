"use client";

import React, { useState, useEffect, useCallback } from "react";
import { api } from "@/lib/api";
import type {
  AgentPanelState,
  ExecutionMode,
  AgentId,
} from "@/lib/types";
import { AgentPanel } from "@/components/AgentPanel";
import { Button } from "@/components/ui/Button";
import {
  Sparkles,
  Layers,
  Send,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  Terminal,
} from "lucide-react";

export function CommandCenter() {
  const [panels, setPanels] = useState<AgentPanelState[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [instruction, setInstruction] = useState("");
  const [selectedMode, setSelectedMode] = useState<ExecutionMode>("parallel");
  const [selectedAgents, setSelectedAgents] = useState<AgentId[]>([
    "claude",
    "gemini",
  ]);
  const [isDispatching, setIsDispatching] = useState(false);
  const [lastDispatchedInfo, setLastDispatchedInfo] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Load panels data from backend
  const fetchPanels = useCallback(async () => {
    try {
      const res = await api.getAgentPanels();
      if (res && res.panels) {
        setPanels(res.panels);
      }
    } catch (err: unknown) {
      console.error("Failed to load agent panels:", err);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchPanels();
    // Fast polling every 2.5 seconds to keep all agent states, PIDs, and logs fresh
    const interval = setInterval(fetchPanels, 2500);
    return () => clearInterval(interval);
  }, [fetchPanels]);

  // Handle agent selection toggle
  const toggleAgent = (agentId: AgentId) => {
    if (selectedAgents.includes(agentId)) {
      if (selectedAgents.length === 1) return; // Keep at least one
      setSelectedAgents(selectedAgents.filter((id) => id !== agentId));
    } else {
      setSelectedAgents([...selectedAgents, agentId]);
    }
  };

  // Dispatch multi-agent task through Meridian Orchestration Engine
  const handleDispatch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!instruction.trim() || isDispatching) return;

    setIsDispatching(true);
    setErrorMsg(null);
    setLastDispatchedInfo(null);

    try {
      const targets = selectedAgents;
      const primary = targets[0] || "claude";
      const reviewer = targets.find((a) => a !== primary) || "gemini";

      const title =
        instruction.length > 50
          ? instruction.slice(0, 47) + "..."
          : instruction;

      const res = await api.createTask({
        title,
        prompt: instruction.trim(),
        mode: selectedMode,
        primary_agent: primary,
        reviewer_agent: reviewer,
        target_agents: targets,
        auto_start: true,
      });

      setLastDispatchedInfo(
        `Dispatched Task "${title}" (${selectedMode.toUpperCase()}) to [${targets.join(
          ", "
        )}] • Execution ID: ${res.execution.id.slice(0, 8)}`
      );
      setInstruction("");
      await fetchPanels();
    } catch (err: unknown) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to dispatch instruction to agents."
      );
    } finally {
      setIsDispatching(false);
    }
  };

  // Actions per agent panel
  const handleStopAgent = async (agentId: string) => {
    await api.stopAgent(agentId);
    await fetchPanels();
  };

  const handleRestartAgent = async (agentId: string) => {
    await api.restartAgent(agentId);
    await fetchPanels();
  };

  const handleLaunchTerminal = async (agentId: string) => {
    await api.launchAgentTerminal(agentId);
    await fetchPanels();
  };

  const handleSendSingleInstruction = async (agentId: string, text: string) => {
    await api.sendAgentInstruction(agentId, text);
    await fetchPanels();
  };

  return (
    <div className="space-y-6">
      {/* 1. Header & Central Command Banner */}
      <div className="bg-gradient-to-r from-slate-900 via-slate-900 to-slate-950 p-6 rounded-2xl border border-slate-800 shadow-2xl">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 mb-6">
          <div>
            <div className="flex items-center gap-3">
              <span className="p-2 rounded-xl bg-zinc-500/10 border border-zinc-500/30 text-zinc-400">
                <Terminal className="w-6 h-6" />
              </span>
              <h1 className="text-2xl font-bold text-slate-100 tracking-tight">
                Meridian Multi-Agent Command Center
              </h1>
            </div>
            <p className="text-sm text-slate-400 mt-1">
              Multiple Minds. One Intelligence. Orchestrating three independently authenticated CLI processes.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              onClick={fetchPanels}
              className="h-8 text-xs gap-1.5"
            >
              <RefreshCw className="w-3.5 h-3.5" /> Refresh Fleet
            </Button>
          </div>
        </div>

        {/* 2. Central Multi-Agent Instruction Box */}
        <form onSubmit={handleDispatch} className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1.5 flex items-center justify-between">
              <span className="flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-zinc-400" />
                Multi-Agent Instruction Dispatcher
              </span>
              <span className="text-[11px] text-slate-500">
                Dispatches to actual CLI processes with native configurations & worktrees
              </span>
            </label>
            <textarea
              rows={3}
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              placeholder="Enter instructions for the multi-agent system (e.g. 'Build the user authentication middleware and run security review')..."
              className="w-full px-4 py-3 bg-slate-950/80 border border-slate-700/80 rounded-xl text-slate-100 placeholder-slate-500 text-sm focus:outline-none focus:ring-2 focus:ring-zinc-500 focus:border-transparent transition-all"
            />
          </div>

          {/* Mode & Target Agents Controls */}
          <div className="flex flex-col gap-3 pt-1">
            <div className="flex flex-wrap items-center justify-between gap-4">
              {/* Mode selection buttons */}
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-slate-400 mr-1 flex items-center gap-1">
                  <Layers className="w-3.5 h-3.5" /> Mode:
                </span>
                {(
                  [
                    ["single", "Individual", "Single agent receives and executes task"],
                    ["parallel", "Parallel", "Claude Pro and Gemini execute independently"],
                    ["cross_review", "Cross-Review", "Claude Pro implements, Gemini reviews with structured findings"],
                    ["collaborative", "Collaborative", "Coordinated 2-agent workflow: Plan → Research → Integration"],
                    ["consensus", "Consensus", "Both analyze independently; Claude Pro synthesizes agreements & risks"],
                  ] as const
                ).map(([modeVal, modeLabel]) => (
                  <button
                    key={modeVal}
                    type="button"
                    onClick={() => setSelectedMode(modeVal as ExecutionMode)}
                    className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
                      selectedMode === modeVal
                        ? "bg-zinc-500 text-slate-950 shadow-md shadow-zinc-500/20 font-semibold"
                        : "bg-slate-800 text-slate-300 hover:bg-slate-700/80"
                    }`}
                  >
                    {modeLabel}
                  </button>
                ))}
              </div>

              {/* Submit Button */}
              <Button
                type="submit"
                variant="primary"
                disabled={!instruction.trim() || isDispatching}
                className="px-5 py-2 font-semibold text-xs tracking-wide shrink-0"
              >
                {isDispatching ? (
                  <>Dispatching...</>
                ) : (
                  <>
                    <Send className="w-3.5 h-3.5 mr-2" /> Dispatch Instruction
                  </>
                )}
              </Button>
            </div>

            {/* Target agent selection chips & active mode description */}
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400 border-t border-slate-800/80 pt-2.5">
              <div className="flex items-center gap-2">
                <span className="text-slate-400">Target Fleet:</span>
                {(
                  [
                    ["claude", "Claude Pro (cpro)", false],
                    ["gemini", "Gemini-backed (claude)", false],
                    ["antigravity", "Antigravity (Paused - Quota)", true],
                  ] as const
                ).map(([agentKey, agentLabel, isPaused]) => {
                  const active = selectedAgents.includes(agentKey as AgentId);
                  return (
                    <button
                      key={agentKey}
                      type="button"
                      disabled={isPaused}
                      onClick={() => !isPaused && toggleAgent(agentKey as AgentId)}
                      className={`px-2.5 py-1 rounded-md text-xs font-mono transition-all border ${
                        isPaused
                          ? "bg-slate-950/60 border-zinc-800/30 text-zinc-500/70 cursor-not-allowed opacity-60"
                          : active
                          ? "bg-slate-800 border-zinc-500/50 text-zinc-300"
                          : "bg-slate-950 border-slate-800 text-slate-500 hover:text-slate-400"
                      }`}
                      title={isPaused ? "Antigravity is paused due to quota limitations" : undefined}
                    >
                      {isPaused ? "⏸ " : active ? "✓ " : "+ "}
                      {agentLabel}
                    </button>
                  );
                })}
              </div>

              <div className="text-[11px] text-slate-500 italic">
                {selectedMode === "single" && "1 agent executes directly in its isolated worktree."}
                {selectedMode === "parallel" && "Claude Pro and Gemini execute independently and concurrently."}
                {selectedMode === "cross_review" && "Forward & reverse cross-review with structured findings."}
                {selectedMode === "collaborative" && "Coordinated subtasks with plan exchange and integration."}
                {selectedMode === "consensus" && "Independent analysis followed by synthesis of agreements & risks."}
              </div>
            </div>
          </div>
        </form>

        {/* Dispatch Status Feedback */}
        {lastDispatchedInfo && (
          <div className="mt-4 p-3 bg-zinc-950/40 border border-zinc-800/40 rounded-lg text-zinc-300 text-xs flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-zinc-400" />
            <span>{lastDispatchedInfo}</span>
          </div>
        )}

        {errorMsg && (
          <div className="mt-4 p-3 bg-zinc-950/40 border border-zinc-800/40 rounded-lg text-zinc-300 text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-zinc-400" />
            <span>{errorMsg}</span>
          </div>
        )}
      </div>

      {/* 3. Three Independent Agent Panels (3-Column Grid) */}
      <div>
        <div className="flex items-center justify-between mb-3 px-1">
          <h2 className="text-sm font-semibold text-slate-300 tracking-wide uppercase flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-zinc-400" />
            Independent CLI Process Execution Sessions
          </h2>
          <span className="text-xs text-slate-500">
            Real-time live terminal streams & process management
          </span>
        </div>

        {isLoading ? (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            {[1, 2, 3].map((i) => (
              <div
                key={i}
                className="h-[680px] bg-slate-900/60 rounded-xl border border-slate-800 animate-pulse flex items-center justify-center text-slate-600 text-xs"
              >
                Loading Agent Process Session {i}...
              </div>
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            {panels.map((panel) => (
              <AgentPanel
                key={panel.agent_id}
                panel={panel}
                onStop={handleStopAgent}
                onRestart={handleRestartAgent}
                onLaunchTerminal={handleLaunchTerminal}
                onSendInstruction={handleSendSingleInstruction}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
