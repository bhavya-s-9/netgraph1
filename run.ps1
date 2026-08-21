<#
.SYNOPSIS
  Start / stop / status the Netgraph stack -- 7 backend services + UI.

.DESCRIPTION
  Defaults to STARTING everything. Each service runs in its own console
  window so logs are visible; the script tracks PIDs in .run-pids.json so
  -Stop can clean up later.

.EXAMPLE
  .\run.ps1                  # start everything
  .\run.ps1 -Bootstrap       # regenerate the manifest first, then start
  .\run.ps1 -NoUi            # start backends only (no Vite dev server)
  .\run.ps1 -Stop            # stop every tracked process
  .\run.ps1 -Status          # show what's running
  .\run.ps1 -Restart         # stop + start
#>

[CmdletBinding()]
param(
    [switch]$Stop,
    [switch]$Status,
    [switch]$Restart,
    [switch]$Bootstrap,
    [switch]$NoUi,
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = $PSScriptRoot
$PidFile = Join-Path $ProjectRoot '.run-pids.json'
$EnvFile = Join-Path $ProjectRoot '.env'


function Import-DotEnv([string]$path) {
    # Minimal .env loader: KEY=VALUE per line, '#' comments, blank lines
    # ignored. Surrounding double quotes stripped. Only sets keys that are
    # not already present in the process environment (so an explicit shell
    # export wins over the file). Run.ps1 calls this BEFORE Start-Process
    # so spawned services inherit the values.
    if (-not (Test-Path $path)) { return 0 }
    $loaded = 0
    foreach ($line in Get-Content $path) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith('#')) { continue }
        $eq = $trimmed.IndexOf('=')
        if ($eq -lt 1) { continue }
        $key = $trimmed.Substring(0, $eq).Trim()
        $val = $trimmed.Substring($eq + 1).Trim()
        if (($val.StartsWith('"') -and $val.EndsWith('"')) -or
            ($val.StartsWith("'") -and $val.EndsWith("'"))) {
            $val = $val.Substring(1, $val.Length - 2)
        }
        # Don't override an existing shell env var.
        if (-not [Environment]::GetEnvironmentVariable($key, 'Process')) {
            [Environment]::SetEnvironmentVariable($key, $val, 'Process')
            $loaded++
        }
    }
    return $loaded
}

# Service catalog -- single source of truth. Order matters: sim before twin
# (twin reads sim's catalog stub), twin before napi-read (napi-read seeds
# from the manifest the twin serves).
$Services = @(
    @{ Name = 'sim';            Port = 8001; Module = 'src.sim.main:app' }
    @{ Name = 'splunk_adapter'; Port = 8002; Module = 'src.splunk_adapter.main:app' }
    @{ Name = 'twin';           Port = 8003; Module = 'src.twin.main:app' }
    @{ Name = 'napi_read';      Port = 8004; Module = 'src.napi.read.main:app' }
    @{ Name = 'ep';             Port = 8005; Module = 'src.ep.main:app' }
    @{ Name = 'orchestrator';   Port = 8006; Module = 'src.agents.orchestrator.main:app' }
    @{ Name = 'napi_write';     Port = 8007; Module = 'src.napi.write.main:app' }
)

function Write-Step([string]$msg) {
    if (-not $Quiet) { Write-Host "[run] $msg" -ForegroundColor Cyan }
}

function Read-Tracked() {
    if (Test-Path $PidFile) {
        try {
            return Get-Content $PidFile -Raw | ConvertFrom-Json
        } catch {
            return @()
        }
    }
    return @()
}

function Save-Tracked($entries) {
    $json = ConvertTo-Json -InputObject @($entries) -Depth 4
    Set-Content -Path $PidFile -Value $json -Encoding UTF8
}

function Test-PortFree([int]$port) {
    $listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
    return $null -eq $listener
}

function Stop-OrphanProcess() {
    # Sweep every port the stack uses and kill anything listening, no
    # matter whether it's in the PID file. Covers:
    #   - leftover uvicorn from a previous shell whose .run-pids.json
    #     vanished
    #   - the Vite dev server when -Stop was run with -NoUi previously
    #   - a manual `uv run uvicorn ...` someone forgot about
    # Skips PID 4 (System kernel, holds TIME_WAIT sockets) -- those can't
    # be killed and will release on their own within ~60s.
    $allPorts = @($Services | ForEach-Object { $_.Port }) + 3030
    $killed = 0
    foreach ($port in $allPorts) {
        $conns = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
        foreach ($conn in $conns) {
            $owner = $conn.OwningProcess
            if (-not $owner -or $owner -eq 4) {
                # 0 = invalid, 4 = System kernel (TIME_WAIT). Skip both.
                continue
            }
            try {
                $p = Get-Process -Id $owner -ErrorAction Stop
                Write-Step "  killing PID $owner ($($p.ProcessName)) on :$port"
                Stop-Process -Id $owner -Force -ErrorAction SilentlyContinue
                $p.WaitForExit(3000) | Out-Null
                $killed++
            } catch {
                # already gone
            }
        }
    }
    return $killed
}

