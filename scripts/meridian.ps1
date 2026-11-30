<#
.SYNOPSIS
  Meridian service launcher: doctor | start | stop | status

.DESCRIPTION
  start   Runs the doctor, then starts (only what is not already running):
            1. LiteLLM from your EXISTING config (never modified), if the Gemini proxy is down
            2. the FastAPI backend (127.0.0.1:8000)
            3. the Next.js dashboard (127.0.0.1:3000), building it once if needed
          waits for each health endpoint, then opens the dashboard.
          A service that fails to become healthy is reported, NOT restarted in a loop.
  stop    Stops only the processes this launcher started (PID files under
          ~/.meridian/run, verified against the process command line). Services
          you started yourself are never touched.
  status  Shows each service, its PID (if launched here) and health.
  doctor  Prerequisite checks (python -m meridian.ops.doctor). Read-only.

  Never logs into accounts, switches accounts, prints credentials, or starts an agent CLI.
  Antigravity stays paused unless you reactivate it yourself.

.PARAMETER Python
  Python interpreter with Meridian's backend dependencies (default: backend\.venv, else $env:MERIDIAN_PYTHON).
.PARAMETER ApproveMigrations
  Explicitly approve upgrading an existing database at this start (a backup is taken first).
.PARAMETER NoBrowser
  Do not open the dashboard.
