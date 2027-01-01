"""Platform backends.

Windows jobs are launched by the Task Scheduler service, not as children of
the caller's console. That is what lets them survive terminal close, Ctrl+C
and AI-agent host restarts. POSIX jobs are launched in a new session
(setsid semantics via start_new_session=True).
"""

from __future__ import annotations

import locale
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import core
from .core import BackendError

IS_WINDOWS = os.name == "nt"


def backend_name() -> str:
    return "windows-task-scheduler" if IS_WINDOWS else "posix-session"


def _decode(raw: bytes) -> str:
    if not raw:
        return ""
    encodings = ["utf-8", locale.getpreferredencoding(False) or "utf-8"]
    for enc in encodings:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            pass
    return raw.decode("utf-8", "replace")


def _run(cmd: List[str], timeout: float = 30.0):
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    except FileNotFoundError as exc:
        raise BackendError("command not found: %s" % cmd[0]) from exc
    except subprocess.TimeoutExpired as exc:
        raise BackendError("command timed out: %s" % " ".join(cmd)) from exc
    return proc.returncode, _decode(proc.stdout).strip()


def runner_command(jobdir: Path) -> List[str]:
    python = Path(sys.executable)
    if IS_WINDOWS:
        windowless = python.with_name("pythonw.exe")
        if windowless.is_file():
            python = windowless
    runner = Path(__file__).resolve().parent / "_runner.py"
    return [str(python), str(runner), str(Path(jobdir).resolve())]


def _task_name(jobdir: Path, job: Dict[str, Any]) -> str:
    return str(job.get("task_name") or core.task_name_for(jobdir, job["name"]))


def start(jobdir: Path, job: Dict[str, Any]) -> None:
    if IS_WINDOWS:
        _windows_start(jobdir, job)
    else:
        _posix_start(jobdir, job)


def _windows_start(jobdir: Path, job: Dict[str, Any]) -> None:
    task = _task_name(jobdir, job)
    command_line = subprocess.list2cmdline(runner_command(jobdir))
    rc, output = _run(
        ["schtasks", "/create", "/tn", task, "/tr", command_line,
         "/sc", "once", "/st", "00:00", "/f"]
    )
    if rc != 0:
        raise BackendError("could not create scheduled task: %s" % (output or "schtasks exited %s" % rc))
    rc, output = _run(["schtasks", "/run", "/tn", task])
    if rc != 0:
        _run(["schtasks", "/delete", "/tn", task, "/f"])
        raise BackendError("could not start scheduled task: %s" % (output or "schtasks exited %s" % rc))


def _posix_start(jobdir: Path, job: Dict[str, Any]) -> None:
    try:
        subprocess.Popen(
            runner_command(jobdir),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
            cwd=job.get("cwd") or None,
        )
    except OSError as exc:
        raise BackendError("could not start detached runner: %s" % exc) from exc


def remove_task(jobdir: Path, job: Dict[str, Any]) -> None:
    """Best-effort removal of the scheduler entry; never raises for 'not found'."""
    if not IS_WINDOWS:
        return
    task = _task_name(jobdir, job)
    try:
        _run(["schtasks", "/delete", "/tn", task, "/f"], timeout=15)
    except BackendError:
        pass


def _write_stop_marker(jobdir: Path) -> None:
    try:
        (jobdir / ".stop").write_text(core.utc_now() + "\n", encoding="utf-8")
    except OSError:
        pass


def stop(jobdir: Path, job: Dict[str, Any]) -> None:
    """Ask the job to stop. Callers finalize the state with finalize_stop()."""
    _write_stop_marker(jobdir)
    status = core.read_status(jobdir) or {}
    runner_pid = status.get("runner_pid")
    child_pid = status.get("child_pid")
    if IS_WINDOWS:
        _windows_stop(jobdir, job, runner_pid, child_pid)
    else:
        _posix_stop(runner_pid, child_pid)


def _windows_stop(jobdir: Path, job: Dict[str, Any], runner_pid: Any, child_pid: Any) -> None:
    # Kill the child's process tree first (taskkill /T covers grandchildren),
    # then end the scheduled task and, if needed, the runner itself.
    if child_pid and core.pid_alive(child_pid):
        try:
            _run(["taskkill", "/PID", str(int(child_pid)), "/T", "/F"], timeout=20)
        except BackendError:
            pass
    task = _task_name(jobdir, job)
    try:
        _run(["schtasks", "/end", "/tn", task], timeout=15)
    except BackendError:
        pass
    deadline = time.time() + 4.0
    while time.time() < deadline and runner_pid and core.pid_alive(runner_pid):
        time.sleep(0.1)
    if runner_pid and core.pid_alive(runner_pid):
        try:
            _run(["taskkill", "/PID", str(int(runner_pid)), "/T", "/F"], timeout=20)
        except BackendError:
            pass


def _posix_stop(runner_pid: Any, child_pid: Any) -> None:
    pids = []
    for value in (runner_pid, child_pid):
        try:
            pid = int(value)
        except (TypeError, ValueError):
            continue
        if pid > 1 and pid not in pids and core.pid_alive(pid):
            pids.append(pid)
    if not pids:
        return
    my_group = os.getpgrp()
    groups = []
    for pid in pids:
        try:
            pgid = os.getpgid(pid)
        except OSError:
            continue
        if pgid != my_group and pgid not in groups:
            groups.append(pgid)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pgid in groups:
            try:
                os.killpg(pgid, sig)
            except OSError:
                pass
        if sig == signal.SIGTERM:
            deadline = time.time() + 4.0
            while time.time() < deadline and any(core.pid_alive(pid) for pid in pids):
                time.sleep(0.1)
            if not any(core.pid_alive(pid) for pid in pids):
                return


def finalize_stop(jobdir: Path) -> Dict[str, Any]:
    """Write a terminal 'stopped' status if the runner did not get to do it."""
    status = core.read_status(jobdir) or {}
    if status.get("state") in core.TERMINAL_STATES:
        return status
    now = core.utc_now()
    status.setdefault("runner_pid", None)
    status.setdefault("child_pid", None)
    status["state"] = "stopped"
    status["updated_at"] = now
    status["finished_at"] = now
    core.write_status(jobdir, status)
    return status


def doctor() -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "outlive": core.VERSION,
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "platform": sys.platform,
        "backend": backend_name(),
        "state_dir": str(core.state_root()),
    }
    try:
        root = core.state_root()
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".doctor"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        info["state_dir_writable"] = True
    except OSError as exc:
        info["state_dir_writable"] = False
        info["error"] = str(exc)
    if IS_WINDOWS:
        info["schtasks"] = shutil.which("schtasks")
        info["taskkill"] = shutil.which("taskkill")
    else:
        info["session_detach"] = "start_new_session"
    return info
