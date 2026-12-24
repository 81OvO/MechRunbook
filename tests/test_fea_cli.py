"""Exercise the command boundary with third-party packages disabled."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/"examples/fea/cantilever.json"


class BeamCLI(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)/"梁 study"

    def call(self, *args, data=None, code=0):
        result = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "fea", *args],
                                input=data, cwd=ROOT, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, code, (result.stderr[:500], result.stdout[:500]))
        self.assertFalse(result.stderr)
        response = json.loads(result.stdout)
        self.assertIn(response["status"], {0: ("SOLVED", "OK"), 2: ("ERROR",)}[code])
        self.assertEqual(response["tool"], "fea "+args[0])
        return response

    def test_discovery_and_stdin(self):
        info = self.call("tools")
        self.assertEqual(info["native_status"], "NOT_RUN")
        self.assertEqual(ROOT/info["example"], SOURCE)
        self.assertTrue((ROOT/info["method"]).is_file())
        self.assertEqual(self.call("solve", "-", data=SOURCE.read_bytes()), self.call("solve", SOURCE))

    def test_readback_and_shapes(self):
        answer = self.call("solve", SOURCE, "--out", self.out)
        checked = self.call("verify", self.out)
        self.assertTrue(checked["verified"])
        self.assertEqual(answer["summary"], checked["summary"])
        manifest = (self.out/"manifest.json").read_bytes()
        self.assertEqual(answer["manifest_sha256"], sha256(manifest).hexdigest())
        self.assertEqual({f.name for f in self.out.iterdir()}, set(self.call("tools")["files"]))
        for name, digest in json.loads(manifest)["files"].items():
            self.assertEqual(sha256((self.out/name).read_bytes()).hexdigest(), digest)
        for name, count in (("nodes", 17), ("modes", 204), ("convergence", 15)):
            with (self.out/(name+".csv")).open(encoding="utf-8-sig", newline="") as file:
                data = list(csv.DictReader(file))
            self.assertEqual(len(data), count)
            self.assertTrue(all(None not in row for row in data))
        html = Path(answer["html"]).read_text("utf-8")
        self.assertNotIn("<script", html)
        self.assertNotIn("https:", html)
        self.assertIn("9.59545", html)
        charts = re.findall(r"<svg.*?</svg>", html, re.S)
        self.assertEqual(len(charts), 4)
        for chart, count in zip(charts, (2, 1, 3, 3)):
            curves = ElementTree.fromstring(chart).findall("polyline")
            self.assertEqual(len(curves), count)
            self.assertTrue(all(len(line.get("points").split()) == 17 for line in curves))

    def test_verify_every_file(self):
        self.call("solve", SOURCE, "--out", self.out)
        for file in self.out.iterdir():
            original = file.read_bytes()
            file.write_bytes(original + b" ")
            with self.subTest(name=file.name):
                self.assertIn(file.name, self.call("verify", self.out, code=2)["error"]["message"])
            file.write_bytes(original)
        (self.out/"unlisted").write_bytes(b"extra")
        self.call("verify", self.out, code=2)

    def test_missing_and_linked(self):
        self.call("solve", SOURCE, "--out", self.out)
        file = self.out/"nodes.csv"
        (self.out.parent/"linked").hardlink_to(file)
        self.call("verify", self.out, code=2)
        file.unlink()
        self.call("verify", self.out, code=2)

    def test_reject_overwrite(self):
        self.out.mkdir()
        saved = self.out/"results.json"
        saved.write_bytes(b"original")
        self.call("solve", SOURCE, "--out", self.out, code=2)
        self.assertEqual(saved.read_bytes(), b"original")

    def test_bad_json(self):
        for raw in (b'{"schema":1,"schema":1}', b'{"x":NaN}', b'{"x":1e-400}', b"["*1500+b"]"*1500):
            self.call("solve", "-", "--out", self.out, data=raw, code=2)
            self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
