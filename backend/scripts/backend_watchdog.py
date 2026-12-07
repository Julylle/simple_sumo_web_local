"""Supervise the local Windows FastAPI process without interrupting active SUMO jobs.

An unresponsive API is reported, NOT killed: a slow native SUMO call may
legitimately block a response, and terminating it could lose an in-flight run.
"""
import errno
import json
import logging
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

BACKEND = Path(__file__).resolve().parents[1]
PORT = 8000
HEALTH_URL = "http://127.0.0.1:8000/api/health"
POLL_SECONDS = 1
HEALTH_INTERVAL_SECONDS = 10
HEALTH_FAILURE_THRESHOLD = 3


def claim(lock):
    lock.seek(0)
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)


def listening(port):
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def healthy():
    """Check the small FastAPI health endpoint, never the large Live SUMO status."""
    try:
        with urlopen(HEALTH_URL, timeout=3) as response:
            if response.status != 200:
                return False
            return json.load(response).get("status") == "ok"
    except (OSError, ValueError, TypeError, HTTPError, URLError):
        return False


def supervise(logs, command, port=PORT, initial_delay=5, poll=POLL_SECONDS):
    logs.mkdir(parents=True, exist_ok=True)
    stop = logs / "backend.stop"
    with (logs / "backend-watchdog.lock").open("a+b") as lock:
        try:
            claim(lock)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                logging.warning(
                    "Watchdog lock unavailable; another watchdog may be running. Lock: %s; error: %s",
                    logs / "backend-watchdog.lock", exc)
                return
            logging.exception("Cannot acquire watchdog lock")
            raise

        logging.info("Watchdog PID %d acquired lock; Python %s; backend directory %s",
                     os.getpid(), sys.executable, BACKEND)
        delay = initial_delay
        child = None
        failures = 0
        warned = False
        last_health = 0.0
        last_external_warning = 0.0
        try:
            while not stop.exists():
                # A previous or unrelated listener is not ours to terminate.
                if child is None and listening(port):
                    now = time.monotonic()
                    if now - last_external_warning >= 60:
                        logging.warning(
                            "Port %d already occupied; watchdog does not own this listener. "
                            "Health: %s. Waiting without launching or killing it.",
                            port, "ok" if healthy() else "failed")
                        last_external_warning = now
                    time.sleep(poll)
                    continue

                if child is None:
                    started = time.monotonic()
                    try:
                        with (logs / "backend.log").open("ab") as out, \
                             (logs / "backend_error.log").open("ab") as err:
                            child = subprocess.Popen(command, cwd=BACKEND,
                                                     stdout=out, stderr=err)
                        logging.info("Backend launched, PID %d", child.pid)
                        failures = 0
                        warned = False
                        last_health = 0.0
                    except OSError:
                        logging.exception("Backend launch failed")
                if child is not None:
                    while not stop.exists():
                        code = child.poll()
                        if code is not None:
                            logging.warning("Backend PID %d exited with code %s",
                                            child.pid, code)
                            child = None
                            break
                        now = time.monotonic()
                        if now - last_health >= HEALTH_INTERVAL_SECONDS:
                            last_health = now
                            if healthy():
                                if warned:
                                    logging.info("Backend PID %d health recovered", child.pid)
                                failures = 0
                                warned = False
                            else:
                                failures += 1
                                if failures >= HEALTH_FAILURE_THRESHOLD and not warned:
                                    logging.error(
                                        "Backend PID %d alive but %s unhealthy after %d checks. "
                                        "Not killing it: active SUMO job may be running.",
                                        child.pid, HEALTH_URL, failures)
                                    warned = True
                        time.sleep(poll)
                if stop.exists():
                    break
                if child is None:
                    if time.monotonic() - started >= 120:
                        delay = initial_delay
                    logging.info("Retrying in %s seconds", delay)
                    deadline = time.monotonic() + delay
                    while not stop.exists() and time.monotonic() < deadline:
                        time.sleep(min(poll, max(0, deadline - time.monotonic())))
                    delay = min(60, delay * 2)
        finally:
            if child is not None and child.poll() is None:
                logging.info("Stop requested; terminating owned backend PID %d", child.pid)
                child.terminate()
                try:
                    child.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    logging.error("Backend PID %d did not exit within 15 seconds", child.pid)
            logging.info("Backend watchdog stopped")


if __name__ == "__main__":
    log_dir = BACKEND.parent / "logs"
    log_dir.mkdir(exist_ok=True)
    logging.basicConfig(filename=log_dir / "backend_watchdog.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    supervise(log_dir, [sys.executable, "-X", "faulthandler", "-m", "uvicorn", "main:app",
                        "--host", "127.0.0.1", "--port", str(PORT), "--workers", "1"])
