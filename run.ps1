# Netgraph dev launcher — six backends + two UIs, each in its own window.
#
# Why not start.py: on Windows, start.py's cascade-kill + single-terminal
# SIGINT propagation is flaky. This script gives you one window per
# process so a crash in one doesn't take the rest down, and Ctrl+C in
# a window kills only that process.
#
# Usage:
#   PowerShell> .\run.ps1
#
# After ~90 seconds, open:
#   http://localhost:3030  (Operator UI)
#   http://localhost:3001  (Sim UI)

$root = $PSScriptRoot
$py   = "$root\.venv\Scripts\python.exe"
$run  = "$root\scripts\run_uvicorn.py"

# Kill anything already bound to our dev ports so re-runs don't crash on
# "[Errno 10048] only one usage of each socket address". Targets only the
# PIDs holding these specific ports — does NOT kill unrelated python/node.
$ports = 8001,8002,8003,8004,8105,8106,3030,3001
$pids  = Get-NetTCPConnection -LocalPort $ports -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty OwningProcess -Unique
foreach ($procId in $pids) {
    if ($procId -and $procId -ne 0) {
        Write-Host "Killing PID $procId (holds a dev port)" -ForegroundColor Yellow
        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
    }
}
Start-Sleep -Seconds 1

function Start-Backend([string]$module, [int]$port) {
    Start-Process powershell -ArgumentList @(
        "-NoExit",
        "-Command",
        "Write-Host '=== $module on :$port ===' -ForegroundColor Cyan; & '$py' '$run' $module --host 127.0.0.1 --port $port"
    ) -WorkingDirectory $root
}

function Wait-Ready([int]$port, [int]$timeout = 120) {
    Write-Host "Waiting for :$port/ready ..." -ForegroundColor Yellow
    $deadline = (Get-Date).AddSeconds($timeout)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest "http://127.0.0.1:$port/ready" `
                -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
            if ($r.StatusCode -eq 200) {
                Write-Host "  :$port ready" -ForegroundColor Green
                return $true
            }
        } catch { }
        Start-Sleep -Seconds 2
    }
    Write-Host "  :$port did NOT reach /ready in $timeout s" -ForegroundColor Red
    return $false
}

# Sim first — slowest boot (generates 2K devices, persists to PG + Neo4j).
Start-Backend "src.sim.main:app" 8001
Wait-Ready 8001 180 | Out-Null

# Other backends — order matters only loosely (each is independent).
Start-Backend "src.ingest.main:app"        8002
Start-Backend "src.twin.main:app"          8003
Start-Backend "src.napi.main:app"          8004
Start-Backend "src.agents.main:app"        8105
Start-Backend "src.verdict_oracle.main:app" 8106
Start-Sleep -Seconds 3

# UIs — Vite dev servers.
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Write-Host '=== operator UI on :3030 ===' -ForegroundColor Cyan; npm run dev"
) -WorkingDirectory "$root\ui"

Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Write-Host '=== sim UI on :3001 ===' -ForegroundColor Cyan; npm run dev"
) -WorkingDirectory "$root\ui\sim"

Write-Host ""
Write-Host "All processes launching. Wait ~30 seconds for backends + UIs to come up." -ForegroundColor Green
Write-Host "  Operator: http://localhost:3030"
Write-Host "  Sim:      http://localhost:3001"
Write-Host ""
Write-Host "To stop: close each window, or run:"
Write-Host "  Get-Process python,node | Stop-Process" -ForegroundColor Yellow
