"""Check the original transport boundary, optional dependency and sampled scope."""
from hashlib import sha256
from importlib.util import find_spec
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from mechrunbook import api, motion_cli


ROOT = Path(__file__).resolve().parents[1]


class MotionCLI(unittest.TestCase):
    def cli(self, *args, code=0, raw=None, bare=False):
        env = os.environ.copy()
        if bare:
            env.pop("PYTHONPATH", None)
        cmd = [sys.executable, "-B"] + (["-S"] if bare else [])
        run = subprocess.run([*cmd, "-m", "mechrunbook", *args], input=raw, cwd=ROOT,
                             capture_output=True, env=env, timeout=60)
        self.assertEqual((code, b""), (run.returncode, run.stderr), run.stdout[:500])
        return json.loads(run.stdout)

    def test_discovery_without_site_packages(self):
        for name in motion_cli.GROUPS:
            with self.subTest(group=name):
                self.assertIn(name, api.tools()["tools"])
                row = self.cli(name, "tools", bare=True)
                for key in ("example", "counterexample", "guide"):
                    self.assertTrue((ROOT / row[key]).is_file())
                self.assertFalse(row["continuous_check"])
                err = self.cli(name, "solve", row["example"], code=2, bare=True)
                self.assertIn("NumPy", err["error"]["message"])

    def test_bad_transport(self):
        for name in motion_cli.GROUPS:
            for raw in (b'{"x":0,"x":1}', b'{"x":NaN}', b'{"x":1e-999}', b'[]', b'\xff'):
                err = self.cli(name, "solve", "-", raw=raw, code=2, bare=True)
                self.assertEqual(err["status"], "ERROR")
                self.assertNotIn("NumPy", err["error"]["message"])
            err = self.cli(name, "solve", "-", "--expect-sha256", "0"*64,
                           raw=b"{}", code=2, bare=True)
            self.assertIn("digest", err["error"]["message"])

    @unittest.skipUnless(find_spec("numpy"), "NumPy unavailable")
    def test_request_pins_and_examples(self):
        for name in motion_cli.GROUPS:
            row = motion_cli.tools(name)
            for key, code in (("example", 0), ("counterexample", 1)):
                with self.subTest(group=name, sample=key):
                    raw = (ROOT / row[key]).read_bytes()
                    digest = sha256(raw).hexdigest()
                    got = self.cli(name, "solve", "-", "--expect-sha256", digest,
                                   raw=raw, code=code)
                    self.assertEqual(got["request_sha256"], digest)
                    canonical = json.dumps(json.loads(raw), sort_keys=True, separators=(",", ":"))
                    self.assertEqual(got["input_sha256"], sha256(canonical.encode()).hexdigest())
                    self.assertEqual(got["status"], "FAIL" if code else "SOLVED")
                    self.assertEqual(got["native_status"], "NOT_RUN")
                    self.assertFalse(got["engineering_release"] or got["safety_release"])
