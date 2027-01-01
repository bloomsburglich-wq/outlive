<div align="center">
  <a href="https://github.com/bloomsburglich-wq/outlive">
    <img src="assets/banner.svg" alt="outlive — long jobs that outlive your terminal" width="100%">
  </a>

  <p><b>Run long jobs so they outlive your terminal, IDE, and AI-agent session.</b></p>

  <p>
    <a href="https://github.com/bloomsburglich-wq/outlive/actions/workflows/test.yml"><img src="https://github.com/bloomsburglich-wq/outlive/actions/workflows/test.yml/badge.svg" alt="tests"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-3b82f6?style=flat-square" alt="MIT license"></a>
    <img src="https://img.shields.io/badge/python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.9+">
    <img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-64748b?style=flat-square" alt="Windows, macOS, Linux">
    <img src="https://img.shields.io/badge/version-0.1.0-22c55e?style=flat-square" alt="v0.1.0">
  </p>

  <p>
    <b>English</b> · <a href="README.zh-CN.md">简体中文</a>
  </p>
</div>

> **A long training run should not die because a window closed.**
> `outlive` starts any command outside your console and keeps its status in plain JSON files. Walk away, close the terminal, let the agent host restart — the job keeps going, and you can still check on it from another shell.

## ✨ What you get

| | |
| :-- | :-- |
| 🚀 **One command to detach** | `outlive run NAME -- COMMAND ...`. No daemon to install, no config file, no shell gymnastics. |
| 🛡️ **Survives the usual killers** | Windows: Task Scheduler runs the job outside your console. macOS/Linux: the runner starts in a new session. Closing the terminal, a stray `Ctrl+C`, or an IDE/agent restart no longer takes it down. |
| 👀 **Everything stays visible** | `list`, `status`, `logs -f`, `stop`, `rm`, `clean`. State lives in plain JSON; output goes to a log you can follow from anywhere. |
| 🤖 **Built for scripts and agents** | `--json` on every management command, stable exit codes, unique job names, no interactive prompts. |
| 🧳 **Keeps context** | Working directory and environment are snapshotted at launch (opt out with `--no-env-inherit`). |
| 🪶 **Small enough to audit** | Python 3.9+, standard library only, no daemon, no hidden state, MIT licensed. |

<p align="center">
  <img src="assets/terminal.svg" alt="outlive terminal demo" width="94%">
</p>

## 🤔 Why this exists

Long jobs started from a terminal or an AI coding agent die in painfully ordinary ways:

- closing the terminal, or an IDE / host restart, kills child processes;
- a stray `Ctrl+C` reaches the whole console group;
- on Windows there is no `nohup` / `setsid`, and `Start-Process`, WMI and Task Scheduler behave very differently;
- an agent session that spawned a multi-hour training or render may get restarted before the job finishes.

`outlive` was born while supervising multi-hour voice-model training runs on Windows from an agent session. A host restart delivered `Ctrl+C` to the console group and killed the run right after it had loaded its checkpoints. `outlive` moves the work out of the caller's console, records its state in files, and leaves a log any other shell can follow.

> **Project status:** v0.1.0 — early, tested, and deliberately small. No adoption claims yet; it is a focused tool for a specific, recurring problem.

## 🚀 Install

Until a PyPI release is published, install from GitHub:

```bash
pip install "git+https://github.com/bloomsburglich-wq/outlive.git"
```

Or from a clone:

```bash
git clone https://github.com/bloomsburglich-wq/outlive.git
cd outlive
python -m pip install .
```

Zero-install from a checkout:

```bash
python -m outlive --help
```

In the examples below, `outlive` can be replaced by `python -m outlive`.

## ⚡ Quick start

```console
# Start a job. Everything after "--" is your command and its arguments.
outlive run train -- python train.py --steps 100000

# Optional: choose a working directory and extra environment variables.
outlive run render --cwd D:\work\scene --env FOO=bar -- blender -b scene.blend -a

outlive list                  # NAME  STATE  PID  ELAPSED  COMMAND
outlive status train          # human-readable status
outlive status train --json   # machine-readable status
outlive logs train            # last 40 lines of combined stdout/stderr
outlive logs train -n 200     # last 200 lines
outlive logs train -f         # follow until the job reaches a final state
outlive stop train            # stop the job and its child process tree
outlive rm train              # remove a finished job's task entry, state and log
outlive clean                 # remove all finished jobs
outlive doctor                # backend, Python and state-directory diagnostics
```

Example JSON from `outlive status train --json`:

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

`outlive` itself exits `0` when the management action succeeded; read the job's own `exit_code` from `outlive status --json`. A job's final `state` is `succeeded` (exit 0), `failed` (non-zero or could not start), or `stopped`.

## 🧰 Command reference

