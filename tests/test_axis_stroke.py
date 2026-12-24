"""Offline controls for the nominal ServoAxis axial sweep."""
from fractions import Fraction as Q
import json
import math
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPT = Path(__file__).resolve().parents[1]/"examples"/"sw"/"axis"/"stroke.py"
s = runpy.run_path(str(SCRIPT))
body, box, pair, sweep, prism = (s[k] for k in ("body","box","pair","sweep","Prism"))


def nominal():
    solids = {}
    for name, x, z in [
        ("BasePlate",0,-86), ("DriveBearing",0,0), ("EndBearing",0,208),
        ("GuideRail-L",-42,0), ("GuideRail-R",42,0), ("ServoMotor",0,-86),
        ("BallScrew",0,12), ("MotorShaft",0,-86), ("Coupling",0,-24),
        ("BallNut",0,100), ("Slider-L",-42,89), ("Slider-R",42,89), ("Table",0,83)
    ]:
        solids[name] = body(name.split("-")[0], x, z)
    return solids


class AxisStroke(unittest.TestCase):
    def test_stops_derived_from_reconstructed_solids(self):
        solids = {"Table-1":body("Table", 0, 83),
                  "AxisFrame-1/DriveBearing-1":body("DriveBearing", 0, 0),
                  "AxisFrame-1/EndBearing-1":body("EndBearing", 0, 208)}
        check = s["end_clearance"]
        template = json.loads(SCRIPT.with_name("budget.json").read_bytes())
        report = check(solids, [-65,65], template)
        self.assertEqual((report["moving_mm"], report["stops_mm"]), ([83,143], [12,208]))
        self.assertEqual(report["lower"]["nominal_gap_mm"], 6)
        self.assertEqual(report["upper"]["nominal_kind"], "CONTACT")
        self.assertTrue(report["upper"]["violation_proven"])
        self.assertFalse(report["lower"]["violation_proven"])
        self.assertEqual((report["status"],len(report["missing"])), ("FAIL",8))
        zero = dict.fromkeys(template["lower"], 0)
        budget = dict(schema=1, lower=zero, upper=zero)
        self.assertEqual(check(solids, [-65,65], budget)["upper"]["kind"], "CONTACT")
        # Displace the bearing in a synthetic model. Do not shorten the travel.
        solids["AxisFrame-1/EndBearing-1"] = body("EndBearing", 0, 209)
        self.assertEqual(check(solids, [-65,65], budget)["status"], "PASS")
        for key in ("travel_mm", "moving_mm", "stops_mm"):
            with self.assertRaises(ValueError):
                check(solids, [-65,65], dict(budget, **{key:[0,1]}))
        solids["Table-1"] = [box(-55,55,18,28,83,143,1)]
        with self.assertRaises(ValueError):
            check(solids, [-65,65], budget)

    def test_null_budget_cannot_disable_clearance(self):
        proc = subprocess.run([sys.executable, "-B", "-S", str(SCRIPT), ".", "--clearance", "-"],
                              input=b"null", capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("budget", json.loads(proc.stdout)["error"])

    def test_full_range_and_zero_reserve(self):
        result = sweep(nominal(),-65,65)
        self.assertEqual(result["status"],"PASS")
        self.assertEqual(result["counts"],dict(CONTACT=17, PENETRATION=0, SEPARATE=61))
        self.assertEqual((result["pair_count"],result["piece_pairs"]),(78,162))
        contact, = result["isolated_contacts"]
        self.assertEqual(contact["ids"],["EndBearing","Table"])
        self.assertEqual(contact["contact_mm"],[65,65])
        self.assertEqual(result["min_gap_mm"],0)
        self.assertAlmostEqual(result["min_separated_gap_mm"],.1,12)
        table_drive, = [r for r in result["pairs"] if r["ids"] == ["DriveBearing","Table"]]
        self.assertEqual(table_drive["gap_mm"],6)

    def test_overtravel_both_directions(self):
        for lo,hi,bearing in [(-65,66,"EndBearing"),(-72,65,"DriveBearing")]:
            r = sweep(nominal(),lo,hi)
            self.assertEqual(r["status"], "FAIL")
            broken, = [p for p in r["pairs"] if p["kind"]=="PENETRATION"]
            self.assertEqual(broken["ids"],[bearing,"Table"])
            self.assertEqual(broken["axial_overlap_mm"],.5)

    def test_interior_crossing_missed_by_two_stops(self):
        table, = body("Table",0,83)
        rib = box(-2,2,17,20,111,112)
        for end in (-65,65):
            self.assertEqual(pair(table,rib,end,end)["kind"],"SEPARATE")
        for first,second in ((table,rib),(rib,table)):
            event = pair(first,second,-65,65)
            self.assertEqual(event["kind"],"PENETRATION")
            self.assertEqual(event["q_mm"], -1.5)
            self.assertEqual(event["axial_overlap_mm"], 1)

    def test_slot_and_side_wall(self):
        rail, = body("GuideRail",42,0)
        saddle = body("Slider",42,89)
        self.assertEqual([pair(rail,a,-65,65)["kind"] for a in saddle], ["CONTACT"]*3)
        shifted, = body("GuideRail",43,0)
        self.assertEqual(pair(shifted,saddle[2],-65,65)["kind"],"PENETRATION")
        # The outer box includes void space in the central groove.
        self.assertEqual(pair(rail,box(31,53,-26,16,89,137,1),-65,65)["kind"],"PENETRATION")

    def test_round_sections_and_shoulders(self):
        journal, shoulder, core = body("BallScrew",0,12)
        nut, = body("BallNut",0,100)
        drive, = body("DriveBearing",0,0)
        self.assertAlmostEqual(pair(core,nut,-65,65)["gap_mm"],.1,14)
        self.assertEqual(pair(journal,drive,-65,65)["kind"],"CONTACT")
        self.assertEqual(pair(shoulder,drive,-65,65)["kind"],"CONTACT")
        self.assertEqual(pair(shoulder._replace(z0=11),drive,-65,65)["kind"],"PENETRATION")
        self.assertEqual(pair(core,nut._replace(bore=Q(799,100)),-65,65)["kind"],"PENETRATION")
        self.assertEqual(pair(prism(0,1,0,bore=9,radius=10),prism(0,1,0,radius=8),0,0)["gap_mm"],1)

    def test_invariant_relative_position(self):
        a = box(0,1,0,1,0,1,1)
        b = box(0,1,0,1,2,3,1)
        self.assertEqual(pair(a,b,-65,65)["gap_mm"],1)
        self.assertEqual(pair(a,a,-65,65)["kind"],"PENETRATION")
        with self.assertRaises(ValueError):
            pair(a,b,65,-65)

    def test_bevel_and_spatial_distance(self):
        motor, = body("ServoMotor",0,-86)
        # The bevel edge in the first quadrant is x+y=56.
        corner = box(29,31,29,31,-70,-62)
        self.assertAlmostEqual(pair(motor,corner,0,0)["gap_mm"],math.sqrt(2))
        self.assertAlmostEqual(pair(motor,corner._replace(z0=-23,z1=-22),0,0)["gap_mm"],math.sqrt(11))
        self.assertEqual(pair(motor,box(28,30,28,30,-70,-62),0,0)["kind"],"CONTACT")

    def test_volume_and_centroid_for_every_recipe(self):
        ref = s["position"]["GEOMETRY"]
        for name,pieces in nominal().items():
            vol,center = s["properties"](pieces)
            self.assertAlmostEqual(vol,ref[name.split("-")[0]][1],7)
            if name.startswith("Slider"):
                self.assertAlmostEqual(center[1],-3.2,12)
            if name == "BallScrew":
                self.assertAlmostEqual(center[2],12+(64*246*97+80*4*2)/(64*246+80*4),12)

    def test_cli_refuses_unsigned_samples(self):
        with TemporaryDirectory() as temp:
            src = Path(temp)/"lab"
            src.mkdir()
            evidence = src/"results.json"
            evidence.write_text('{"position":{"limits":[-65,65]}}',encoding="utf-8")
            proc = subprocess.run([sys.executable, "-B", "-S", str(SCRIPT), temp],
                                  capture_output=True, timeout=10)
            self.assertEqual(proc.returncode,2)
            self.assertEqual(json.loads(proc.stdout)["status"],"ERROR")
            self.assertEqual(list(src.iterdir()),[evidence])
