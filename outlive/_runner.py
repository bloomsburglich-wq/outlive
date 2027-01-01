#!/usr/bin/env python3
"""Detached runner. Launched by the backend (Task Scheduler or a new session).

Usage: python _runner.py <jobdir>

This file is intentionally standalone: it imports only the standard library,
so the scheduled process does not depend on outlive being on PYTHONPATH.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def write_json(path: Path, value: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: _runner.py <jobdir>", file=sys.stderr)
        return 2
    jobdir = Path(sys.argv[1])
    status_path = jobdir / "status.json"
    log_path = jobdir / "job.log"
    stop_marker = jobdir / ".stop"

    job = json.loads((jobdir / "job.json").read_text(encoding="utf-8"))
    env_path = jobdir / "env.json"
    env = json.loads(env_path.read_text(encoding="utf-8")) if env_path.is_file() else dict(os.environ)
    env = {str(k): str(v) for k, v in env.items()}

    started = utc_now()
    status = {
        "state": "running",
        "runner_pid": os.getpid(),
        "child_pid": None,
        "started_at": started,
        "updated_at": started,
    }
    write_json(status_path, status)

    def finish(state: str, exit_code, error: str = "") -> int:
        status.update({
            "state": state,
            "exit_code": exit_code,
            "finished_at": utc_now(),
            "updated_at": utc_now(),
        })
        if error:
            status["error"] = error
        try:
            write_json(status_path, status)
        except OSError:
            pass
        return 0

    try:
        log = open(log_path, "ab", buffering=0)
    except OSError as exc:
        return finish("failed", 127, "cannot open log: %s" % exc)

    try:
        banner = (
            "\n===== outlive: %s =====\n"
            "started: %s\n"
            "cwd: %s\n"
            "argv: %s\n\n"
            % (job.get("name", jobdir.name), started, job.get("cwd", ""), json.dumps(job.get("argv", []), ensure_ascii=False))
        )
        log.write(banner.encode("utf-8", "replace"))

        kwargs = {
            "cwd": job.get("cwd") or None,
            "env": env,
            "stdin": subprocess.DEVNULL,
            "stdout": log,
            "stderr": subprocess.STDOUT,
            "close_fds": True,
        }
        if os.name == "nt":
            # Avoid flashing a console window; the scheduled runner has no console.
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        try:
            child = subprocess.Popen(list(job["argv"]), **kwargs)
        except Exception as exc:  # noqa: BLE001 - report any spawn failure into status
            log.write(("\n[outlive] failed to start command: %s\n" % exc).encode("utf-8", "replace"))
            log.close()
            return finish("failed", 127, str(exc))

        status["child_pid"] = child.pid
        status["updated_at"] = utc_now()
        write_json(status_path, status)

        exit_code = child.wait()
        try:
            log.write(("\n[outlive] command exited with %s at %s\n" % (exit_code, utc_now())).encode("utf-8"))
            log.flush()
        except OSError:
            pass
        log.close()
        if stop_marker.exists():
            return finish("stopped", exit_code)
        return finish("succeeded" if exit_code == 0 else "failed", exit_code)
    except BaseException as exc:  # noqa: BLE001 - still leave a final status behind
        try:
            log.write(("\n[outlive] runner error: %r\n" % (exc,)).encode("utf-8", "replace"))
            log.flush()
        except Exception:
            pass
        try:
            log.close()
        except Exception:
            pass
        # If the stop marker appeared during a signal, report it as stopped.
        if stop_marker.exists():
            return finish("stopped", None)
        return finish("failed", None, repr(exc))


if __name__ == "__main__":
    raise SystemExit(main())
