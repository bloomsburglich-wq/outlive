import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from outlive import core  # noqa: E402

RUNNER = Path(core.__file__).with_name("_runner.py")


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.old_home = os.environ.get("OUTLIVE_HOME")
        self.tmp = Path(tempfile.mkdtemp(prefix="outlive-unit-"))
        os.environ["OUTLIVE_HOME"] = str(self.tmp)

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("OUTLIVE_HOME", None)
        else:
            os.environ["OUTLIVE_HOME"] = self.old_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_name_rules(self):
        self.assertEqual(core.validate_name("train-01"), "train-01")
        for bad in ("", "has space", "../escape", "-starts-with-dash", "a/b", "x" * 65, "中文"):
            with self.assertRaises(core.InvalidName):
                core.validate_name(bad)

    def test_create_job_records_definition_env_and_status(self):
        jd = core.create_job(
            "demo",
            [sys.executable, "-c", "print(1)"],
            cwd=str(ROOT),
            env_overrides=["OUTLIVE_TEST=ok", "OUTLIVE_EMPTY="],
            inherit_env=False,
        )
        job = core.load_job("demo")
        self.assertEqual(job["name"], "demo")
        self.assertEqual(job["cwd"], str(ROOT))
        self.assertEqual(job["argv"], [sys.executable, "-c", "print(1)"])
        self.assertEqual(core.job_dir("demo"), jd)
        self.assertEqual(core.job_state(jd), "starting")
        env = json.loads((jd / "env.json").read_text(encoding="utf-8"))
        self.assertEqual(env, {"OUTLIVE_TEST": "ok", "OUTLIVE_EMPTY": ""})
        self.assertTrue(job["task_name"].startswith("outlive-demo-"))
        with self.assertRaises(core.JobExists):
            core.create_job("demo", [sys.executable, "-c", "pass"])

    def test_bad_cwd_and_env_are_rejected_without_leaving_state(self):
        with self.assertRaises(core.OutliveError):
            core.create_job("nocwd", ["echo"], cwd=str(self.tmp / "missing"))
        with self.assertRaises(core.OutliveError):
            core.create_job("badenv", ["echo"], env_overrides=["NO_EQUALS"])
        self.assertFalse((self.tmp / "jobs" / "badenv").exists())

    def test_list_jobs_and_log_tail(self):
        jd = core.create_job("one", ["echo"], inherit_env=False)
        log = jd / "job.log"
        # Write LF bytes explicitly so offsets are identical on Windows and POSIX.
        log.write_bytes(("\n".join("line-%d" % i for i in range(10)) + "\n").encode("utf-8"))
        rows = core.list_jobs()
        self.assertEqual([r["name"] for r in rows], ["one"])
        self.assertEqual(core.job_state(jd), "starting")
        self.assertEqual(core.read_log_tail(log, 3), "line-7\nline-8\nline-9")
        # Truncating mid-line drops the partial first line instead of showing a fragment.
        self.assertEqual(core.read_log_tail(log, 3, max_bytes=12), "line-9")
        self.assertEqual(core.read_log_tail(log, 3, max_bytes=14), "line-8\nline-9")
        self.assertEqual(core.read_log_tail(jd / "missing.log", 3), "")

    def test_runner_success_captures_env_and_output(self):
        jd = core.create_job(
            "runner-ok",
            [
                sys.executable, "-u", "-c",
                "import os; print('hello-runner', flush=True); "
                "print('EV=' + os.environ.get('OUTLIVE_TEST', ''), flush=True)",
            ],
            env_overrides=["OUTLIVE_TEST=yes"],
            inherit_env=True,
        )
        proc = subprocess.run([sys.executable, str(RUNNER), str(jd)], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        status = core.read_status(jd)
        self.assertEqual(status["state"], "succeeded")
        self.assertEqual(status["exit_code"], 0)
        self.assertIsInstance(status["runner_pid"], int)
        self.assertIsInstance(status["child_pid"], int)
        self.assertEqual(core.job_state(jd), "succeeded")
        log = (jd / "job.log").read_text(encoding="utf-8")
        self.assertIn("hello-runner", log)
        self.assertIn("EV=yes", log)
        self.assertIn("command exited with 0", log)

    def test_runner_nonzero_exit_and_missing_executable(self):
        jd = core.create_job(
            "runner-fail",
            [sys.executable, "-c", "import sys; sys.exit(3)"],
            inherit_env=True,
        )
        subprocess.run([sys.executable, str(RUNNER), str(jd)], capture_output=True, text=True, timeout=30)
        status = core.read_status(jd)
        self.assertEqual(status["state"], "failed")
        self.assertEqual(status["exit_code"], 3)

        jd2 = core.create_job("runner-missing", ["definitely-not-a-real-executable-xyz"], inherit_env=True)
        subprocess.run([sys.executable, str(RUNNER), str(jd2)], capture_output=True, text=True, timeout=30)
        status2 = core.read_status(jd2)
        self.assertEqual(status2["state"], "failed")
        self.assertEqual(status2["exit_code"], 127)
        self.assertIn("failed to start command", (jd2 / "job.log").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
