"""Supervise only the Windows SUMO FastAPI service (never Docker or Vite)."""
import errno
import json
import logging
import msvcrt
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

BACKEND_DIR = Path(__file__).resolve().parents[1]
LOG_DIR = BACKEND_DIR.parent / "logs"
PORT = 8000  # Keep the existing WSL-to-Windows portproxy destination.
HEALTH_URL = f"http://127.0.0.1:{PORT}/api/sumo/health"
STOP_FILE = LOG_DIR / "sumo.stop"
LOCK_FILE = LOG_DIR / "sumo-watchdog.lock"


def port_listening():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", PORT)) == 0


def is_sumo_service():
    try:
        with urlopen(HEALTH_URL, timeout=3) as response:
            health = json.load(response)
        return health.get("status") == "ok" and health.get("service") == "windows-sumo"
    except (OSError, ValueError, TypeError):
        return False


def run():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=LOG_DIR / "sumo_watchdog.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    # Hold a Windows byte-range lock for this entire process lifetime.
    with LOCK_FILE.open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                logging.info("SUMO watchdog already running; no duplicate launched")
                return 0
            raise

        logging.info("SUMO watchdog started, PID %d", os.getpid())
        child = None
        delay = 5
        try:
            while not STOP_FILE.exists():
                if child is not None:
                    code = child.poll()
                    if code is None:
                        time.sleep(2)
                        continue
                    logging.warning("Windows SUMO PID %d exited with code %s", child.pid, code)
                    child = None
                elif port_listening():
                    if is_sumo_service():
                        # An existing Windows SUMO instance is already serving requests.
                        time.sleep(3)
                        continue
                    logging.error(
                        "Port %s is occupied by a non-SUMO or unresponsive service; refusing to start", PORT
                    )
                    return 2

                if STOP_FILE.exists():
                    break
                try:
                    with (LOG_DIR / "sumo_backend.log").open("ab") as stdout, (
                        LOG_DIR / "sumo_backend_error.log"
                    ).open("ab") as stderr:
                        command = [
                            sys.executable, "-X", "faulthandler", "-m", "uvicorn",
                            "windows_sumo_server:app", "--host", "127.0.0.1",
                            "--port", str(PORT), "--workers", "1",
                        ]
                        child = subprocess.Popen(
                            command, cwd=BACKEND_DIR, stdout=stdout, stderr=stderr
                        )
                    logging.info("Windows SUMO launched, PID %d", child.pid)
                    # Delay resets after a stable run, not after a rapid crash.
                    started = time.monotonic()
                    while child.poll() is None and not STOP_FILE.exists():
                        time.sleep(2)
                    if time.monotonic() - started >= 120:
                        delay = 5
                except OSError:
                    logging.exception("Unable to launch Windows SUMO")
                if not STOP_FILE.exists():
                    logging.info("Retrying SUMO in %s seconds", delay)
                    end = time.monotonic() + delay
                    while not STOP_FILE.exists() and time.monotonic() < end:
                        time.sleep(1)
                    delay = min(60, delay * 2)
        finally:
            if child is not None and child.poll() is None:
                logging.info("Stopping Windows SUMO child PID %d", child.pid)
                child.terminate()
                try:
                    child.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
            logging.info("SUMO watchdog stopped")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(run())
    except Exception:
        logging.exception("SUMO watchdog fatal error")
        raise
