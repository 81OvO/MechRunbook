"""Integration checks for fixed-axis rolling-contact trains."""
from copy import deepcopy
import json
from math import isclose
from pathlib import Path
import unittest

from mechrunbook.sw import mate_compose, mate_train_cycle, mate_cam_cycle, mate_diagnose
from mechrunbook.sw.mate_evidence import _states
from examples.sw.mates.radial_train.build import build


class RadialTrainTests(unittest.TestCase):
    def design(self, **kwargs):
        stock, plan, self.intent = build(**kwargs)
        result = mate_compose(stock, plan, intent=self.intent)
        self.assertEqual(result["status"], "COMPOSED")
        self.assertEqual(result["diagnosis"]["instantaneous_dof"], 1)
        return result["request"]

    def test_fixture_matches_source(self):
        example = Path(__file__).resolve().parents[1]/"examples/sw/mates/radial_train"
        for name, doc in zip(("discover","plan","intent"), build(), strict=True):
            self.assertEqual(json.loads((example/(name+".json")).read_bytes()), doc)

    def test_synchronized_motion(self):
        spec = self.design()
        result = mate_train_cycle(spec, self.intent, "Follower2", samples=720)
        self.assertAlmostEqual(result["input_turns"], 30.)
        self.assertFalse(result["full_assembly_travel_verified"])
        self.assertEqual(len(result["columns"]), 13)
        for k in ("1", "2"):
            single = mate_cam_cycle(spec, self.intent, "Follower"+k, samples=720)
            for row, expected in zip(result["curve"], reversed(single["curve"]), strict=True):
                self.assertAlmostEqual(row["Input_deg"], -30*row["Output_deg"])
                self.assertAlmostEqual(row["Output_deg"], row["Cam"+k+"_deg"])
                for part in ("Slide", "Pin", "Roller"):
                    self.assertAlmostEqual(row[part+k+"_mm"], expected["travel_mm"])
                self.assertEqual(row["Wall_mm"], 0.)
        self.assertLess(result["curve"][1]["Slide1_mm"], 0.)
        self.assertEqual(result["curve"][1]["Slide2_mm"], 0.)
        self.assertAlmostEqual(result["curve"][540]["Slide2_mm"], -3.)

    def test_axis_and_drive_reversals(self):
        for reverse in (0, 1):
            spec = self.design(stations=4, reverse=reverse)
            pos, neg = [mate_train_cycle(spec, self.intent, "Follower1", samples=72, reverse=k)["curve"]
                        for k in (False, True)]
            self.assertAlmostEqual(pos[-1]["Output_deg"], 360 if reverse else -360)
            self.assertAlmostEqual(pos[-1]["Input_deg"], 10800)
            self.assertAlmostEqual(neg[-1]["Input_deg"], -10800)
            for p, q in zip(pos, reversed(neg), strict=True):
                for n in range(1, 5):
                    self.assertAlmostEqual(p[f"Slide{n}_mm"], q[f"Slide{n}_mm"])
        self.assertTrue(isclose(pos[9]["Slide1_mm"], 3.))

    def test_wrong_direction_and_missing_phase(self):
        spec = self.design()
        with self.assertRaises(ValueError):
            mate_train_cycle(spec, self.intent, "CrossDrive")
        for options in (dict(samples=0), dict(reverse=1), dict(samples=True), dict(samples=4097)):
            with self.assertRaises(ValueError):
                mate_train_cycle(spec, self.intent, "Follower1", **options)
        next(s for s in spec["mates"] if s["kind"]=="worm_gear")["reverse"] = 1
        with self.assertRaises(ValueError):
            mate_train_cycle(spec, self.intent, "Follower1")

    def test_limit_crossed_after_assembly(self):
        spec = self.design()
        spec["mates"].append(dict(id="Stop", kind="limit_distance", alignment="aligned",
            a=dict(instance="Bed",surface="plane",point_mm=[0,0,0],direction=[-1,0,0]),
            b=dict(instance="Slide1",surface="plane",point_mm=[0,0,0],direction=[-1,0,0]),
            distance_mm=95, flip=0, min_mm=94, max_mm=105))
        self.assertEqual(mate_diagnose(spec, self.intent)["status"], "OK")
        with self.assertRaisesRegex(ValueError, "travel limit Stop"):
            mate_train_cycle(spec, self.intent, "Follower1")
        spec["mates"][-1]["min_mm"] = 90
        result = mate_train_cycle(spec, self.intent, "Follower1")
        self.assertEqual(result["sampled_limits"], ["Stop"])

    def test_false_rigid_pair_at_dwell(self):
        spec = self.design()
        self.intent["rigid_pairs"].append(["Bed", "Slide2"])
        self.assertEqual(mate_diagnose(spec, self.intent)["status"], "OK")
        with self.assertRaisesRegex(ValueError, "rigid pair"):
            mate_train_cycle(spec, self.intent, "Follower2")

    def test_constraint_receipt_for_wall(self):
        spec = self.design()
        doc = dict(mates=[dict(Id=s["id"]) for s in spec["mates"]], instances=[
            dict(Id=s["id"], Name=s["id"]+"-1", File=s["file"], Fixed=s["id"]=="Bed",
                 Config="Main", Constraint=3 if s["id"] in ("Bed","Wall") else 2,
                 Origin=s["origin_mm"], Rotation=s["rotation"]) for s in spec["instances"]])
        self.assertEqual(len(_states(doc,spec)), 14)
        for key in ("Slide1","Input","Roller2"):
            bad = deepcopy(doc)
            next(row for row in bad["instances"] if row["Id"]==key)["Constraint"] = 3
            with self.assertRaisesRegex(ValueError, "constraint"):
                _states(bad,spec)
        doc["mates"] = doc["mates"][:2]
        with self.assertRaisesRegex(ValueError, "constraint"):
            _states(doc,spec)

