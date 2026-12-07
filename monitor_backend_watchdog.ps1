# Monitor the Windows backend watchdog from Task Scheduler (every 1 minute).
# Default is observation only. -RestartIfMissing opts in to launching a new
# watchdog, which can inherit Task Scheduler's different SUMO native context.
param([switch]$RestartIfMissing)

$ErrorActionPreference = 'Stop'
$projectDir = $PSScriptRoot
$logsDir = Join-Path $projectDir 'logs'
$logFile = Join-Path $logsDir 'backend_monitor.log'
$python = 'C:\ProgramData\miniconda3\envs\sumo_web\python.exe'
$backendDir = Join-Path $projectDir 'backend'
$watchdog = Join-Path $backendDir 'scripts\backend_watchdog.py'
$stopMarker = Join-Path $logsDir 'backend.stop'

New-Item -ItemType Directory -Force -Path $logsDir | Out-Null

function Write-MonitorLog([string]$message) {
    Add-Content -LiteralPath $logFile -Value ("{0} {1}" -f (Get-Date -Format o), $message)
}

# Do not start another watchdog when the operator intentionally stopped it.
if (Test-Path -LiteralPath $stopMarker) {
    Write-MonitorLog 'STOP marker exists; no restart requested.'
    return
}

$processes = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'")
$watchdogs = @($processes | Where-Object {
    $_.CommandLine -match '(backend_watchdog|sumo_watchdog)\.py'
})
if ($watchdogs.Count -gt 0) {
    # Includes SUMO-only supervisor: never start a second service on port 8000.
    return
}

$listener = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)
if ($listener.Count -gt 0) {
    Write-MonitorLog ("Watchdog missing but port 8000 is listening (PID: {0}); no duplicate launched." -f ($listener.OwningProcess -join ','))
    return
}

Write-MonitorLog 'Backend watchdog missing and port 8000 free.'
if (-not $RestartIfMissing) {
    Write-MonitorLog 'Monitor-only mode: enable -RestartIfMissing for automatic recovery.'
    return
}

if (-not (Test-Path -LiteralPath $python -PathType Leaf) -or
    -not (Test-Path -LiteralPath $watchdog -PathType Leaf)) {
    Write-MonitorLog 'Cannot restart: Conda Python or watchdog script not found.'
    throw 'Missing Conda Python or watchdog script.'
}

# Start detached in the scheduled task's user context. The watchdog itself
# holds the exclusive file lock to prevent duplicate API supervisors.
# This is not equivalent to inheriting a manually opened PowerShell session.
try {
    $launchOut = Join-Path $logsDir 'backend_monitor_launcher.log'
    $launchErr = Join-Path $logsDir 'backend_monitor_launcher_error.log'
    $p = Start-Process -FilePath $python -ArgumentList '-u scripts/backend_watchdog.py' `
        -WorkingDirectory $backendDir -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $launchOut -RedirectStandardError $launchErr
    Write-MonitorLog ("Restart attempted: watchdog launcher PID {0}. Check backend_watchdog.log." -f $p.Id)
}
catch {
    Write-MonitorLog ("Restart launch failed: {0}" -f $_.Exception.Message)
    throw
}
