"""Command line interface for outlive."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__, backend, core


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _fmt_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return "%dh%02dm" % (hours, minutes)
    if minutes:
        return "%dm%02ds" % (minutes, secs)
    return "%ds" % secs


def _command_preview(argv: List[str], limit: int = 60) -> str:
    if os.name == "nt":
        text = subprocess.list2cmdline([str(a) for a in argv])
    else:
        text = shlex.join([str(a) for a in argv])
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="outlive",
        description="Run long jobs so they outlive your terminal, IDE and AI-agent session.",
    )
    parser.add_argument("--version", action="version", version="outlive %s" % __version__)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="start a job detached from this shell")
    run.add_argument("name", help="unique job name (A-Z, a-z, 0-9, '.', '_', '-')")
    run.add_argument("--cwd", default=None, help="working directory (default: current directory)")
    run.add_argument("--env", action="append", default=[], metavar="KEY=VALUE", help="extra environment variable (repeatable)")
    run.add_argument("--no-env-inherit", action="store_true", help="do not snapshot the caller's environment")
    run.add_argument("--json", action="store_true", help="machine-readable output")

    lst = sub.add_parser("list", help="list jobs")
    lst.add_argument("--json", action="store_true", help="machine-readable output")

    status = sub.add_parser("status", help="show one job")
    status.add_argument("name")
    status.add_argument("--json", action="store_true", help="machine-readable output")

    logs = sub.add_parser("logs", help="print the job's combined stdout/stderr")
    logs.add_argument("name")
    logs.add_argument("-n", "--lines", type=int, default=40, help="number of lines (default: 40)")
    logs.add_argument("-f", "--follow", action="store_true", help="keep printing until the job ends")

    stop = sub.add_parser("stop", help="stop a running job and its child processes")
    stop.add_argument("name")
    stop.add_argument("--json", action="store_true", help="machine-readable output")

    rm = sub.add_parser("rm", help="delete a finished job's scheduler entry, state and log")
    rm.add_argument("name")

    clean = sub.add_parser("clean", help="delete all finished jobs")
    clean.add_argument("--json", action="store_true", help="machine-readable output")

    doctor = sub.add_parser("doctor", help="show backend and state directory diagnostics")
    doctor.add_argument("--json", action="store_true", help="machine-readable output")
    return parser


def cmd_run(args: argparse.Namespace, command: List[str]) -> int:
    if not command:
        raise core.OutliveError("no command given after '--'")
    jobdir = core.create_job(
        args.name,
        command,
        cwd=args.cwd,
        env_overrides=args.env,
        inherit_env=not args.no_env_inherit,
    )
    job = core.load_job(args.name)
    try:
        backend.start(jobdir, job)
    except Exception:
        backend.remove_task(jobdir, job)
        core.remove_job_dir(jobdir)
        raise

    deadline = time.monotonic() + 20.0
    status = None
    while time.monotonic() < deadline:
        status = core.read_status(jobdir)
        if status is not None:
            break
        time.sleep(0.15)
    if status is None:
        print(
            "outlive: the job was handed to the scheduler but its runner did not report within 20s.",
            file=sys.stderr,
        )
        print("  task: %s" % job.get("task_name"), file=sys.stderr)
        print("  check: outlive status %s  /  outlive logs %s" % (args.name, args.name), file=sys.stderr)
        return 1

    state = core.job_state(jobdir)
    payload = {
        "name": args.name,
        "state": state,
        "runner_pid": status.get("runner_pid"),
        "child_pid": status.get("child_pid"),
        "log": str(jobdir / "job.log"),
        "jobdir": str(jobdir),
        "task_name": job.get("task_name"),
    }
    if args.json:
        _print_json(payload)
    else:
        print("started %s (%s)" % (args.name, state))
        print("  log: %s" % (jobdir / "job.log"))
        print("  status: outlive status %s" % args.name)
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    rows = core.list_jobs()
    if args.json:
        payload = []
        for row in rows:
            job, status = row["job"], row["status"] or {}
            payload.append({
                "name": row["name"],
                "state": row["state"],
                "runner_pid": status.get("runner_pid"),
                "child_pid": status.get("child_pid"),
                "exit_code": status.get("exit_code"),
                "created_at": job.get("created_at"),
                "started_at": status.get("started_at"),
                "finished_at": status.get("finished_at"),
                "argv": job.get("argv", []),
                "cwd": job.get("cwd"),
                "log": str(row["jobdir"] / "job.log"),
            })
        _print_json(payload)
        return 0
    if not rows:
        print("no jobs")
        return 0
    now = time.time()
    table = [["NAME", "STATE", "PID", "ELAPSED", "COMMAND"]]
    for row in rows:
        job, status = row["job"], row["status"] or {}
        started = core.parse_utc(status.get("started_at")) or core.parse_utc(job.get("created_at")) or now
        ended = core.parse_utc(status.get("finished_at")) or now
        table.append([
            str(row["name"]),
            str(row["state"]),
            str(status.get("runner_pid") or "-"),
            _fmt_duration(ended - started),
            _command_preview(job.get("argv", [])),
        ])
    widths = [max(len(line[i]) for line in table) for i in range(4)]
    for line in table:
        print("  ".join(line[i].ljust(widths[i]) for i in range(4)) + "  " + line[4])
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    job = core.load_job(args.name)
    jobdir = core.job_dir(args.name)
    status = core.read_status(jobdir) or {}
    state = core.job_state(jobdir)
    payload = {
        "name": job.get("name", args.name),
        "state": state,
        "argv": job.get("argv", []),
        "cwd": job.get("cwd"),
        "created_at": job.get("created_at"),
        "runner_pid": status.get("runner_pid"),
        "child_pid": status.get("child_pid"),
        "started_at": status.get("started_at"),
        "finished_at": status.get("finished_at"),
        "exit_code": status.get("exit_code"),
        "log": str(jobdir / "job.log"),
        "jobdir": str(jobdir),
        "task_name": job.get("task_name"),
    }
    if status.get("error"):
        payload["error"] = status["error"]
    if args.json:
        _print_json(payload)
        return 0
    print("name: %s" % payload["name"])
    print("state: %s" % payload["state"])
    print("argv: %s" % json.dumps(payload["argv"], ensure_ascii=False))
    print("cwd: %s" % payload["cwd"])
    for key in ("runner_pid", "child_pid", "started_at", "finished_at", "exit_code"):
        if payload.get(key) is not None:
            print("%s: %s" % (key, payload[key]))
    print("created_at: %s" % payload["created_at"])
    print("log: %s" % payload["log"])
    if payload.get("error"):
        print("error: %s" % payload["error"])
    return 0


def _drain_log(path: Path, offset: int) -> int:
    try:
        size = path.stat().st_size
    except OSError:
        return offset
    if size <= offset:
        return offset
    with open(path, "rb") as fh:
        fh.seek(offset)
        data = fh.read()
        offset = fh.tell()
    sys.stdout.write(data.decode("utf-8", errors="replace"))
    sys.stdout.flush()
    return offset


def cmd_logs(args: argparse.Namespace) -> int:
    core.load_job(args.name)
    jobdir = core.job_dir(args.name)
    log_path = jobdir / "job.log"
    tail = core.read_log_tail(log_path, args.lines)
    if tail:
        print(tail)
    if not args.follow:
        return 0
    try:
        offset = log_path.stat().st_size
    except OSError:
        offset = 0
    while True:
        offset = _drain_log(log_path, offset)
        if not core.is_active(core.job_state(jobdir)):
            _drain_log(log_path, offset)
            break
        time.sleep(0.5)
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    job = core.load_job(args.name)
    jobdir = core.job_dir(args.name)
    state = core.job_state(jobdir)
    if not core.is_active(state):
        message = "job %s is already %s" % (args.name, state)
        if args.json:
            _print_json({"name": args.name, "state": state, "changed": False})
        else:
            print(message)
        return 0
    backend.stop(jobdir, job)
    status = backend.finalize_stop(jobdir)
    new_state = core.job_state(jobdir)
    payload = {
        "name": args.name,
        "state": new_state,
        "changed": True,
        "exit_code": status.get("exit_code"),
    }
    if args.json:
        _print_json(payload)
    else:
        print("stopped %s (%s)" % (args.name, new_state))
    return 0


def cmd_rm(args: argparse.Namespace) -> int:
    job = core.load_job(args.name)
    jobdir = core.job_dir(args.name)
    state = core.job_state(jobdir)
    if core.is_active(state):
        raise core.JobActive("job is still %s; stop it first: outlive stop %s" % (state, args.name))
    backend.remove_task(jobdir, job)
    core.remove_job_dir(jobdir)
    print("removed %s" % args.name)
    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    removed = []
    for row in core.list_jobs():
        if core.is_active(row["state"]):
            continue
        backend.remove_task(row["jobdir"], row["job"])
        core.remove_job_dir(row["jobdir"])
        removed.append(row["name"])
    if args.json:
        _print_json({"removed": removed})
    elif removed:
        print("removed finished jobs: %s" % ", ".join(removed))
    else:
        print("nothing to clean")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    info = backend.doctor()
    if args.json:
        _print_json(info)
    else:
        for key, value in info.items():
            print("%s: %s" % (key, value))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    tail: Optional[List[str]] = None
    if raw and raw[0] == "run" and "--" in raw:
        split_at = raw.index("--")
        tail = raw[split_at + 1:]
        raw = raw[:split_at]
    args = parser.parse_args(raw)
    try:
        if args.command == "run":
            if tail is None:
                parser.error("run needs a command after '--': outlive run NAME -- COMMAND [ARGS...]")
            return cmd_run(args, tail)
        if args.command == "list":
            return cmd_list(args)
        if args.command == "status":
            return cmd_status(args)
        if args.command == "logs":
            return cmd_logs(args)
        if args.command == "stop":
            return cmd_stop(args)
        if args.command == "rm":
            return cmd_rm(args)
        if args.command == "clean":
            return cmd_clean(args)
        if args.command == "doctor":
            return cmd_doctor(args)
    except core.OutliveError as exc:
        print("outlive: error: %s" % exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0
