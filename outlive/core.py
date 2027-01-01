"""State model and filesystem helpers for outlive.

Outlive keeps one directory per job under the user's state directory:

    <state>/jobs/<name>/
        job.json       immutable job definition
        env.json       environment snapshot captured at launch
        status.json    written by the detached runner
        job.log        combined stdout/stderr of the job
        .stop          present while a stop request is in flight

The detached runner is deliberately a standalone script so the scheduled
process does not need the package to be importable from the caller's
environment.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

VERSION = "0.1.0"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
TERMINAL_STATES = frozenset({"succeeded", "failed", "stopped"})
ACTIVE_STATES = frozenset({"starting", "running"})


class OutliveError(Exception):
    """Base error that the CLI turns into a clean message."""


class InvalidName(OutliveError):
    pass


class JobExists(OutliveError):
    pass


class JobNotFound(OutliveError):
    pass


class JobActive(OutliveError):
    pass


class BackendError(OutliveError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_utc(value: Any) -> Optional[float]:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def state_root() -> Path:
    override = os.environ.get("OUTLIVE_HOME")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "outlive"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "outlive"
    xdg = os.environ.get("XDG_STATE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "state"
    return base / "outlive"


def jobs_dir() -> Path:
    return state_root() / "jobs"


def validate_name(name: str) -> str:
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise InvalidName(
            "job name must be 1-64 characters of A-Z, a-z, 0-9, '.', '_' or '-', "
            "and start with a letter or digit"
        )
    return name


def job_dir(name: str) -> Path:
    validate_name(name)
    return jobs_dir() / name


def task_name_for(jobdir: Path, name: str) -> str:
    digest = hashlib.sha1(str(jobdir.resolve()).encode("utf-8")).hexdigest()[:8]
    return "outlive-%s-%s" % (name, digest)


def _write_json(path: Path, value: Any, private: bool = False) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    if private:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def read_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def write_status(jobdir: Path, status: Dict[str, Any]) -> None:
    _write_json(jobdir / "status.json", status, private=True)


def read_status(jobdir: Path) -> Optional[Dict[str, Any]]:
    return read_json(jobdir / "status.json")


def load_job(name: str) -> Dict[str, Any]:
    jobdir = job_dir(name)
    job = read_json(jobdir / "job.json")
    if job is None:
        raise JobNotFound("no such job: %s" % name)
    return job


def create_job(
    name: str,
    argv: List[str],
    cwd: Optional[str] = None,
    env_overrides: Optional[List[str]] = None,
    inherit_env: bool = True,
) -> Path:
    validate_name(name)
    if not argv:
        raise OutliveError("no command given; use: outlive run NAME -- COMMAND [ARGS...]")
    cwd_path = Path(cwd if cwd is not None else os.getcwd()).expanduser()
    if not cwd_path.is_dir():
        raise OutliveError("working directory does not exist: %s" % cwd_path)

    root = jobs_dir()
    root.mkdir(parents=True, exist_ok=True)
    jobdir = root / name
    if jobdir.exists():
        raise JobExists(
            "job '%s' already exists (state: %s); pick another name or run 'outlive rm %s'"
            % (name, job_state(jobdir), name)
        )
    jobdir.mkdir(mode=0o700)

    env: Dict[str, str] = dict(os.environ) if inherit_env else {}
    for item in env_overrides or []:
        if "=" not in item:
            shutil.rmtree(jobdir, ignore_errors=True)
            raise OutliveError("--env expects KEY=VALUE, got: %r" % item)
        key, value = item.split("=", 1)
        if not key:
            shutil.rmtree(jobdir, ignore_errors=True)
            raise OutliveError("--env expects a non-empty key")
        if os.name == "nt":
            for existing in list(env):
                if existing.lower() == key.lower() and existing != key:
                    del env[existing]
        env[key] = value

    try:
        job = {
            "version": VERSION,
            "name": name,
            "argv": [str(a) for a in argv],
            "cwd": str(cwd_path.resolve()),
            "created_at": utc_now(),
            "task_name": task_name_for(jobdir, name),
        }
        _write_json(jobdir / "job.json", job, private=True)
        _write_json(jobdir / "env.json", env, private=True)
    except OSError:
        shutil.rmtree(jobdir, ignore_errors=True)
        raise
    return jobdir


def pid_alive(pid: Any) -> bool:
    """Best-effort liveness check. A stale PID can be reused; callers treat
    'running' as a hint backed by status.json, not a security boundary."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
            if not handle:
                return False
            try:
                code = ctypes.c_ulong()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return False
                return code.value == 259  # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def job_state(jobdir: Path) -> str:
    status = read_status(jobdir)
    if status is None:
        return "starting"
    state = str(status.get("state") or "unknown")
    if state == "running" and not pid_alive(status.get("runner_pid")):
        return "lost"
    return state


def is_active(state: str) -> bool:
    return state in ACTIVE_STATES


def list_jobs() -> List[Dict[str, Any]]:
    root = jobs_dir()
    rows: List[Dict[str, Any]] = []
    if not root.is_dir():
        return rows
    for entry in sorted(root.iterdir()):
        if not entry.is_dir():
            continue
        job = read_json(entry / "job.json")
        if job is None:
            continue
        rows.append(
            {
                "name": job.get("name", entry.name),
                "job": job,
                "jobdir": entry,
                "status": read_status(entry),
                "state": job_state(entry),
            }
        )
    rows.sort(key=lambda r: str(r["job"].get("created_at") or ""))
    return rows


def read_log_tail(path: Path, lines: int = 40, max_bytes: int = 256 * 1024) -> str:
    if not path.is_file():
        return ""
    if lines <= 0:
        lines = 40
    try:
        size = path.stat().st_size
        with open(path, "rb") as fh:
            start = max(0, size - max_bytes)
            if start:
                fh.seek(start)
            data = fh.read()
    except OSError:
        return ""
    text = data.decode("utf-8", errors="replace")
    out = text.splitlines()
    if start and out:
        # Drop the partial first line unless the read began exactly at a line start.
        try:
            with open(path, "rb") as fh:
                fh.seek(start - 1)
                starts_at_line_break = fh.read(1) == b"\n"
        except OSError:
            starts_at_line_break = False
        if not starts_at_line_break:
            out = out[1:]
    return "\n".join(out[-lines:])


def remove_job_dir(jobdir: Path) -> None:
    shutil.rmtree(jobdir, ignore_errors=True)
