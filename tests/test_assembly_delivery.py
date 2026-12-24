"""Exercise complete assembly bundles with a separate process replay."""
from copy import deepcopy
import csv
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mechrunbook import assembly

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/assembly/drive.json"


def request():
    return json.loads(EXAMPLE.read_bytes())


class Discovery(unittest.TestCase):
    def test_discovery(self):
        p = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "assembly", "tools"],
                           capture_output=True, cwd=ROOT, check=True)
        self.assertFalse(json.loads(p.stdout)["continuous_check"])


@unittest.skipUnless(importlib.util.find_spec("OCP"), "optional OCP")
class Packages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)/"new"

    def test_rebuild(self):
        obj = request()
        old = deepcopy(obj)
        result = assembly.run(obj, out=self.out)
        self.assertEqual(obj, old)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["motion"]["dof"], 1)
        self.assertAlmostEqual(result["motion"]["frames"][-1]["q"]["block"], 18)
        self.assertEqual(len(result["collision"]["pairs"]), 15)
        self.assertIn(b"MANIFOLD_SOLID_BREP", (self.out/"assembly.step").read_bytes())
        with (self.out/"bom.csv").open() as handle:
            bom = list(csv.DictReader(handle))
        self.assertEqual(len(bom), 3)
        self.assertAlmostEqual(sum(float(row["mass_kg_total"]) for row in bom), result["mass_kg"])
        with self.assertRaises(FileExistsError):
            assembly.run(obj, out=self.out)
        check = assembly.verify(self.out, expect_sha256=result["manifest_sha256"])
        self.assertTrue(check.pop("verified"))
        self.assertEqual(check, result)
        p = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "assembly", "verify", str(self.out)],
                           capture_output=True, cwd=ROOT)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(json.loads(p.stdout)["samples"], 5)

    def test_failure_bundle(self):
        obj = request()
        obj["relations"] = []
        result = assembly.run(obj, out=self.out)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["motion"]["dof"], 2)
        self.assertFalse(result["collision"]["evaluated"])
        self.assertFalse((self.out/"assembly.step").exists())
        self.assertEqual(assembly.verify(self.out)["status"], "FAIL")

    def test_bad_request(self):
        for change in ("missing", "extra", "density", "duplicate", "contacts"):
            with self.subTest(change=change), self.assertRaises(ValueError):
                obj = request()
                if change == "missing":
                    del obj["parts"]["Deck"]
                elif change == "extra":
                    obj["parts"]["Extra"] = obj["parts"]["Deck"]
                elif change == "density":
                    obj["parts"]["Wheel"]["density_kg_m3"] = -2
                elif change == "duplicate":
                    obj["nodes"][1]["id"] = "deck"
                else:
                    obj["contacts"] = [["block", "absent"]]
                assembly.run(obj, out=self.out)
            self.assertFalse(self.out.exists())

    def test_digest_and_replacement(self):
        assembly.run(request(), out=self.out)
        with self.assertRaises(ValueError):
            assembly.verify(self.out, expect_sha256="0"*64)
        for name in ["bom.csv", "assembly.step", "result.json", "manifest.json"]:
            file = self.out/name
            raw = file.read_bytes()
            file.write_bytes(raw+b" ")
            with self.assertRaises(ValueError, msg=name):
                assembly.verify(self.out)
            file.write_bytes(raw)

