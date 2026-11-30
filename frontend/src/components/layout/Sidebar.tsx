"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { clsx } from "clsx";
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  HeartPulse,
  ShieldCheck,
  GitPullRequest,
  LayoutDashboard,
  MessageSquareShare,
  TerminalSquare,
} from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/workspace", label: "Workspace", icon: TerminalSquare },
  { href: "/agents", label: "Agents", icon: Bot },
  { href: "/executions", label: "Executions", icon: Activity },
  { href: "/reviews", label: "Cross-Reviews", icon: GitPullRequest },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/approvals", label: "Approvals", icon: ShieldCheck },
  { href: "/memory", label: "Memory", icon: BookOpen },
  { href: "/context", label: "Context Bus", icon: MessageSquareShare },
  { href: "/health", label: "Health", icon: HeartPulse },
];

export function Sidebar() {
  const pathname = usePathname();

  return (
    <aside className="flex w-56 shrink-0 flex-col border-r border-border bg-background">
      <div className="flex h-14 items-center gap-2.5 border-b border-border px-4">
        <div className="flex h-6 w-6 items-center justify-center rounded border border-zinc-400 bg-zinc-100 font-mono text-xs font-bold text-zinc-950">
          M
        </div>
        <div className="min-w-0">
          <div className="font-mono text-xs font-semibold tracking-widest text-foreground">
            MERIDIAN
          </div>
          <div className="truncate font-mono text-[10px] text-subtle">
            v0.2.0 // ORCHESTRATOR
          </div>
        </div>
      </div>

      <nav aria-label="Primary navigation" className="flex-1 space-y-1 p-3">
        {NAV_ITEMS.map((item) => {
          const isActive =
            item.href === "/"
              ? pathname === "/"
              : pathname === item.href || (pathname ?? "").startsWith(`${item.href}/`);
          const Icon = item.icon;

          return (
            <Link
              key={item.href}
              href={item.href}
              className={clsx(
                "flex items-center gap-2.5 rounded-md px-3 py-2 text-xs font-medium transition-colors",
                isActive
                  ? "border border-border-strong bg-surface text-foreground"
                  : "border border-transparent text-muted hover:bg-surface/60 hover:text-foreground"
              )}
            >
              <Icon className="h-3.5 w-3.5 shrink-0" />
              <span>{item.label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-border p-4">
        <p className="font-mono text-[10px] uppercase tracking-wider text-subtle">
          Multiple Minds.
        </p>
        <p className="font-mono text-[10px] uppercase tracking-wider text-muted">
          One Intelligence.
        </p>
      </div>
    </aside>
  );
}
