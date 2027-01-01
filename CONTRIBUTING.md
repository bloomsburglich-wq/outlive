# Contributing

Thanks for taking a look at `outlive`.

## Ground rules

- Python 3.9+ and the standard library only for the runtime package.
- Keep the runner (`outlive/_runner.py`) standalone (stdlib imports only).
- Every behaviour change should come with a test in `tests/`.
- Windows is the primary backend; POSIX is exercised in CI. Don't claim platform support you haven't tested.

## Run the tests

```console
python -m unittest discover -s tests -v
```

For a quick unit-only run on machines where creating a scheduled task is not allowed:

```console
OUTLIVE_SKIP_INTEGRATION=1 python -m unittest discover -s tests -v
```

On Windows (PowerShell):

```powershell
$env:OUTLIVE_SKIP_INTEGRATION = "1"; python -m unittest discover -s tests -v
```

## Design notes

- One directory per job under the state root; immutable `job.json`, runner-written `status.json`.
- No background daemon. The OS scheduler / a new session owns the job.
- `run` must be explicit about the command: `outlive run NAME -- COMMAND ...`.
- Exit codes: `0` management action succeeded; `1` error; `130` interrupted while following logs.
- Keep the CLI text stable enough to be usable from scripts; use `--json` for machine-readable output.

## Reporting bugs

Please include:

- OS and Python version (`outlive doctor --json`),
- the command you ran (redact secrets),
- `outlive status NAME --json`,
- the last lines of `outlive logs NAME`.
