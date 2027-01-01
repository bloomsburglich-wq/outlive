# outlive

**Run long jobs so they outlive your terminal, IDE, and AI-agent session.**

`outlive` is a small, dependency-free command-line tool that launches a long-running command in a detached process and gives you straightforward commands to inspect, follow, stop, and clean up afterwards. On Windows the job is handed to Task Scheduler. On macOS and Linux it starts in a new session. The shell (or the agent host) that launched it can exit without taking the job with it.

```console
$ outlive run train -- python train.py --steps 100000
started train (running)
  log: C:\Users\me\AppData\Local\outlive\jobs\train\job.log
  status: outlive status train
$ outlive logs train -f
```

## The problem this solves

Long jobs started from a terminal or an AI coding agent die in depressingly ordinary ways:

- closing the terminal, or a host/IDE restart, kills child processes;
- a stray `Ctrl+C` reaches the whole console group;
- on Windows there is no `nohup`/`setsid`, and `Start-Process`, WMI and Task Scheduler have very different survivor behaviour;
- an agent session that spawned a multi-hour training or render may be restarted before the job finishes.

`outlive` was built while supervising multi-hour voice-model training runs on Windows from an agent session: a host restart delivered `Ctrl+C` to the console group and killed the run right after it had loaded its checkpoints. `outlive` moves the actual work out of the caller's console, records its status in plain JSON files, and leaves a log that can be followed from any other shell.

It is infrastructure for the growing "agent starts a long job" workflow. It is small enough to audit in one sitting and has no service or daemon of its own to trust or install.

## Features

- **One command to detach**: `outlive run NAME -- COMMAND [ARGS...]`.
- **Real survivability**: Windows Task Scheduler on Windows; a new session on macOS/Linux.
- **Manage from anywhere**: `list`, `status`, `logs -f`, `stop`, `rm`, `clean`, `doctor`.
- **Good for scripts and agents**: `--json` on `run`, `list`, `status`, `stop`, `clean`, `doctor`.
- **Keeps context**: working directory and environment are snapshotted at launch (opt out with `--no-env-inherit`).
- **Zero dependencies**: Python 3.9+ standard library only.
- **No daemon**: the OS scheduler owns the job; state is a directory per job.
- **Cross-platform tests**: unit tests everywhere; integration tests run the real backend in CI on Ubuntu, macOS and Windows.

## Install

Until a PyPI release is published, install from source:

```console
git clone https://github.com/bloomsburglich-wq/outlive.git
cd outlive
python -m pip install .
```

Or run directly from a checkout without installing:

```console
python -m outlive --help
```

In the examples below, `outlive` can be replaced by `python -m outlive`.

## Usage

```console
# Start a job. Everything after "--" is your command and its arguments.
outlive run train -- python train.py --steps 100000

# Optional: choose a working directory and extra environment variables.
outlive run render --cwd D:\work\scene --env FOO=bar -- blender -b scene.blend -a

outlive list                        # NAME  STATE  PID  ELAPSED  COMMAND
outlive status train                # human-readable status
outlive status train --json         # machine-readable status
outlive logs train                   # last 40 lines of combined stdout/stderr
outlive logs train -n 200            # last 200 lines
outlive logs train -f                # follow until the job reaches a final state
outlive stop train                   # stop the job and its child process tree
outlive rm train                     # remove a finished job's task entry, state and log
outlive clean                        # remove all finished jobs
outlive doctor                       # backend, python, state directory diagnostics
```

Example JSON:

```json
{
  "name": "train",
  "state": "running",
  "runner_pid": 12345,
  "child_pid": 12346,
  "log": "C:\\Users\\me\\AppData\\Local\\outlive\\jobs\\train\\job.log",
  "jobdir": "C:\\Users\\me\\AppData\\Local\\outlive\\jobs\\train",
  "task_name": "outlive-train-1a2b3c4d"
}
```

Exit status of `outlive` itself is `0` when the management action succeeded; use `outlive status --json` to read the job's own `exit_code`. A job's final `state` is one of `succeeded` (exit 0), `failed` (non-zero or could not start), or `stopped`.

## How it works

Each `outlive run` creates `<state>/jobs/<name>/` containing:

