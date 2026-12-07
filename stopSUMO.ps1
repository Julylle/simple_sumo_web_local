# Request graceful stop of the dedicated Windows SUMO watchdog and its child.
# Does not stop Docker containers, the Windows collector, or other Python services.
$ErrorActionPreference = 'Stop'
$logsDir = Join-Path $PSScriptRoot 'logs'
New-Item -ItemType Directory -Force -Path $logsDir | Out-Null
$stopFile = Join-Path $logsDir 'sumo.stop'
New-Item -ItemType File -Force -Path $stopFile | Out-Null
Write-Host "SUMO stop requested: $stopFile"
Write-Host 'Do not run startSUMO.ps1 until the previous SUMO watchdog has exited.'
