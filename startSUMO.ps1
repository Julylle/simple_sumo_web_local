# Windows SUMO service only. Docker frontend, Docker FastAPI and Nginx are separate.
# Keep this PowerShell process in foreground so Task Scheduler can supervise it.
$ErrorActionPreference = 'Stop'
$projectDir = $PSScriptRoot
$backendDir = Join-Path $projectDir 'backend'
$logsDir = Join-Path $projectDir 'logs'
$conda = 'C:\ProgramData\miniconda3\Scripts\conda.exe'
$condaEnv = 'sumo_web'
$watchdog = Join-Path $backendDir 'scripts\sumo_watchdog.py'

if (-not (Test-Path -LiteralPath $conda -PathType Leaf)) {
    throw "Conda executable not found: $conda"
}
if (-not (Test-Path -LiteralPath $watchdog -PathType Leaf)) {
    throw "SUMO watchdog script not found: $watchdog"
}
New-Item -ItemType Directory -Force -Path $logsDir | Out-Null

# This is a convenience check, not the synchronization primitive. The Python
# watchdog also holds an exclusive lock for the whole process lifetime.
$existing = @(
    Get-CimInstance Win32_Process -ErrorAction Stop |
    Where-Object {
        $_.Name -in @('python.exe', 'pythonw.exe') -and
        $_.CommandLine -match 'sumo_watchdog\.py'
    }
)
if ($existing.Count -gt 0) {
    Write-Host "Windows SUMO watchdog already running (PID: $(($existing.ProcessId -join ', ')))."
    exit 0
}

# Port 8000 is intentionally used by the Windows SUMO API; the WSL2 Docker
# stack uses its own internal FastAPI and forwards SUMO requests to Windows.
# Never replace another Windows service already listening on this port.
$listener = Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($listener) {
    try {
        $health = Invoke-RestMethod 'http://127.0.0.1:8000/api/sumo/health' -TimeoutSec 3 -ErrorAction Stop
    }
    catch { $health = $null }
    if ($health.service -ne 'windows-sumo') {
        throw 'Windows port 8000 is occupied by a different or unresponsive service. Stop the old Windows FastAPI watchdog first; Docker is not affected.'
    }
}

# Explicitly activate Conda in this PowerShell session (including when
# Task Scheduler uses -NoProfile). This preserves conda activation scripts
# and the DLL search path, just like an interactive "conda activate sumo_web".
$hook = (& $conda 'shell.powershell' 'hook') | Out-String
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($hook)) {
    throw 'Conda PowerShell hook failed.'
}
$hook | Invoke-Expression
conda activate $condaEnv
if ($env:CONDA_DEFAULT_ENV -ne $condaEnv) {
    throw "Conda activation failed: expected $condaEnv, got $env:CONDA_DEFAULT_ENV"
}
$python = Join-Path $env:CONDA_PREFIX 'python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Activated Conda Python not found: $python"
}
$activation = "$(Get-Date -Format o) Activated Conda: $env:CONDA_DEFAULT_ENV; Python: $python"
Write-Host $activation
Add-Content -LiteralPath (Join-Path $logsDir 'sumo_start.log') -Value $activation

# Load Windows database configuration after activation, before launching SUMO.
$databaseEnv = Join-Path $backendDir 'database\.env'
if (Test-Path -LiteralPath $databaseEnv -PathType Leaf) {
    . (Join-Path $backendDir 'scripts\load-database-env.ps1')
}

$stopFile = Join-Path $logsDir 'sumo.stop'
if (Test-Path -LiteralPath $stopFile) {
    Remove-Item -LiteralPath $stopFile -Force
}

Write-Host 'Windows SUMO watchdog starting (127.0.0.1:8000).'
Write-Host 'No Docker, React or Linux FastAPI processes will be started.'
Push-Location $backendDir
try {
    # Run synchronously: Task Scheduler sees this task as active while
    # the watchdog is running. Do not detach it with Start-Process.
    & $python -u $watchdog
    $code = $LASTEXITCODE
}
finally {
    Pop-Location
}
if ($code -ne 0) { throw "SUMO watchdog exited with code $code. See logs/sumo_watchdog.log." }
