"""Transport and discovery in a Python installation without site packages."""
import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import unittest
from mechrunbook import api


class EvidenceCLI(unittest.TestCase):
    def run_cli(self, *args, data=None, code=0):
        p = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", *args],
                           cwd=Path(__file__).parents[1], input=data, capture_output=True, timeout=45)
        self.assertEqual((p.returncode, p.stderr), (code, b""), p.stdout[:500])
        return json.loads(p.stdout)

    def test_discovery(self):
        for group in ("articulation", "reopen", "structural", "sweep"):
            self.assertIn(group, api.tools()["tools"])
            row = self.run_cli(group, "tools")
            example = Path(__file__).parents[1]/row["example"]
            self.assertTrue((Path(__file__).parents[1]/row["guide"]).is_file())
            raw = example.read_bytes()
            digest = sha256(raw).hexdigest()
            r = self.run_cli(group, "review", "-", "--expect-sha256", digest, data=raw)
            self.assertEqual(r["request_sha256"], digest)
            self.assertEqual(r["status"], "PASS")
            self.assertFalse(r["engineering_release"])
            self.assertFalse(r["safety_release"])

    def test_reordered_records(self):
        from mechrunbook.structural import review
        d = json.loads((Path(__file__).parents[1]/"examples/structural/press.json").read_bytes())
        d["plan"].update(revision="updated", solver="new", boundary="stiffer")
        a = review(d)
        b = review(json.loads(json.dumps(d, sort_keys=True)))
        self.assertEqual(a["status"], "UNVERIFIED")
        self.assertEqual(a, b)

    def test_malformed(self):
        for raw in (b'{"q":1,"q":2}', b'{"x":1e999}', b'{"q":NaN}', b'[]', b'{}'):
            self.assertEqual(self.run_cli("sweep","review","-",data=raw,code=2)["status"],"ERROR")
        row = self.run_cli("reopen","review","examples/reopen/fixture.json",
                           "--expect-sha256", "0"*64, code=2)
        self.assertIn("digest",row["error"]["message"])
