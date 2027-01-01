"""End-to-end tests against the real platform backend.

Set OUTLIVE_SKIP_INTEGRATION=1 to skip these (useful on locked-down CI hosts
where creating a per-user scheduled task is not allowed).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(os.environ.get("OUTLIVE_SKIP_INTEGRATION") == "1", "integration tests disabled")
class BackendIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="outlive-int-"))
        self.env = os.environ.copy()
        self.env["OUTLIVE_HOME"] = str(self.tmp)
        self.name = "T" + uuid.uuid4().hex[:10]

    def tearDown(self):
        try:
            self._cli("stop", self.name, timeout=20)
        except Exception:
            pass
        try:
            self._cli("rm", self.name, timeout=15)
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _cli(self, *args, timeout=40):
        return subprocess.run(
            [sys.executable, "-m", "outlive", *args],
            cwd=str(ROOT),
            env=self.env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def _status_json(self):
        proc = self._cli("status", self.name, "--json")
        if proc.returncode != 0:
            return None
        try:
            return json.loads(proc.stdout)
        except ValueError:
            return None

    def _wait_for_state(self, wanted, timeout=30):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            last = self._status_json()
            if last and last.get("state") in wanted:
                return last
            time.sleep(0.4)
        self.fail("timed out waiting for %s; last status: %r" % (sorted(wanted), last))

    def test_run_survives_launcher_and_logs(self):
        cmd = [
            sys.executable, "-u", "-c",
            "import time; print('hello-outlive', flush=True); "
            "time.sleep(1.5); print('bye-outlive', flush=True)",
        ]
        proc = self._cli("run", self.name, "--json", "--", *cmd, timeout=50)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        info = json.loads(proc.stdout)
        self.assertEqual(info["name"], self.name)
        self.assertIn(info["state"], ("starting", "running", "succeeded"))
        self.assertIsInstance(info.get("runner_pid"), int)

        status = self._wait_for_state({"succeeded", "failed"}, timeout=40)
        self.assertEqual(status["state"], "succeeded", status)
        self.assertEqual(status.get("exit_code"), 0)

        logs = self._cli("logs", self.name, "-n", "20")
        self.assertEqual(logs.returncode, 0, logs.stderr)
        self.assertIn("hello-outlive", logs.stdout)
        self.assertIn("bye-outlive", logs.stdout)

        listing = self._cli("list", "--json")
        rows = json.loads(listing.stdout)
        self.assertTrue(any(r["name"] == self.name for r in rows))

    def test_stop_kills_running_job(self):
        cmd = [
            sys.executable, "-u", "-c",
            "import time; print('sleeping-outlive', flush=True); time.sleep(60)",
        ]
        proc = self._cli("run", self.name, "--json", "--", *cmd, timeout=50)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        status = self._wait_for_state({"running", "succeeded", "failed"}, timeout=30)
        self.assertEqual(status["state"], "running", status)

        stopped = self._cli("stop", self.name, "--json", timeout=30)
        self.assertEqual(stopped.returncode, 0, stopped.stdout + stopped.stderr)
        final = self._wait_for_state({"stopped", "failed", "succeeded"}, timeout=20)
        self.assertIn(final["state"], ("stopped", "failed"), final)

        removed = self._cli("rm", self.name, timeout=20)
        self.assertEqual(removed.returncode, 0, removed.stdout + removed.stderr)
        missing = self._cli("status", self.name)
        self.assertNotEqual(missing.returncode, 0)


if __name__ == "__main__":
    unittest.main()
