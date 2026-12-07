# Start only the licensed Windows SUMO API and its watchdog.
# The Docker React frontend, Docker FastAPI and Nginx are NOT started here.
# This command stays running for Task Scheduler to supervise the watchdog.
$ErrorActionPreference = 'Stop'
$projectDir = $PSScriptRoot
$backendDir = Join-Path $projectDir 'backend'
$logsDir = Join-Path $projectDir 'logs'
$python = 'C:\ProgramData\miniconda3\envs\sumo_web\python.exe'
$watchdog = Join-Path $backendDir 'scripts\sumo_watchdog.py'

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw "SUMO Python not found: $python" }
if (-not (Test-Path -LiteralPath $watchdog -PathType Leaf)) { throw "SUMO watchdog not found: $watchdog" }
New-Item -ItemType Directory -Force -Path $logsDir | Out-Null

# Preserve the existing SUMO / MySQL configuration on Windows only.
$databaseEnv = Join-Path $backendDir 'database\.env'
if (Test-Path -LiteralPath $databaseEnv -PathType Leaf) {
    . (Join-Path $backendDir 'scripts\load-database-env.ps1')
}

$stopFile = Join-Path $logsDir 'sumo.stop'
if (Test-Path -LiteralPath $stopFile) {
    Remove-Item -LiteralPath $stopFile -Force
}

Write-Host 'Starting Windows SUMO watchdog only (127.0.0.1:8000).'
Write-Host 'Docker frontend, FastAPI and Nginx are not touched.'
& $python -u $watchdog
exit $LASTEXITCODE
