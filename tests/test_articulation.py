"""Offline spatial joint evidence and synthetic failure injections."""
from copy import deepcopy
from hashlib import sha256
import json
from math import radians, sin, sqrt
from pathlib import Path
import runpy
import subprocess
import sys
import unittest

from mechrunbook.articulation import review


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT/"examples/articulation"
EXAMPLE = DEMO/"indexer.json"
generator = runpy.run_path(str(DEMO/"indexer.py"))
build = generator["build"]
transforms = generator["transforms"]


def sample():
    return json.loads(EXAMPLE.read_bytes())


class Articulation(unittest.TestCase):
    def test_indexer(self):
        s = sample()
        r = review(s)
        self.assertEqual(s, sample())
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["host_status"], "NOT_RUN")
        self.assertEqual(r["native_status"], "NOT_RUN")
        self.assertFalse(r["engineering_release"] or r["manual_drag_verified"] or r["safety_release"])
        self.assertEqual([r[k] for k in ("rank", "nominal_dof", "constraint_rank", "mates")], [2, 2, 10, 6])
        self.assertEqual([r[k] for k in ("trials", "samples", "limits", "drag_steps", "rejected_steps")],
                         [4, 35, 12, 20, 4])
        self.assertAlmostEqual(r["min_hard_reserve_deg"], 1.5)
        self.assertLess(r["max_center_closure_mm"], 1e-7)
        self.assertLess(r["max_axis_unit_vector_error"], 1e-8)
        self.assertLess(r["max_chord_residual_mm"], 1e-7)
        pan, tip = r["joints"]
        self.assertEqual(pan["travel_deg"], 240)
        self.assertAlmostEqual(pan["peak_deg"], -10)
        self.assertAlmostEqual(tip["peak_deg"], 175)
        self.assertAlmostEqual(pan["minimum_mm"], sqrt(1.7**2+22**2+17**2-22*17))
        self.assertAlmostEqual(pan["peak_mm"], sqrt(1.7**2+39**2))
        self.assertAlmostEqual(tip["flank_area_mm2"], 13.8)
        self.assertAlmostEqual(tip["working_gaps_mm"][1], 11*sin(radians(1.5)))
        self.assertAlmostEqual(r["trial_summary"][1]["max_other_axis_change_deg"], 182/18)
        for trial, angle in zip(r["trial_summary"], [-130, 110, 130, 220]):
            for key in ("touch_deg", "last_held_deg", "release_deg", "rebuilt_deg"):
                self.assertAlmostEqual(trial[key], angle)
            self.assertEqual(len(trial["measured_overpush_deg"]), 2)
            for actual in trial["measured_overpush_deg"]:
                self.assertAlmostEqual(actual, angle)

    def test_generator_and_faults(self):
        self.assertEqual(review(build())["status"], "PASS")
        for fault, code in (("phantom", "motion.rank"), ("overshoot", "motion.limit"),
                            ("locked", "assembly.mate")):
            with self.subTest(fault=fault):
                self.failed(build(fault), code)
        one = review(build("one-sided"))
        self.assertEqual(one["rank"], 2)
        self.assertEqual(one["status"], "UNVERIFIED")
        self.assertIn("trial.directions", one["unresolved"])

    def failed(self, s, code):
        report = review(s)
        self.assertEqual(report["functional_status"], "FAIL")
        self.assertIn(code, report["failed"])

    def test_topology(self):
        s = sample()
        stage = s["stages"][0]
        stage["fixed"] = dict.fromkeys(s["links"], True)
        self.failed(s, "assembly.ground")
        self.assertIsNone(review(s)["nominal_dof"])
        for mode in ("missing", "duplicate", "stale", "extra", "unhealthy", "nonadjacent"):
            with self.subTest(mode=mode):
                s = sample()
                mates = s["stages"][1]["mates"]
                if mode == "missing":
                    del mates[2]
                elif mode == "duplicate":
                    mates[0]["id"] = mates[1]["id"]
                elif mode == "stale":
                    mates[1]["id"] = "replacement"
                elif mode == "extra":
                    mates.append(dict(mates[0], id="angle", kind="parallel"))
                elif mode == "unhealthy":
                    mates[0]["healthy"] = False
                else:
                    mates[2]["refs"] = ["Bed", "Nest"]
                self.assertEqual(review(s)["functional_status"], "FAIL")

    def test_motion_is_relative_to_moving_parent(self):
        for change, code in [("base", "motion.fixed"), ("reflection", "motion.rigid"),
                             ("tilt", "motion.axis"), ("shift", "motion.pivot"),
                             ("upstream", "motion.fixed"), ("lag", "trial.followers")]:
            with self.subTest(change=change):
                s = sample()
                trial = s["trials"][1]["samples"]
                pose = trial[2]["poses"]
                if change == "base":
                    pose["Bed"][9] = .2
                if change == "reflection":
                    pose["Yoke"][8] = -1
                if change == "tilt":
                    pose["Yoke"] = transforms(s["joints"], [-72, 195])["Nest"]
                if change == "shift":
                    pose["Yoke"][11] += .1
                if change == "upstream":
                    s["trials"][-1]["samples"][1]["poses"] = transforms(s["joints"], [-71, 190])
                if change == "lag":
                    for x in trial:
                        x["poses"]["Nest"] = trial[0]["poses"]["Nest"]
                self.failed(s, code)

    def test_drift_and_rejections(self):
        s = sample()
        trial = s["trials"][0]
        trial["replies"][2] = False
        self.failed(s, "trial.rejection")
        s = sample()
        s["trials"][0]["samples"][1]["command_deg"] = -92
        self.failed(s, "trial.tracking")
        s = sample()
        end = s["trials"][1]["samples"][-1]
        end["poses"] = transforms(s["joints"], [110, 190])
        self.failed(s, "trial.retention")
        s = sample()
        s["trials"][1]["samples"][-3]["command_deg"] = 110.5
        self.failed(s, "trial.sequence")
        s = sample()
        s["trials"][0]["samples"].pop()
        self.assertIn("trial.phases", review(s)["unresolved"])
        s = sample()
        s["trials"].append(deepcopy(s["trials"][1]))
        self.failed(s, "trial.duplicate")

    def test_sector_geometry(self):
        for change, code in [("fit", "stop.fit"), ("wrong_angle", "stop.angle"),
                             ("lost_wall", "stop.slot_walls"), ("pin", "stop.pin"),
                             ("offset", "stop.anchor_phase"), ("contact", "stop.face"),
                             ("volume", "stop.section"), ("chord", "stop.section")]:
            with self.subTest(change=change):
                s = sample()
                stop = s["joints"][0]["stop"]
                if change == "fit":
                    stop["key_mm"][1] = 18
                if change == "wrong_angle":
                    stop["key_deg"][1] = 7
                if change == "lost_wall":
                    stop["vertices_mm"][0].pop(0)
                if change == "pin":
                    stop["vertices_mm"][1].append(stop["pins_mm"][1])
                if change == "offset":
                    stop["pins_mm"][1] = stop["vertices_mm"][1][0]
                if change == "contact":
                    stop["sections"][4]["contact_mm2"] = 0
                if change == "volume":
                    stop["sections"][2]["overlap_mm3"] = 0
                if change == "chord":
                    stop["sections"][0]["chord_mm"] += .1
                self.failed(s, code)
        s = sample()
        s["joints"][0]["stop"]["sections"].pop()
        self.assertIn("stop.coverage", review(s)["unresolved"])
        s = sample()
        s["joints"][0]["stop"] = None
        self.assertEqual(review(s)["status"], "UNVERIFIED")

    def test_limit_distance_bounds(self):
        for key, bad, code in [("min_mm", 19., "limit.endpoints"), ("max_mm", 39., "limit.travel"),
                               ("distance_mm", 22., "limit.readback"), ("advanced", False, "limit.binding")]:
            s = sample()
            s["stages"][-1]["limits"][0][key] = bad
            self.failed(s, code)
        s = sample()
        s["trials"][0]["limit"]["id"] = "Tip_limit_distance"
        self.failed(s, "limit.binding")
        s = sample()
        s["added_limits"].pop()
        self.assertIn("limit.coverage", review(s)["unresolved"])

    def test_independent_host_result(self):
        s = sample()
        s["basis"] = "api"
        self.assertEqual(review(s)["status"], "UNVERIFIED")
        s["host"] = dict(exit_code=0, worker_exit_code=0, documents_closed=True,
                         events=[], open_errors=[0], open_warnings=[32], rebuilds=1, rebuild_failed=False)
        self.assertEqual(review(s)["host_status"], "PASS")
        for key, value in (("exit_code", 15), ("events", [41]), ("documents_closed", False),
                           ("rebuild_failed", True), ("worker_exit_code", 2), ("open_errors", [1])):
            host = dict(s["host"], **{key: value})
            r = review(dict(s, host=host))
            self.assertEqual((r["status"], r["functional_status"], r["host_status"]), ("ERROR", "PASS", "ERROR"))
        s["host"]["rebuilds"] = 0
        self.assertEqual(review(s)["status"], "UNVERIFIED")

    def test_input_domain(self):
        for bad in (True, "0", float("inf"), float("nan"), 10**400):
            s = sample()
            s["trials"][1]["samples"][1]["poses"]["Bed"][0] = bad
            with self.assertRaises(ValueError):
                review(s)
        s = sample()
        for bad in (None, [], dict(s, schema=True), dict(s, rank=2), dict(s, links=["Bed"]*3)):
            with self.assertRaises(ValueError):
                review(bad)
        s["joints"][0]["radial"] = s["joints"][0]["axis"]
        with self.assertRaises(ValueError):
            review(s)

    def test_cli(self):
        for case, expected in (("none", 0), ("phantom", 1), ("one-sided", 3)):
            data = json.dumps(build(case)).encode()
            cmd = [sys.executable, "-B", "-S", "-m", "mechrunbook", "articulation", "review",
                   "-", "--expect-sha256", sha256(data).hexdigest()]
            p = subprocess.run(cmd, input=data, cwd=ROOT, capture_output=True)
            self.assertEqual(p.returncode, expected, p.stdout[:240])
            self.assertEqual(json.loads(p.stdout)["functional_status"], review(build(case))["functional_status"])