| Command | What it does |
| :-- | :-- |
| `outlive run NAME [--cwd DIR] [--env K=V] [--no-env-inherit] -- CMD...` | Snapshot context and launch `CMD` detached. |
| `outlive list [--json]` | All jobs with state, runner PID, elapsed time and command. |
| `outlive status NAME [--json]` | Full status of one job, including exit code and log path. |
| `outlive logs NAME [-n N] [-f]` | Tail (and optionally follow) combined stdout/stderr. |
| `outlive stop NAME [--json]` | Terminate the job's process tree and mark it stopped. |
| `outlive rm NAME` | Delete a finished job's scheduler entry, state directory and log. |
| `outlive clean [--json]` | Remove all finished jobs. |
| `outlive doctor [--json]` | Show backend, Python, state directory and writability diagnostics. |

Job names are unique and must match `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`. A name can be reused after `outlive rm NAME` (or `outlive clean`).

## ⚙️ How it works

```mermaid
flowchart LR
    L["your shell / agent"] -->|"outlive run NAME -- CMD"| C["outlive CLI"]
    C --> R["standalone runner"]
    R --> J["your command"]
    J --> G["job.log"]
    R --> S["status.json"]
    G --> LF["outlive logs -f"]
    S --> LS["outlive status --json"]
    R -.->|"Windows: Task Scheduler"| OUT["outside the caller's console"]
    R -.->|"macOS / Linux: new session"| OUT
```

Each `outlive run` creates `<state>/jobs/<name>/`:

| File | Purpose |
| :-- | :-- |
| `job.json` | Command, working directory, creation time, scheduler task name |
| `env.json` | Environment snapshot at launch (mode 0600 where supported) |
| `status.json` | Written by the detached runner: state, runner/child PIDs, exit code |
| `job.log` | Combined stdout/stderr plus short start/exit banners |

The **runner** (`outlive/_runner.py`) is a standalone stdlib-only script. It loads `job.json` and `env.json`, records its PID, starts your command with stdio redirected to `job.log`, waits for it, and writes the final state and exit code.

**Windows.** `outlive` creates a per-user Task Scheduler entry (`schtasks /create`, one-shot trigger in the past) whose action runs the runner via `pythonw.exe` when available, then starts it immediately with `schtasks /run`. Task Scheduler runs the job outside your console, so closing the window, `Ctrl+C` in that console, or the launching host restarting does not kill it. `stop` writes a stop marker, terminates the child's process tree (`taskkill /T`), ends the scheduled task and records `stopped`. `rm` / `clean` also delete the task entry.

**macOS and Linux.** The runner starts with `subprocess.Popen(..., start_new_session=True)` — the `setsid` behaviour without needing a binary called `setsid`. `stop` signals the job's process group with `SIGTERM`, escalating to `SIGKILL` after a grace period.

## 🗂️ State locations

| Platform | State directory |
| :-- | :-- |
| Windows | `%LOCALAPPDATA%\outlive` |
| macOS | `~/Library/Application Support/outlive` |
| Linux / other POSIX | `$XDG_STATE_HOME/outlive` or `~/.local/state/outlive` |
| Any (override) | `OUTLIVE_HOME=/some/dir` |

## 🔒 Privacy and safety notes

- **Environment snapshot:** `env.json` contains the environment variables present at launch, including any secrets. It lives in your per-user state directory with restrictive permissions where supported. Use `--no-env-inherit` (and `--env KEY=VALUE` for what you need) if that matters. `rm` / `clean` deletes the snapshot and log.
- **Same user, same power:** jobs run with your user's privileges. Protect your account and state directory.
- **No hidden network calls:** `outlive` itself does not call the network. `pip install` obviously fetches the package.

## 🧭 Scope and honest notes

`outlive` is a focused launcher and status tool, not a production-grade process supervisor.

- **No automatic restart:** if a job crashes or the machine reboots, `outlive` records `failed` / `lost`; it does not retry. For production services use systemd, supervisord, Windows Services or similar.
- **Not persisted across reboot:** the Windows Task Scheduler entry is one-shot and fires now, not at boot.
- **Logs are not rotated**; a very chatty job can produce a large `job.log`. `logs` reads only the tail (last 256 KB by default) for display.
- **Stop is forceful:** after a short grace period the child process tree is killed. Processes that deliberately detach from the tree may need their own cleanup.
- **Linux / macOS support is exercised in CI**; day-to-day testing has focused on Windows.

## 🗺️ Roadmap

- [ ] Retry / restart policy with backoff
- [ ] Log rotation
- [ ] Small queue and concurrency limit
- [ ] Export a job as a systemd unit or launchd plist
- [ ] Optional tags and shell completion

## 🤝 Contributing

Issues and pull requests are welcome. Keep the tool small, stdlib-only, and boringly readable.

```bash
python -m unittest discover -s tests -v
```

The integration tests use the real platform backend (Task Scheduler on Windows, a new session on POSIX), create short-lived jobs with unique names, and clean up after themselves. Set `OUTLIVE_SKIP_INTEGRATION=1` to run only the unit tests.

See [CONTRIBUTING.md](CONTRIBUTING.md) for details.

## 📄 License

[MIT](LICENSE) © 2027 Outlive contributors

<div align="center">
  <sub>Built for jobs that take hours — and for terminals that don't always stay open.</sub><br><br>
  <sub><b>English</b> · <a href="README.zh-CN.md">简体中文</a></sub>
</div>
