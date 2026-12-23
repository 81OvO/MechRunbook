"""Closed-loop geometry and independent regression tests. No CAD or solver needed."""
from copy import deepcopy
import json
from math import cos, dist, radians, sin
from pathlib import Path
import unittest

from mechrunbook import api
from mechrunbook.sw.linkage import plan, sample


def request(case):
    source = Path(__file__).resolve().parents[1] / "examples" / "sw" / "linkage"
    return json.loads((source / (case + ".json")).read_text(encoding="utf8"))


def world(body, local):
    x, y, angle = body
    dx, dy = local
    c, s = cos(radians(angle)), sin(radians(angle))
    return [x + c*dx - s*dy, y + s*dx + c*dy]


class LinkageTests(unittest.TestCase):
    def test_complete_revolution_against_existing_numeric_models(self):
        for name, column in (("slider", "reference_mm"), ("rocker", "rocker_deg")):
            data = request(name)
            spec = plan(data)
            job = dict(id=name, mechanism=data["mechanism"], parameters=data["parameters"], steps=360)
            reference = api.solve(dict(schema=1, cases=[job])).curves[name]
            for phase, value in zip(reference["phase_deg"], reference[column], strict=True):
                frame = sample(spec, phase)
                self.assertAlmostEqual(frame["output"], value, places=10)
                if name == "slider":
                    self.assertAlmostEqual(frame["output"], reference["solved_mm"][int(phase)], places=10)
                    self.assertGreater(frame["points_mm"]["B"][0], frame["points_mm"]["A"][0])
                else:
                    self.assertGreater(frame["points_mm"]["B"][1], 0)
                self.assertEqual(frame["bodies"]["Crank"], [0, 0, phase])
                self.assertEqual(frame["bodies"]["Base"], [0, 0, 0])
                self.assertEqual(len(frame["bodies"]), 4)
                for joint in spec["joints"][1:]:
                    first = world(frame["bodies"][joint["first"]], joint["first_mm"])
                    second = world(frame["bodies"][joint["second"]], joint["second_mm"])
                    if joint["kind"] == "revolute":
                        point = frame["points_mm"][joint["name"]]
                        self.assertLess(dist(first, point), 1e-10)
                        self.assertLess(dist(second, point), 1e-10)
                    else:
                        self.assertEqual(first[1], second[1])
                        self.assertEqual(frame["bodies"]["Slider"][2], 0)

    def test_nonuniform_phases_and_revolution_count(self):
        for name in ("slider", "rocker"):
            spec = plan(request(name))
            origin = sample(spec, 12.345)
            for turns in (-3, -1, 0, 1, 7):
                phase = 12.345 + 360 * turns
                frame = sample(spec, phase)
                self.assertEqual(frame["phase_deg"], phase)
                self.assertEqual(frame["bodies"]["Crank"][2], phase)
                self.assertAlmostEqual(frame["output"], origin["output"], places=10)

    def test_near_outer_dead_centre_and_return(self):
        spec = plan(request("slider"))
        self.assertEqual(sample(spec, 0)["output"], 0)
        self.assertGreater(sample(spec, 1e-8)["output"], 0)
        self.assertEqual(sample(spec, 180)["output"], 50)
        self.assertEqual(sample(spec, 360)["output"], 0)

    def test_offline_contract_and_digest(self):
        for name in ("slider", "rocker"):
            data = request(name)
            copy = deepcopy(data)
            s = plan(data)
            self.assertEqual(data, copy)
            self.assertEqual(s["status"], "PLANNED")
            self.assertEqual(s["native_status"], "NOT_RUN")
            self.assertFalse(s["motion_verified"])
            self.assertFalse(s["engineering_release"])
            self.assertEqual(s["mode"], "movable")
            self.assertEqual(s["design_dof"], 1)
            self.assertEqual(s["joints"][0], {"kind": "fixed", "part": "Base", "name": "Ground"})
            self.assertEqual(len(s["joints"]), 5)
            self.assertEqual(s.pop("plan_sha256"), api.digest(s))
            changed = dict(data, length_tol_mm=0.02)
            self.assertNotEqual(plan(changed)["plan_sha256"], api.digest(s))

    def test_equivalent_inputs_have_identical_plans(self):
        data = request("rocker")
        first = plan(data)
        data["parameters"] = dict(ground=[0.1, "m"], crank=[2, "cm"],
                                  rocker=[70000, "um"], coupler=[85, "mm"])
        self.assertEqual(first, plan(data))

    def test_unsupported_constraints(self):
        for field in ("mode", "fixed", "phase_deg", "macro", "steps", "period_s", "joints", "ratio"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                plan(dict(request("slider"), **{field: 1}))
        for field, value in (("name", "Example_snapshot"), ("mechanism", []), ("schema", True),
                             ("angle_tol_deg", 0), ("angle_tol_deg", float("nan")),
                             ("length_tol_mm", -2), ("length_tol_mm", 25)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                plan(dict(request("slider"), **{field: value}))

    def test_singular_non_rotating_or_invalid_parameters(self):
        for case, key, value in (("slider", "rod", [25, "mm"]), ("slider", "bias", [0, "mm"]),
                                 ("slider", "rod", [25.000000001, "mm"]), ("slider", "rod", [24, "mm"]),
                                 ("slider", "crank", [True, "mm"]), ("rocker", "crank", [-4, "cm"]),
                                 ("rocker", "ground", [135, "mm"]), ("rocker", "ground", [136, "mm"]),
                                 ("rocker", "ground", [35, "mm"]), ("rocker", "coupler", [90, "deg"]),
                                 ("rocker", "ground", [10**400, "mm"]), ("slider", "rod", [1e306, "m"])):
            req = request(case)
            req["parameters"][key] = value
            with self.subTest(case=case, key=key, value=value), self.assertRaises(ValueError):
                plan(req)

    def test_changed_design_or_rehashed_constraint_rejected(self):
        spec = plan(request("rocker"))
        spec["joints"][2]["first_mm"][0] = 15
        with self.assertRaises(ValueError):
            sample(spec, 0)
        del spec["plan_sha256"]
        spec["plan_sha256"] = api.digest(spec)
        with self.assertRaises(ValueError):
            sample(spec, 0)
        for phase in (True, "90", float("inf"), float("nan"), 10**400):
            with self.subTest(phase=phase), self.assertRaises(ValueError):
                sample(plan(request("slider")), phase)


if __name__ == "__main__":
    unittest.main()
