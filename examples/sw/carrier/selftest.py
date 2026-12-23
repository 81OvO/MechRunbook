"""Offline CLI regression tests using only temporary files and the standard library."""

import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET


HERE = Path(__file__).resolve().parent
DEFAULT = json.loads((HERE/"carrier.json").read_text(encoding="utf-8"))
SVG = "{http://www.w3.org/2000/svg}"


class TestCarrier(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root/"input.json"
        self.dest = self.root/"reference"

    def invoke(self, source, good):
        self.source.write_text(source, encoding="utf-8")
        cmd = [sys.executable, "-B", str(HERE/"carrier.py"), str(self.source), str(self.dest)]
        result = subprocess.run(cmd, capture_output=True, timeout=20, cwd=self.root)
        self.assertEqual(result.returncode, 0 if good else 1, result.stderr)
        if good:
            self.assertEqual(json.loads(result.stdout)["status"], "REFERENCE_ONLY")
        else:
            self.assertIn(b"Rejected:", result.stderr)

    def success(self, **changes):
        self.invoke(json.dumps({**DEFAULT, **changes}), True)
        self.assertEqual({p.name for p in self.dest.iterdir()},
                         {"carrier.svg", "carrier.dxf", "holes.csv", "summary.json"})
        summary = json.loads((self.dest/"summary.json").read_text(encoding="utf-8"))
        self.assertFalse(summary["engineering_release"] or summary["solidworks_run"])
        self.assertEqual(summary["projection"], "third_angle")
        return summary

    def test_default(self):
        report = self.success()
        self.assertAlmostEqual(report["theoretical_volume_mm3"], 92576 - 760*math.pi, places=8)
        self.assertAlmostEqual(report["minimum_clearance_mm"], 14/math.sqrt(2)-3)
        self.assertEqual(report["outline_xy_mm"][0], [-57, -45])
        with (self.dest/"holes.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 8)
        actual = [(r["id"][0], *map(float, list(r.values())[1:])) for r in rows]
        expected = [("B", x, 0, 10, 12) for x in (-24, 24)]
        expected += [("M", x, y, 6, 8) for x in (-54, 54) for y in (-34, 34)]
        expected += [("R", 0, y, 16, 8) for y in (-22, 22)]
        self.assertCountEqual(actual, expected)
        svg = ET.parse(self.dest/"carrier.svg").getroot()
        self.assertEqual(len(svg.findall(".//"+SVG+"circle")), 10)
        labels = "".join(svg.itertext())
        for label in ("第三角投影", "材料", "公差", "禁止据此加工", "Ø24", "Ø10", "Ø6", "Ø16", "C8"):
            self.assertIn(label, labels)
        self.assertEqual(len([x for x in svg.iter(SVG+"polygon") if x.get("fill")=="url(#hatch)"]), 3)
        dxf = (self.dest/"carrier.dxf").read_text(encoding="ascii").splitlines()
        pairs = list(zip(dxf[::2],dxf[1::2]))
        self.assertEqual(pairs.count(("0","VERTEX")), 8)
        self.assertEqual(pairs.count(("0","CIRCLE")), 10)
        self.assertEqual(pairs[-1], ("0","EOF"))
        self.assertIn(("70","1"), pairs[pairs.index(("0","POLYLINE")):pairs.index(("0","VERTEX"))])
        for label, count in (("BORE",2),("PAD",2),("MOUNT",4),("RELIEF",2)):
            self.assertEqual(pairs.count(("8",label)), count)

    def test_variable_geometry(self):
        r = self.success(width=160, height=100, thickness=10, pad_rise=6,
                         bearing_pitch=60.001, pad_diameter=30.001, bore_diameter=12.001,
                         mount_pitch_x=132, mount_pitch_y=72, relief_pitch=50, chamfer=10)
        expected = (160*100-200)*10 + math.pi/4 * (
            2*30.001**2*6 - 2*12.001**2*16 - 4*6**2*10 - 2*16**2*10)
        self.assertAlmostEqual(r["theoretical_volume_mm3"], expected, places=8)
        self.assertEqual(r["through_holes"][1]["x_mm"],30.0005)
        dxf = (self.dest/"carrier.dxf").read_text(encoding="ascii")
        self.assertIn("\n40\n6.0005\n", dxf)
        self.assertIn("\n40\n15.0005\n", dxf)

    def test_exact_wall_limit(self):
        r = self.success(bore_diameter=20)
        self.assertEqual(r["minimum_clearance_mm"], 2)

    def test_exact_pitch_limit(self):
        r = self.success(relief_pitch=18)
        self.assertEqual(r["minimum_clearance_mm"], 2)

    def test_bad_geometry(self):
        for changes in (dict(chamfer=45), dict(chamfer=15), dict(min_web=6.9),
                        dict(mount_pitch_x=130), dict(mount_pitch_y=82),
                        dict(relief_pitch=17.999), dict(bearing_pitch=25.999),
                        dict(mount_pitch_x=48, mount_pitch_y=20), dict(relief_pitch=80),
                        dict(bore_diameter=20.001), dict(bore_diameter=25)):
            with self.subTest(**changes):
                self.invoke(json.dumps({**DEFAULT, **changes}), False)
                self.assertFalse(self.dest.exists())

    def test_bad_input(self):
        valid = json.dumps(DEFAULT)
        bad = ["{}", "[0]", "{", valid[:-1]+', "width":130}', " "*16500]
        bad += [json.dumps({**DEFAULT,"width":value})
                for value in (True, "130", None, float("nan"), float("inf"), -1, 0, 10001, 130.0001)]
        bad += [json.dumps({**DEFAULT, "unknown":1})]
        for index, item in enumerate(bad):
            with self.subTest(index=index):
                self.invoke(item, False)
                self.assertFalse(self.dest.exists())

    def test_existing_destination(self):
        self.dest.mkdir()
        marker = self.dest/"carrier.svg"
        marker.write_bytes(b"preserve")
        self.invoke(json.dumps(DEFAULT), False)
        self.assertEqual(marker.read_bytes(), b"preserve")
        self.assertEqual(list(self.dest.iterdir()), [marker])


if __name__ == "__main__":
    unittest.main(verbosity=2)