function Stop-Tracked() {
    $tracked = Read-Tracked
    if ($tracked -and @($tracked).Count -gt 0) {
        foreach ($entry in $tracked) {
            $procId = $entry.Pid
            try {
                $p = Get-Process -Id $procId -ErrorAction Stop
                Write-Step "stopping $($entry.Name) (PID $procId)"
                Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
                # Best-effort wait -- don't block forever if the process is stuck.
                $p.WaitForExit(3000) | Out-Null
            } catch {
                Write-Step "  $($entry.Name) (PID $procId) already gone"
            }
        }
    } else {
        Write-Step 'no PID file -- sweeping by port instead'
    }
    # Always sweep ports too. The PID file can be stale (different shell,
    # crash, manual edit) or someone may have started a service outside
    # the script. Belt + braces so -Stop / -Restart actually frees the
    # ports the next start will need.
    $extra = Stop-OrphanProcess
    if ($extra -gt 0) {
        Write-Step "swept $extra orphaned process(es) by port"
    }
    Remove-Item $PidFile -ErrorAction SilentlyContinue
    Write-Step 'stopped.'
}

function Show-Status() {
    $tracked = Read-Tracked
    if (-not $tracked -or @($tracked).Count -eq 0) {
        Write-Step 'no PID file -- stack is not tracked as running'
    } else {
        Write-Step 'tracked processes:'
        foreach ($entry in $tracked) {
            $alive = $false
            try { Get-Process -Id $entry.Pid -ErrorAction Stop | Out-Null; $alive = $true } catch {}
            $tag = if ($alive) { 'alive' } else { 'gone' }
            Write-Host ("  {0,-15} PID {1,-6} port {2,-5} [{3}]" -f $entry.Name, $entry.Pid, $entry.Port, $tag)
        }
    }
    Write-Step 'port health probe:'
    foreach ($svc in $Services) {
        $url = "http://127.0.0.1:$($svc.Port)/health"
        try {
            $r = Invoke-RestMethod -Uri $url -TimeoutSec 1 -ErrorAction Stop
            Write-Host ("  {0,-15} {1,-5} OK  {2}" -f $svc.Name, $svc.Port, ($r | ConvertTo-Json -Compress))
        } catch {
            Write-Host ("  {0,-15} {1,-5} DOWN" -f $svc.Name, $svc.Port)
        }
    }
}

function Start-OneService([hashtable]$svc) {
    if (-not (Test-PortFree -port $svc.Port)) {
        Write-Step "  $($svc.Name): port $($svc.Port) busy -- skipping (already up?)"
        return $null
    }
    # uv handles the venv + entrypoint. Each service launches in its own
    # window so logs are immediately visible.
    $argList = @(
        'run', 'uvicorn', $svc.Module,
        '--host', '127.0.0.1',
        '--port', $svc.Port,
        '--log-level', 'info'
    )
    $p = Start-Process -FilePath 'uv' -ArgumentList $argList `
        -WorkingDirectory $ProjectRoot `
        -PassThru
    Write-Step "  started $($svc.Name) on :$($svc.Port) (PID $($p.Id))"
    return @{ Name = $svc.Name; Pid = $p.Id; Port = $svc.Port; Kind = 'backend' }
}

function Start-Ui() {
    $uiDir = Join-Path $ProjectRoot 'ui'
    if (-not (Test-Path $uiDir)) {
        Write-Step '  no ui/ directory -- skipping Vite dev server'
        return $null
    }
    if (-not (Test-Path (Join-Path $uiDir 'node_modules'))) {
        Write-Step "  ui/node_modules missing -- run 'cd ui ; npm install' first"
        return $null
    }
    if (-not (Test-PortFree -port 3030)) {
        Write-Step '  port 3030 busy -- skipping UI'
        return $null
    }
    # On Windows the npm CLI is npm.cmd. Start-Process handles that
    # transparently when we pass it by name.
    $p = Start-Process -FilePath 'npm.cmd' -ArgumentList @('run', 'dev') `
        -WorkingDirectory $uiDir `
        -PassThru
    Write-Step "  started Vite dev server on :3030 (PID $($p.Id))"
    return @{ Name = 'ui'; Pid = $p.Id; Port = 3030; Kind = 'ui' }
}

