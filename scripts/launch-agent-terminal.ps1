<#
.SYNOPSIS
  Opens a PowerShell window prepared for one Meridian agent CLI.

.DESCRIPTION
  Sets the window title, changes to the agent's worktree and isolates the
  environment so each CLI uses only its own profile:
    claude  (cpro)  CLAUDE_CONFIG_DIR = ~/.claude-pro, every ANTHROPIC_* removed
    gemini  (claude) default ~/.claude profile, routing variables re-read from the
                    user's persistent environment (HKCU\Environment)
  It never starts the CLI, never prints credential values, never starts or
  configures LiteLLM, and refuses Antigravity (paused; reactivate manually,
  see docs/OPERATIONS.md).

.PARAMETER AgentId
  claude | gemini | antigravity (aliases: cpro, agy).
.PARAMETER Worktree
  The agent's worktree directory (must exist).
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("claude", "cpro", "gemini", "antigravity", "agy")]
    [string]$AgentId,

    [Parameter(Mandatory = $true)]
    [string]$Worktree
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $Worktree -PathType Container)) {
    Write-Host "Worktree not found: $Worktree" -ForegroundColor Red
    return
}
$Worktree = (Resolve-Path -LiteralPath $Worktree).Path

$Routing = @('ANTHROPIC_BASE_URL', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN')
$Inherited = @('ANTHROPIC_MODEL', 'CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'CLAUDE_CONFIG_DIR') + $Routing

function Clear-AgentEnv {
    foreach ($name in $Inherited) { Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue }
    Get-ChildItem Env: | Where-Object { $_.Name -like 'MERIDIAN_*' } |
        ForEach-Object { Remove-Item -LiteralPath "Env:$($_.Name)" -ErrorAction SilentlyContinue }
}

switch ($AgentId.ToLower()) {
    { $_ -in 'claude', 'cpro' } {
        Clear-AgentEnv
        $env:CLAUDE_CONFIG_DIR = Join-Path $env:USERPROFILE '.claude-pro'
        $Title = '[MERIDIAN] Claude Pro (cpro)'
        $Note = 'Profile ~/.claude-pro, direct Anthropic (no proxy variables). Start with: cpro'
    }
    { $_ -in 'gemini' } {
        Clear-AgentEnv
        $missing = @()
        foreach ($name in $Routing) {
            $value = [Environment]::GetEnvironmentVariable($name, 'User')
            if ($value) { Set-Item -LiteralPath "Env:$name" -Value $value } elseif ($name -eq 'ANTHROPIC_BASE_URL') { $missing += $name }
        }
        $Title = '[MERIDIAN] Gemini-backed Claude (claude)'
        $Note = 'Default ~/.claude profile; routing from your user environment. Start with: claude'
        if ($missing) { $Note += "  WARNING: $($missing -join ', ') is not set for this user." }
        try {
            $base = [Environment]::GetEnvironmentVariable('ANTHROPIC_BASE_URL', 'User')
            if ($base) {
                Invoke-RestMethod -Uri ($base.TrimEnd('/') + '/health/liveliness') -TimeoutSec 2 | Out-Null
                $Note += '  Proxy: reachable.'
            }
        } catch { $Note += '  Proxy: NOT reachable (start LiteLLM yourself; see docs/OPERATIONS.md).' }
    }
    { $_ -in 'antigravity', 'agy' } {
        Write-Host 'Antigravity is paused (quota unavailable). Reactivate it manually; see docs/OPERATIONS.md.' -ForegroundColor Yellow
        return
    }
}

$host.UI.RawUI.WindowTitle = $Title
Set-Location -LiteralPath $Worktree
Write-Host $Title
Write-Host "Worktree: $Worktree"
Write-Host $Note
Write-Host ''
