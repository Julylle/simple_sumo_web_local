# Windows-only SUMO startup (Docker services stay separate)

The WSL2 Docker Compose stack already owns the React frontend, Linux FastAPI,
and Nginx. **Do not schedule `start.ps1` or `docker compose up` as a Windows SUMO task.**

`startSUMO.ps1` starts only `windows_sumo_server:app` on Windows loopback port
`127.0.0.1:8000`, under a single `sumo_watchdog.py` supervisor. The API has
`/api/sumo/*` (offline and live SUMO) and `/api/kepserver/*` endpoints, and
`/api/sumo/health` returns `{"status":"ok","service":"windows-sumo"}`.
It does **not** start PyASM, Docker, Vite, or the Windows data collector.

The `8000` Windows port is deliberate: an existing WSL2 NAT portproxy may map
WSL gateway `:8001` to Windows `127.0.0.1:8000`, as documented in `README.md`.
Do not alter that working portproxy or `SUMO_API_UPSTREAM` merely to use this script.

## Before first run

1. Confirm the licensed Windows account has access to SUMO, the `sumo_web`
   Conda environment (`C:\ProgramData\miniconda3\Scripts\conda.exe`), model data and
   optional database settings in `backend\database\.env`.
2. Disable old Task Scheduler tasks invoking `start.ps1 -BackendOnly` or
   `backend_watchdog.py`, and stop their watchdog(s) and any old Windows
   `uvicorn main:app` on port 8000 **after finishing any active SUMO job**.
   Do not terminate unrelated Python processes or Docker containers.
3. Check port 8000 is free before the first new launch. Do not start both
   `start.ps1` and `startSUMO.ps1`.

From PowerShell in the repository root:

```powershell
.\startSUMO.ps1
```

This command **stays in the foreground** while the watchdog is active. In a
second PowerShell window, check:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/sumo/health
Get-Content .\logs\sumo_watchdog.log -Tail 30
```

Do not test `127.0.0.1:8000/api/health` as the Windows SUMO health endpoint;
Docker FastAPI's `/api/health` is separate.

## Register in Windows Task Scheduler (GUI)

Open `taskschd.msc`, choose **Create Task**, then:

- **General**: `Windows SUMO Watchdog`; choose the Windows user with the SUMO
  license. Check *Run with highest privileges*. Prefer *Run only when user is
  logged on* if the license requires an interactive desktop.
- **Triggers**: *At log on* of that licensed Windows user. For unattended
  startup, *At startup* plus *Run whether user is logged on or not* may be
  used **only after verifying the license and model work in that noninteractive
  account/session**.
- **Actions**: *Start a program*.
  - Program: `C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe`
  - Arguments: `-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "D:\ShutingWork\model_platform_demo\startSUMO.ps1"`
  - Start in: `D:\ShutingWork\model_platform_demo`
- **Conditions**: uncheck power/idle conditions that would prevent a server
  task from running, as appropriate to local policy.
- **Settings**: set *If the task is already running* to **Do not start a new
  instance**. Check *If the task fails, restart every 1 minute* (e.g. 3
  attempts). Do not set an arbitrary execution time limit; uncheck *Stop the
  task if it runs longer than ...*. Allow the task to be run on demand.

The script runs `conda run --no-capture-output -n sumo_web python` synchronously,
so the SUMO DLL search path and activation environment match the older Windows
startup path. The Task Scheduler action waits for the watchdog **continuously**.
Do not wrap it with a `Start-Process` that detaches the watchdog; that would
make Task Scheduler think the task ended.

## Stopping and diagnostics

```powershell
.\stopSUMO.ps1
Get-Content .\logs\sumo_watchdog.log -Tail 40
Get-Content .\logs\sumo_backend_error.log -Tail 40
```

The stop marker causes a normal watchdog exit and stops its managed SUMO child.
Do this only after saving/ending any active simulation, since restarting the
Windows SUMO process loses in-memory jobs. To resume, run the scheduled task
or `.\startSUMO.ps1` again (which clears its stop marker).

If port 8000 is occupied by a different HTTP service, the new watchdog refuses
to launch a second one and records the reason. It does not kill that process.

The watchdog restarts SUMO after process exits with backoff up to 60 seconds.
It does not fix Windows system resource exhaustion (e.g., WinError 1450/10055)
or guarantee restart after an OS crash. Check Windows license, logs, and system
resources if the child keeps failing.
