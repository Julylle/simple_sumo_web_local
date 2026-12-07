# Windows local startup and Task Scheduler watchdog monitoring

Use **Windows PowerShell** for the local services; Docker is not required.
Frontend: **http://127.0.0.1:5173**. Backend: **http://127.0.0.1:8000**.

## 1. Manual startup (recommended while native SUMO scheduling fails under Task Scheduler)

1. In Task Scheduler, **disable** the old task launching `start.ps1 -Scheduled`
   or `startSUMO.ps1`. Stop existing old Windows watchdogs first; do not
   interrupt an active SUMO job without saving its checkpoint.
2. In a Windows PowerShell terminal, run:
   ```powershell
   cd D:\ShutingWork\model_platform_demo
   conda activate sumo_web
   .\start.ps1
   ```
3. Verify:
   ```powershell
   Invoke-RestMethod http://127.0.0.1:8000/api/health
   Invoke-WebRequest http://127.0.0.1:5173 -UseBasicParsing
   Get-Content .\logs\backend_watchdog.log -Tail 20
   ```

`backend_watchdog.py` supervises the Uvicorn process and starts it again
when it **exits**. Every 10 seconds it also checks the lightweight
`/api/health` endpoint; it logs an unhealthy-running process after three
failed checks but **does not kill it**. A busy SUMO native job must not be
terminated just because an HTTP request was slow. It does not automatically
resume a Live SUMO checkpoint.

## 2. Configure Task Scheduler to check the watchdog every minute

Create a **new** task, for example `Monitor Windows Backend Watchdog`.

- **General**: use the same `CXPC2\Administrator` account as manual
  startup. Choose **Run only when user is logged on**. Match the working
  permissions of the successful manual setup; highest privileges is not
  required merely to check processes.
- **Triggers**: **At log on** for Administrator; in Advanced settings
  enable **Repeat task every 1 minute**, **for a duration of Indefinitely**.
- **Actions**: **Start a program**.
  - Program/script:
    `C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe`
  - Add arguments:
    `-NoProfile -ExecutionPolicy Bypass -File "D:\ShutingWork\model_platform_demo\monitor_backend_watchdog.ps1"`
  - Start in (no quotes): `D:\ShutingWork\model_platform_demo`
- **Conditions**: disable power-related stop conditions if appropriate
  for this server.
- **Settings**: select **Do not start a new instance** if already
  running; disable the execution time limit. This script runs briefly
  and exits; **Ready** is its normal status between checks.

This is **monitor-only by default**. If the watchdog is missing and port
8000 is free, it writes an event to
`logs\backend_monitor.log` rather than launching anything. If a manual
`stop.ps1` leaves `logs\backend.stop`, monitoring respects that stop marker.

## 3. Optional automatic watchdog restart (use only after testing)

Add the parameter **`-RestartIfMissing`** to the Scheduler arguments:

```text
-NoProfile -ExecutionPolicy Bypass -File "D:\ShutingWork\model_platform_demo\monitor_backend_watchdog.ps1" -RestartIfMissing
```

This causes a missing watchdog to launch
`C:\ProgramData\miniconda3\envs\sumo_web\python.exe -u scripts/backend_watchdog.py`
in the **Task Scheduler** user context. It checks for either watchdog,
avoids starting if any service already listens on 8000, and relies on
the backend watchdog's file lock for duplicate prevention.

**Caution:** A service restarted by Task Scheduler does *not* necessarily
inherit the environment/session token of the manually launched service.
Your Windows machine previously experienced
`sumoscheduler.dll` `0xc0000005` failures with Task Scheduler-created
SUMO jobs. This monitor cannot cure those native crashes. Begin in
monitor-only mode; enable restart only after a test verifies a recovered
SUMO run, not just the FastAPI health endpoint.

## 4. Troubleshooting and stopping

```powershell
Get-Content .\logs\backend_monitor.log -Tail 30
Get-Content .\logs\backend_watchdog.log -Tail 30
Get-Content .\logs\backend_error.log -Tail 50
```

A watchdog may be alive while the API is unhealthy. It logs that state,
rather than killing an active native model. When the backend exits due
to an access violation, the watchdog restarts the API; the Live SUMO run
itself still requires explicit checkpoint recovery.

To stop intentionally, disable the monitoring task (especially if
`-RestartIfMissing` was enabled), then run `.\stop.ps1` and confirm
the prompts to stop the backend auto-restart and frontend.