#>
param(
    [Parameter(Position = 0)][ValidateSet('start', 'stop', 'status', 'doctor')][string]$Command = 'status',
    [string]$Python = $env:MERIDIAN_PYTHON,
    [switch]$ApproveMigrations,
    [switch]$NoBrowser,
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 3000
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Frontend = Join-Path $Root 'frontend'
$MeridianHome = if ($env:MERIDIAN_HOME) { $env:MERIDIAN_HOME } else { Join-Path $HOME '.meridian' }
$RunDir = Join-Path $MeridianHome 'run'
$LogDir = Join-Path $MeridianHome 'logs'
New-Item -ItemType Directory -Force $RunDir, $LogDir | Out-Null

if (-not $Python) {
    $venv = Join-Path $Backend '.venv\Scripts\python.exe'
    $Python = if (Test-Path $venv) { $venv } else { (Get-Command python -ErrorAction SilentlyContinue).Source }
}

function Test-Http([string]$Url) {
    try { $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3; return ($r.StatusCode -ge 200 -and $r.StatusCode -lt 300) } catch { return $false }
}
function Wait-Http([string]$Url, [int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) { if (Test-Http $Url) { return $true }; Start-Sleep -Milliseconds 700 }
    return $false
}
function Get-Owned([string]$Name) {
    # The launcher-started process for $Name, only if the PID still belongs to that command.
    $pidFile = Join-Path $RunDir "$Name.json"
    if (-not (Test-Path $pidFile)) { return $null }
    $rec = Get-Content $pidFile -Raw | ConvertFrom-Json
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$($rec.pid)" -ErrorAction SilentlyContinue
    if ($p -and $p.CommandLine -and $p.CommandLine.Contains($rec.marker)) { return $rec }
    Remove-Item $pidFile -ErrorAction SilentlyContinue   # stale: the PID died or was reused
    return $null
}
function Start-Owned([string]$Name, [string]$Exe, [string[]]$ArgList, [string]$Cwd, [string]$Marker, [hashtable]$Env = @{}) {
    $old = @{}
    foreach ($k in $Env.Keys) { $old[$k] = [Environment]::GetEnvironmentVariable($k, 'Process'); [Environment]::SetEnvironmentVariable($k, $Env[$k], 'Process') }
    try {
        $out = Join-Path $LogDir "launcher-$Name.log"
        $p = Start-Process -FilePath $Exe -ArgumentList $ArgList -WorkingDirectory $Cwd -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput $out -RedirectStandardError "$out.err"
    } finally {
        foreach ($k in $Env.Keys) { [Environment]::SetEnvironmentVariable($k, $old[$k], 'Process') }
    }
    @{ pid = $p.Id; marker = $Marker; started = (Get-Date).ToString('o') } | ConvertTo-Json | Set-Content (Join-Path $RunDir "$Name.json")
    return $p.Id
}
function Stop-Owned([string]$Name) {
    $rec = Get-Owned $Name
    if (-not $rec) { Write-Host "  $Name : not started by this launcher (left alone)"; return }
    & taskkill.exe /PID $rec.pid /T 2>$null | Out-Null       # polite first (whole tree)
    Start-Sleep -Seconds 2
    if (Get-Process -Id $rec.pid -ErrorAction SilentlyContinue) { & taskkill.exe /PID $rec.pid /T /F 2>$null | Out-Null }
    Remove-Item (Join-Path $RunDir "$Name.json") -ErrorAction SilentlyContinue
    Write-Host "  $Name : stopped (PID $($rec.pid))"
}
function Get-GeminiBase {
    $u = [Environment]::GetEnvironmentVariable('ANTHROPIC_BASE_URL', 'User')
    if (-not $u) { $u = $env:ANTHROPIC_BASE_URL }
    return $u
}

$BackendHealth = "http://127.0.0.1:$BackendPort/health"
$FrontendUrl = "http://127.0.0.1:$FrontendPort"

switch ($Command) {
    'doctor' {
        Push-Location $Backend; try { & $Python -m meridian.ops.doctor; exit $LASTEXITCODE } finally { Pop-Location }
    }
    'status' {
        $base = Get-GeminiBase
        $rows = @(
            @{ n = 'litellm'; ok = ($base -and (Test-Http ($base.TrimEnd('/') + '/health/liveliness'))) },
            @{ n = 'backend'; ok = (Test-Http $BackendHealth) },
            @{ n = 'frontend'; ok = (Test-Http $FrontendUrl) }
        )
        foreach ($r in $rows) {
            $own = Get-Owned $r.n
            $who = if ($own) { "launcher PID $($own.pid)" } else { 'not launched here' }
            '{0,-9} {1,-8} {2}' -f $r.n, $(if ($r.ok) { 'healthy' } else { 'offline' }), $who
        }
    }
    'stop' {
        Write-Host 'Stopping services started by this launcher...'
        foreach ($n in 'frontend', 'backend', 'litellm') { Stop-Owned $n }
    }
    'start' {
        if (-not $Python -or -not (Test-Path $Python)) { throw "No Python found. Create backend\.venv (see README) or pass -Python." }
        Write-Host '== Prerequisites'
        Push-Location $Backend
        try { & $Python -m meridian.ops.doctor; $doctor = $LASTEXITCODE } finally { Pop-Location }
        if ($doctor -ne 0) { Write-Host 'Doctor reported failures (above). Starting what can start; fix the rest.' -ForegroundColor Yellow }

        Write-Host '== LiteLLM (Gemini-backed agent proxy)'
        $base = Get-GeminiBase
        if (-not $base) { Write-Host '  ANTHROPIC_BASE_URL not set for your user: Gemini-backed agent unavailable.' -ForegroundColor Yellow }
        elseif (Test-Http ($base.TrimEnd('/') + '/health/liveliness')) { Write-Host "  already running at $base (not touched)" }
        else {
            $exe = if ($env:MERIDIAN_LITELLM_EXE) { $env:MERIDIAN_LITELLM_EXE } else { Join-Path $HOME '.local\share\litellm-gemini\Scripts\litellm.exe' }
            $cfg = if ($env:MERIDIAN_LITELLM_CONFIG) { $env:MERIDIAN_LITELLM_CONFIG } else { Join-Path $HOME '.config\litellm\config.yaml' }
            $port = ([uri]$base).Port
            if ((Test-Path $exe) -and (Test-Path $cfg)) {
                $id = Start-Owned 'litellm' $exe @('--config', "`"$cfg`"", '--port', "$port", '--max_tokens', '65535') $HOME 'litellm'
                if (Wait-Http ($base.TrimEnd('/') + '/health/liveliness') 60) { Write-Host "  started (PID $id)" }
                else { Write-Host "  did not become healthy; see $LogDir\launcher-litellm.log (not retried)" -ForegroundColor Yellow }
            } else { Write-Host '  LiteLLM executable/config not found; set MERIDIAN_LITELLM_EXE / MERIDIAN_LITELLM_CONFIG' -ForegroundColor Yellow }
        }

        Write-Host '== Backend'
        if (Test-Http $BackendHealth) { Write-Host "  already running on port $BackendPort (no duplicate started)" }
        else {
            $envs = @{
                MERIDIAN_PORT         = "$BackendPort"
                MERIDIAN_CORS_ORIGINS = "[`"http://localhost:$FrontendPort`",`"http://127.0.0.1:$FrontendPort`"]"
            }
            if ($ApproveMigrations) { $envs['MERIDIAN_APPROVE_MIGRATIONS'] = '1'; Write-Host '  database upgrade approved for this start (backup first)' }
            $id = Start-Owned 'backend' $Python @('-m', 'uvicorn', 'meridian.main:app', '--host', '127.0.0.1', '--port', "$BackendPort") $Backend 'meridian.main:app' $envs
            if (Wait-Http $BackendHealth 45) { Write-Host "  healthy (PID $id)" }
            else {
                Write-Host "  did not become healthy. Last log lines ($LogDir\launcher-backend.log.err):" -ForegroundColor Red
                Get-Content "$LogDir\launcher-backend.log.err" -Tail 15 -ErrorAction SilentlyContinue
                Write-Host '  If it asks for migration approval: back up, then re-run with -ApproveMigrations.' -ForegroundColor Yellow
                exit 1
            }
        }

        Write-Host '== Dashboard'
        if (Test-Http $FrontendUrl) { Write-Host "  already running on port $FrontendPort (no duplicate started)" }
        else {
            $node = (Get-Command node -ErrorAction Stop).Source
            $next = Join-Path $Frontend 'node_modules\next\dist\bin\next'
            if (-not (Test-Path $next)) { throw 'frontend dependencies missing: cd frontend; pnpm install --frozen-lockfile' }
            if (-not (Test-Path (Join-Path $Frontend '.next\BUILD_ID'))) {
                Write-Host '  building once (next build)...'
                Push-Location $Frontend; try { & $node $next build | Out-Null; if ($LASTEXITCODE -ne 0) { throw 'next build failed' } } finally { Pop-Location }
            }
            $id = Start-Owned 'frontend' $node @("`"$next`"", 'start', '-H', '127.0.0.1', '-p', "$FrontendPort") $Frontend 'next' @{ MERIDIAN_BACKEND_URL = "http://127.0.0.1:$BackendPort"; MERIDIAN_DASHBOARD_ORIGINS = "http://localhost:$FrontendPort,http://127.0.0.1:$FrontendPort" }
            if (Wait-Http $FrontendUrl 60) { Write-Host "  healthy (PID $id)" }
            else { Write-Host "  did not become healthy; see $LogDir\launcher-frontend.log (not retried)" -ForegroundColor Red; exit 1 }
        }
        if (-not $NoBrowser) { Start-Process $FrontendUrl }
        Write-Host "Meridian is up: $FrontendUrl  (stop with: scripts\meridian.ps1 stop)"
    }
}
