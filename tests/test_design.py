"""Cross-check a composed review package against analytic and nested evidence."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import pi
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import design


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/"examples/design/review.json"


def read(path):
    return json.loads(path.read_bytes())


def cli(*args, code=0):
    process = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "design", *args],
                             cwd=ROOT, capture_output=True, timeout=90)
    if process.returncode != code:
        raise AssertionError((process.returncode, process.stdout[:1000], process.stderr[:1000]))
    return json.loads(process.stdout)


class Discovery(unittest.TestCase):
    def test_design_tools(self):
        self.assertEqual(cli("tools")["status"], "OK")


@unittest.skipUnless(find_spec("OCP"), "optional OCCT kernel")
class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)/"review"
        self.request = read(SOURCE)

    def test_exact_mass_kinematics_and_shared_part_recipes(self):
        original = deepcopy(self.request)
        result = design.run(self.request, out=self.folder)
        self.assertEqual(self.request, original)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["issues"], [])
        self.assertEqual((result["part_count"], result["instance_count"]), (3, 3))
        self.assertEqual((result["dof"], result["samples"]), (1, 5))
        mass = ((80*24*6 + 12*12*7)*2700 + 5**2*pi*7*7800)*1e-9
        self.assertAlmostEqual(result["mass_kg"], mass, places=11)
        self.assertEqual(sha256((self.folder/"manifest.json").read_bytes()).hexdigest(), result["manifest_sha256"])
        calculation = read(self.folder/"calculation/results.json")
        self.assertEqual(calculation["nodes"]["stock"]["selected"]["id"], "Standard")
        self.assertEqual(calculation["checks"]["end_margin"]["margin"], 1)
        assembly = read(self.folder/"assembly/input.json")
        self.assertEqual(assembly["parts"]["Deck"]["solid"]["parameters"]["L"], 80)
        self.assertEqual(assembly["relations"][0]["terms"]["wheel"], -.1)
        motion = read(self.folder/"assembly/result.json")["motion"]
        self.assertEqual([f["q"]["block"] for f in motion["frames"]], [0, 4.5, 9, 13.5, 18])
        for name, spec in assembly["parts"].items():
            folder = self.folder/"parts"/name
            sheet = self.folder/"drawings"/name
            self.assertEqual(read(folder/"input.json"), spec["solid"])
            self.assertEqual(read(sheet/"input.json")["solid"], spec["solid"])
            self.assertIn(b"ISO-10303-21", (folder/"model.step").read_bytes())
            self.assertIn(b"<svg", (sheet/"drawing.svg").read_bytes())
        self.assertTrue(design.verify(self.folder, expect_sha256=result["manifest_sha256"])["verified"])

    def test_changed_input_propagates_to_selection_solid_and_motion(self):
        self.request["calculation"]["inputs"]["start_mm"] = 13
        result = design.run(self.request, out=self.folder)
        self.assertEqual(result["status"], "PASS")
        deck = read(self.folder/"parts/Deck/result.json")
        frame = read(self.folder/"assembly/result.json")["motion"]["frames"][-1]
        self.assertAlmostEqual(deck["volume_mm3"], 100*24*6)
        self.assertEqual(frame["poses"]["block"][0], [31, 0, 6])

    def test_course_scrubs_optional_quotes_before_storage_and_ranking(self):
        before = design.run(self.request)
        choices = self.request["calculation"]["nodes"]["stock"]["args"]["candidates"]
        for row, amount in zip(choices, [5, 1000, 1]):
            row["quote"] = dict(amount=amount, currency="USD", source="REMOVED_QUOTE_TOKEN")
        result = design.run(self.request, out=self.folder)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["mass_kg"], before["mass_kg"])
        for path in self.folder.rglob("*"):
            if path.is_file():
                content = path.read_bytes()
                self.assertNotIn(b"REMOVED_QUOTE_TOKEN", content)
                self.assertNotIn(b'"quote"', content)
        self.assertTrue(design.verify(self.folder)["verified"])

    def test_failed_check_preserves_assembly_and_failure(self):
        self.request["calculation"]["checks"]["additional"] = {
            "actual": "$section.length_mm", "cmp": "<=", "limit": 79, "unit": "mm"}
        result = design.run(self.request, out=self.folder)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(result["issues"])
        self.assertEqual(read(self.folder/"calculation/results.json")["checks"]["additional"]["margin"], -1)
        self.assertEqual(read(self.folder/"assembly/result.json")["status"], "PASS")
        self.assertEqual(design.verify(self.folder)["status"], "FAIL")

    def test_failed_motion_remains_a_failed_delivery(self):
        self.request["assembly"]["nodes"][2]["joint"]["limits"][1] = 17
        result = design.run(self.request, out=self.folder)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(result["issues"])
        assembly = read(self.folder/"assembly/result.json")
        self.assertIn("LIMIT", [item["code"] for item in assembly["issues"]])
        self.assertEqual(assembly["motion"]["frames"][-1]["q"]["block"], 18)
        self.assertEqual(design.verify(self.folder)["status"], "FAIL")

    def test_unbound_reference(self):
        self.request["assembly"]["parts"]["Deck"]["solid"]["parameters"]["L"] = "$section.missing"
        with self.assertRaises(ValueError):
            design.run(self.request, out=self.folder)
        self.assertFalse(self.folder.exists())

    def test_sheet_contract(self):
        sheets = self.request["sheets"]
        for altered in [{k: v for k, v in sheets.items() if k != "Deck"}, dict(sheets, Spare=sheets["Deck"]),
                        dict(sheets, Deck=dict(sheets["Deck"], solid={}))]:
            with self.subTest(keys=list(altered)), self.assertRaises(ValueError):
                design.run(dict(self.request, sheets=altered), out=self.folder)
            self.assertFalse(self.folder.exists())

    def test_altered_files_and_independent_pin(self):
        design.run(self.request, out=self.folder)
        with self.assertRaises((FileExistsError, ValueError)):
            design.run(self.request, out=self.folder)
        with self.assertRaises(ValueError):
            design.verify(self.folder, expect_sha256="0"*64)
        extra = self.folder/"drawings/Wheel/extra.txt"
        extra.write_text("unexpected material")
        with self.assertRaises(ValueError):
            design.verify(self.folder)
        extra.unlink()
        (self.folder/"parts/Wheel/model.step").write_bytes((self.folder/"parts/Block/model.step").read_bytes())
        with self.assertRaises(ValueError):
            design.verify(self.folder)

    def test_cli_build_and_pinned_replay(self):
        result = cli("run", SOURCE, "--out", self.folder)
        self.assertEqual(result["status"], "PASS")
        verified = cli("verify", self.folder, "--expect-sha256", result["manifest_sha256"])
        self.assertTrue(verified["verified"])
        self.assertEqual(verified["status"], "PASS")
        self.assertEqual(cli("verify", self.folder, "--expect-sha256", "0"*64, code=2)["status"], "ERROR")
