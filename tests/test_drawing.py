"""Independent dimension and replay checks on third-angle review sheets."""
from hashlib import sha256
from importlib.util import find_spec
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from mechrunbook.drawing import render, verify


ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT/"examples/drawing/part.json"


class Contract(unittest.TestCase):
    def test_no_kernel_for_discovery(self):
        p = subprocess.run([sys.executable, "-I", "-B", "-S", "-c",
                            "import runpy,sys;sys.path.insert(0,'.');"
                            "sys.argv=['mr','drawing','tools'];runpy.run_module('mechrunbook',run_name='__main__')"],
                           cwd=ROOT, capture_output=True, check=True)
        result = json.loads(p.stdout)
        self.assertEqual(result["tool"], "drawing tools")
        self.assertFalse(result["engineering_release"])

    def test_reject_unknown_keys_and_unprintable_labels(self):
        req = json.loads(INPUT.read_bytes())
        with TemporaryDirectory() as folder:
            for update in (dict(schema=True), dict(number="bad name"), dict(revision=""),
                           dict(notes=["测"*24]), dict(notes=["a"]*6), dict(notes=["one\ntwo"]),
                           dict(title="\x00"), dict(scale=2), dict(solid=None)):
                with self.subTest(update=update), self.assertRaises(ValueError):
                    render(dict(req, **update), Path(folder)/"invalid")
            self.assertFalse(list(Path(folder).iterdir()))


@unittest.skipUnless(find_spec("OCP"), "optional OCCT kernel")
class Drawing(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)/"drawing"
        self.req = json.loads(INPUT.read_bytes())

    def test_lug(self):
        result = render(self.req, self.out)
        self.assertEqual(result["size_mm"], [100, 52, 14])
        data = json.loads((self.out/"result.json").read_bytes())
        self.assertFalse(data["engineering_release"])
        details = data["measured"]
        self.assertEqual(details["views"]["front"]["v_mm"], [0, 14])
        self.assertEqual(details["views"]["right"]["u_mm"], [0, 52])
        self.assertGreater(details["views"]["front"]["hidden"], 0)
        self.assertEqual(details["views"]["iso"]["hidden"], 0)
        self.assertTrue(all(v["visible"] > 0 for v in details["views"].values()))
        bores = [c for c in details["cylinders"] if c["side"] == "internal"]
        self.assertEqual([(c["diameter_mm"], c["axis_endpoints_mm"][0]) for c in bores],
                         [(8, [20, 20, 0]), (16, [80, 20, 0])])
        self.assertEqual(details["cylinders"][-1]["angle_span_deg"], 180)
        self.assertEqual(verify(self.out, expect_sha256=result["manifest_sha256"])["status"], "VERIFIED")

    def test_modified_pitch_and_notes(self):
        self.req["solid"]["parameters"]["pitch"] = 80
        self.req["notes"] = ["<script> x & y </script>"]
        self.assertEqual(render(self.req, self.out)["size_mm"], [120, 52, 14])
        svg = ET.parse(self.out/"drawing.svg")
        self.assertFalse(svg.findall(".//{*}script"))
        content = list(svg.getroot().itertext())
        for label in ["X  120", "Y  52", "Z  14", "REVIEW ONLY", "100 / 20", self.req["notes"][0]]:
            self.assertIn(label, content)

    def test_oblique_cylinder(self):
        self.req["solid"] = dict(schema=1, result="a", features=[
            dict(id="a", op="cylinder", radius=2, axis=[0, 3, 4], origin=[-8, 2, 1], height=20)])
        size = render(self.req, self.out)["size_mm"]
        self.assertLess(math.dist(size, [4, 15.2, 18.4]), 1e-6)
        face = json.loads((self.out/"result.json").read_bytes())["measured"]["cylinders"][0]
        self.assertIsNone(face["axis"])
        self.assertEqual(face["side"], "external")
        self.assertEqual(face["axis_endpoints_mm"], [[-8, 2, 1], [-8, 14, 17]])

    def test_manifest_and_drawing_drift(self):
        render(self.req, self.out)
        with self.assertRaises(FileExistsError):
            render(self.req, self.out)
        with self.assertRaises(ValueError):
            verify(self.out, expect_sha256="0"*64)
        extra = self.out/"stray"
        extra.write_bytes(b"x")
        with self.assertRaises(ValueError):
            verify(self.out)
        extra.unlink()
        path = self.out/"drawing.svg"
        path.write_bytes(path.read_bytes().replace(b"X  100", b"X  999"))
        index = self.out/"manifest.json"
        manifest = json.loads(index.read_bytes())
        manifest["files"]["drawing.svg"] = sha256(path.read_bytes()).hexdigest()
        index.write_text(json.dumps(manifest, sort_keys=True, indent=2)+"\n", newline="\n")
        with self.assertRaisesRegex(ValueError, "drawing.svg"):
            verify(self.out)