| File | Purpose |
| --- | --- |
| `job.json` | Command, working directory, creation time, scheduler task name |
| `env.json` | Environment snapshot at launch (mode 0600 where supported) |
| `status.json` | Written by the detached runner: state, runner/child PIDs, exit code |
| `job.log` | Combined stdout/stderr plus short start/exit banners |

The **runner** (`outlive/_runner.py`) is a standalone script. It loads `job.json`/`env.json`, records its PID, starts your command with stdio redirected to `job.log`, waits for it, and writes the final state and exit code. It has no dependency on the surrounding package.

### Windows

`outlive` creates a per-user Task Scheduler entry (`schtasks /create`, one-shot trigger in the past) whose action runs the runner via `pythonw.exe` when available, then starts it immediately with `schtasks /run`. The task is executed by the Task Scheduler service rather than as a child of your console, which is what lets it survive the console closing, `Ctrl+C` in that console, and the launching host restarting. `stop` writes a stop marker and terminates the child's process tree (`taskkill /T`), ends the scheduled task, and the runner records `stopped` if it gets the chance. `rm`/`clean` also delete the scheduled task entry.

### macOS and Linux

The runner is started with `subprocess.Popen(..., start_new_session=True)`, which is the `setsid` behaviour (`nohup` without the signal-ignoring quirks and without needing a binary called `setsid`). `stop` kills the job's process group with `SIGTERM`, escalating to `SIGKILL` after a grace period.

### State locations

- Windows: `%LOCALAPPDATA%\outlive`
- macOS: `~/Library/Application Support/outlive`
- Linux/other POSIX: `$XDG_STATE_HOME/outlive` or `~/.local/state/outlive`
- Override for tests or custom setups: `OUTLIVE_HOME=/some/dir`

## Platform support

| Platform | Backend | Status |
| --- | --- | --- |
| Windows 10/11 | Task Scheduler + process-tree stop | Primary target; integration-tested locally |
| Linux | New session (`start_new_session`) | Unit + integration tests in CI |
| macOS | New session (`start_new_session`) | Unit + integration tests in CI |

No admin rights are normally required: the scheduled task is created in the current user's context.

## Limits and honest notes

`outlive` is a focused launcher and status tool, not a production-grade process supervisor. In particular:

- **No automatic restart**: if a job crashes the machine reboots or the OS kills the process, `outlive` records `failed`/`lost`; it does not retry. For production services use systemd, supervisord, Windows Services or similar.
- **Not persisted across reboot**: the Windows Task Scheduler entry is one-shot and fires now, not at boot.
- **Names are unique**: a name can be reused only after `outlive rm NAME` (or `outlive clean` for finished jobs).
- **Logs are not rotated**; a very chatty job can produce a large `job.log`. `logs` reads only the tail (last 256 KB by default) for display.
- **Environment snapshot contains secrets** present in your environment. It is written to the per-user state directory with restrictive permissions where the OS supports it. Use `--no-env-inherit` (and `--env KEY=VALUE` for what you need) if that matters to you. `rm`/`clean` deletes the snapshot and log.
- **Stop is forceful**: after a short grace period the child process tree is killed; child processes that deliberately detach from the tree may need their own cleanup.
- **Windows scheduled-task availability** is assumed to be normal desktop Windows. Locked-down CI images may disallow task creation; set `OUTLIVE_SKIP_INTEGRATION=1` to skip the integration tests there.
- **Linux/macOS support is exercised in CI**, but the author's day-to-day testing has been on Windows.

## Roadmap

- Retry/restart policy with backoff.
- Log rotation.
- A small queue and concurrency limit.
- Export a job as a systemd unit or launchd plist.
- Optional job metadata/tags and shell completion.

Contributions and issues are welcome. Keep the tool small, stdlib-only, and boringly readable.

## Development

```console
python -m unittest discover -s tests -v
```

The integration tests use the real platform backend (Task Scheduler on Windows, a new session on POSIX), create short-lived jobs with unique names, and clean up after themselves. Set `OUTLIVE_SKIP_INTEGRATION=1` to run only the unit tests.

The runner is standalone; `outlive/_runner.py` is the only file a detached process needs.

## License

MIT. See [LICENSE](LICENSE).
