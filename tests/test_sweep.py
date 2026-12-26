import json
from math import cos, radians, sin
from pathlib import Path
import unittest
from copy import deepcopy
from mechrunbook.sweep import review


def case(k):
    return json.loads((Path(__file__).parents[1]/"examples"/"sweep"/(k+".json")).read_bytes())


def simple():
    return dict(mode="path", bodies=[dict(id="end", center_mm=[10, 0, 0], frame=1,
                size_mm=[1, 1, 1], kind="box")], stations=[dict(id="pole", center_mm=[10, 0, 0],
                size_mm=[1, 1, 1], kind="box")], joints=[dict(limits_deg=[-170, 170], axis=[0,0,1],
                offset_mm=[0,0,0])], scope=["station"], path_deg=[[-165],[165]],
                states=["none"], clearance_mm=0, budget=2000)


class Sweep(unittest.TestCase):
    def test_retain_initial_failure(self):
        self.assertEqual(review(case("high_stop"))["status"], "FAIL")

    def test_transfer(self):
        x = case("transfer")
        original = deepcopy(x)
        r = review(x)
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["verified_segments"], 2)
        self.assertEqual(x, original)

    def test_between_samples(self):
        x = case("collision")
        for q in [-90, 0, 90]:
            self.assertEqual(review(dict(x, path_deg=[[q,0]]*2))["status"], "PASS")
        r = review(x)
        self.assertEqual(r["status"], "FAIL")
        self.assertIn("carton", r["witness"]["pair"])
        self.assertTrue(0 < r["fraction"] < .25)
        self.assertEqual(review(dict(x, path_deg=[x["path_deg"][0], r["prefix_deg"]]))["status"], "PASS")

    def test_signed_large_angle(self):
        d = simple()
        for sign in (1, -1):
            d["path_deg"] = [[sign*165], [-sign*165]]
            r = review(d)
            self.assertEqual(r["status"], "FAIL")
            self.assertLess(r["fraction"], .5)
            self.assertGreater(r["fraction"], .45)

    def test_prevent_unknown_or_incomplete(self):
        d = case("transfer")
        for k in ("payload", "states", "floor_mm", "joints"):
            x = deepcopy(d)
            del x[k]
            with self.assertRaises(ValueError):
                review(x)
        d["states"] = ["none"]
        with self.assertRaises(ValueError):
            review(d)

    def test_wrong_faces(self):
        d = simple()
        d.update(path_deg=[[0],[0]], seats=[dict(pair=["pole", "end"], faces=["-z", "+z"], state="none")])
        self.assertEqual(review(d)["status"], "FAIL")
        d["stations"][0]["center_mm"][2] = 1
        self.assertEqual(review(d)["status"], "PASS")
        d["seats"][0]["faces"].reverse()
        self.assertEqual(review(d)["status"], "UNVERIFIED")

    def test_handoff(self):
        d = case("transfer")
        d["path_deg"].append(d["path_deg"][-1])
        d["states"].append("shelf")
        d["payload"]["docks"]["shelf"] = [14, 10, 0]
        self.assertEqual(review(d)["reason"], "discontinuous_payload")

    def test_limit(self):
        d = simple()
        d["path_deg"] = [[-60], [-220]]
        r = review(d)
        self.assertEqual((r["reason"], r["fraction"]), ("limit", 110/160))
        d["path_deg"].reverse()
        self.assertEqual(review(d)["reason"], "initial_limit")

    def test_proxy_and_budget(self):
        d = simple()
        d["stations"][0]["kind"] = "envelope"
        self.assertEqual(review(d)["status"], "UNVERIFIED")
        d["budget"] = 1
        self.assertEqual(review(d)["reason"], "budget")

    def test_domain(self):
        d = case("domain")
        self.assertEqual(review(d)["status"], "PASS")
        d["bodies"][2]["center_mm"] = [0,0,0]
        d["bodies"][2]["size_mm"] = [40,40,40]
        self.assertEqual(review(d)["status"], "FAIL")

    def test_arbitrary_axis(self):
        d = simple()
        d["joints"][0]["axis"] = [0, .6, .8]
        t = radians(-46)
        d["stations"][0]["center_mm"] = [10*cos(t), 8*sin(t), -6*sin(t)]
        d["path_deg"] = [[-92],[92]]
        self.assertEqual(review(d)["status"], "FAIL")

    def test_insertion(self):
        self.assertEqual(review(case("install"))["status"], "PASS")
        d = case("blocked")
        r = review(d)
        self.assertEqual((r["status"], r["final_status"]), ("FAIL", "PASS"))
        self.assertAlmostEqual(r["approach_findings"][0]["overlap_interval"][0], 41/120, places=7)
        d["steps"][0]["group"].pop()
        with self.assertRaises(ValueError):
            review(d)

    def test_malformed(self):
        for bad in (False, float("nan"), -1, "ignored"):
            with self.assertRaises(ValueError):
                review(dict(simple(), clearance_mm=bad))