function Start-All() {
    if ($Bootstrap) {
        Write-Step 'regenerating manifest (uv run python -m src.sim.bootstrap)...'
        & uv run python -m src.sim.bootstrap
        if ($LASTEXITCODE -ne 0) {
            throw "bootstrap failed with exit code $LASTEXITCODE"
        }
    } elseif (-not (Test-Path (Join-Path $ProjectRoot 'data/manifest/topology.json'))) {
        Write-Step 'manifest missing -- running bootstrap'
        & uv run python -m src.sim.bootstrap
        if ($LASTEXITCODE -ne 0) {
            throw "bootstrap failed with exit code $LASTEXITCODE"
        }
    }

    # Load .env into the process env so spawned services inherit keys
    # (LITELLM_API_KEY, LITELLM_BASE_URL, LLM_MODEL, Neo4j creds, etc.)
    # without the user having to export each one manually.
    $loaded = Import-DotEnv $EnvFile
    if ($loaded -gt 0) {
        Write-Step ".env: loaded $loaded variables from $EnvFile"
    } elseif (Test-Path $EnvFile) {
        Write-Step ".env: all values already present in shell -- nothing to load"
    } else {
        Write-Step ".env: no $EnvFile -- skipping"
    }

    # NETGRAPH_INSECURE_DEV=1 lets the dev UI hit /napi/read + /audit
    # without bearer tokens. Production sets NETGRAPH_NAPI_READ_TOKEN to
    # opt out.
    $env:NETGRAPH_INSECURE_DEV = '1'

    # Report which LLM the orchestrator will use. Reads the same names
    # the orchestrator's _maybe_init_litellm() checks.
    $llmModel = $env:NETGRAPH_LITELLM_MODEL
    if (-not $llmModel) { $llmModel = $env:LLM_MODEL }
    if (-not $llmModel) { $llmModel = $env:LITELLM_MODEL }
    if ($llmModel) {
        $base = if ($env:LITELLM_BASE_URL) { " via $($env:LITELLM_BASE_URL)" } else { '' }
        Write-Step "LLM: model=$llmModel$base (real)"
    } else {
        Write-Step 'LLM: no model env var (LLM_MODEL / NETGRAPH_LITELLM_MODEL) -- null client'
    }

    Write-Step 'starting backend services...'
    $tracked = @()
    foreach ($svc in $Services) {
        $entry = Start-OneService $svc
        if ($entry) { $tracked += $entry }
    }

    if (-not $NoUi) {
        Write-Step 'starting UI...'
        $uiEntry = Start-Ui
        if ($uiEntry) { $tracked += $uiEntry }
    }

    Save-Tracked $tracked
    Write-Step "tracked $($tracked.Count) processes in $PidFile"
    Write-Step 'ready. Tail logs in each spawned window; use -Status to check ports.'
    Write-Step '  UI:           http://localhost:3030/'
    Write-Step '  Twin:         http://localhost:8003/health'
    Write-Step '  Orchestrator: http://localhost:8006/agents/list'
}

# ============================ dispatch =================================

try {
    if ($Stop) {
        Stop-Tracked
    } elseif ($Status) {
        Show-Status
    } elseif ($Restart) {
        Stop-Tracked
        Start-All
    } else {
        if (Test-Path $PidFile) {
            $existing = Read-Tracked
            if ($existing -and @($existing).Count -gt 0) {
                # Distinguish a STALE file (every tracked PID is dead --
                # the previous run crashed or was killed externally) from a
                # LIVE file (something is genuinely still running). Stale =
                # clean up + proceed; live = refuse + send the user to
                # -Restart so they don't accidentally double-start.
                $aliveCount = 0
                foreach ($entry in $existing) {
                    try { Get-Process -Id $entry.Pid -ErrorAction Stop | Out-Null; $aliveCount++ } catch {}
                }
                if ($aliveCount -gt 0) {
                    Write-Step "PID file already exists ($PidFile) -- $aliveCount process(es) still alive. Use -Restart."
                    Show-Status
                    exit 1
                }
                Write-Step "stale PID file ($PidFile) -- every tracked process is gone, cleaning up"
                Remove-Item $PidFile -ErrorAction SilentlyContinue
                # Also sweep any orphan listeners that survived without
                # being tracked (different shell, manual launch, etc.).
                $swept = Stop-OrphanProcess
                if ($swept -gt 0) {
                    Write-Step "swept $swept orphan listener(s) before fresh start"
                }
            }
        }
        Start-All
    }
} catch {
    Write-Host "[run] ERROR: $_" -ForegroundColor Red
    exit 1
}
