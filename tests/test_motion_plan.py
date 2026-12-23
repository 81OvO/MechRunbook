"""Offline tests for the mechanism intent. No CAD, solver or files are generated."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from mechrunbook.api import digest
from mechrunbook.sw.motion_plan import plan


def example(name="rack"):
    path = Path(__file__).resolve().parents[1] / "examples" / "sw" / "motion" / (name + ".json")
    return json.loads(path.read_text(encoding="utf8"))


class MotionPlanTests(unittest.TestCase):
    def test_rotary_is_movable_by_default(self):
        req = example("rotary")
        result = plan(req)
        self.assertEqual(result["mode"], "movable")
        self.assertEqual(result["design_dof"], 1)
        self.assertEqual(result["rates"], {"Shaft": 1, "Wheel": -2})
        self.assertEqual([m["part"] for m in result["mates"] if m["kind"] == "fixed"], ["Base"])
        self.assertIn({"kind": "rigid", "part": "Cam", "parent": "Shaft"}, result["mates"])
        self.assertIn({"kind": "limit_angle", "part": "Shaft", "parent": "Base",
                       "limits_deg": [-40, 40]}, result["mates"])
        self.assertEqual(plan(dict(req, mode="movable")), result)

    def test_rack_is_signed_and_bound_to_world_axis(self):
        p = plan(example())
        self.assertEqual(p["rates"]["Rack"], -1/9)
        self.assertEqual(p["design_dof"], 1)
        self.assertIn({"kind": "prismatic", "part": "Rack", "parent": "Base",
                       "axis": [1, 0, 0]}, p["mates"])
        self.assertIn({"kind": "rack_pinion", "part": "Rack", "parent": "Wheel",
                       "pitch_mm_per_rev": 20}, p["mates"])
        self.assertIn({"kind": "limit_distance", "part": "Rack", "parent": "Base",
                       "limits_mm": [-5, 5]}, p["mates"])
        self.assertIn({"kind": "gear", "part": "Wheel", "parent": "Shaft", "ratio": -2},
                      p["mates"])

    def test_order_independent_kinematics_and_chained_ratios(self):
        req = example()
        req["parts"].extend([
            {"id": "Tab", "kind": "rigid", "parent": "Rack"},
            {"id": "Cover", "kind": "rigid", "parent": "Base"},
            {"id": "Pointer", "kind": "rigid", "parent": "Tab"},
            {"id": "Stage2", "kind": "revolute", "parent": "Wheel", "axis": [0,0,-1],
             "ratio": -0.25},
        ])
        req["parts"].reverse()
        p = plan(req)
        self.assertEqual(p["rates"], {"Shaft": 1, "Wheel": -2, "Stage2": 0.5, "Rack": -1/9})
        self.assertEqual(p["design_dof"], 1)

    def test_asymmetric_range_and_exact_endpoints(self):
        req = example()
        req["travel_deg"] = [-9, 36]
        rack = req["parts"][-1]
        rack["limits_mm"] = [-4, 1]
        self.assertEqual(plan(req)["design_dof"], 1)
        for limits in ([-3.9999999999999996, 1], [-4, 0.9999999999999999], [-1, 4],
                       [1, 1], [1, -1], [], [False, 5], [-4, float("inf")]):
            rack["limits_mm"] = limits
            with self.subTest(limits=limits), self.assertRaises(ValueError):
                plan(req)

    def test_plan_is_self_contained_and_hashed(self):
        req = example()
        saved = deepcopy(req)
        result = plan(req)
        self.assertEqual(req, saved)
        fingerprint = result.pop("plan_sha256")
        self.assertEqual(digest(result), fingerprint)
        req["parts"][0]["axis"][2] = -1
        self.assertEqual(result["parts"], saved["parts"])
        self.assertNotEqual(plan(req)["plan_sha256"], fingerprint)
        for field, value in (("angle_tol_deg", 0.06), ("length_tol_mm", 0.02),
                             ("travel_deg", [-35, 40]), ("name", "AnotherRack")):
            self.assertNotEqual(plan(dict(saved, **{field: value}))["plan_sha256"], fingerprint)

    def test_snapshot_is_a_separate_static_output(self):
        p = plan(example("snapshot"))
        self.assertEqual(p["design_dof"], 0)
        self.assertEqual(len(p["mates"]), 4)
        self.assertTrue(all(m["kind"] == "fixed" for m in p["mates"]))
        for change in ({"mode": "snapshot"}, {"name": "Gearbox_snapshot"},
                       {"mode": "snapshot", "name": "Gearbox2"}, {"mode": "frozen"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan(dict(example(), **change))

    def test_no_plan_promises_native_success(self):
        for name in ("rotary", "rack", "snapshot"):
            result = plan(example(name))
            self.assertEqual(result["status"], "PLANNED")
            self.assertEqual(result["native_status"], "NOT_RUN")
            self.assertFalse(result["motion_verified"])
            self.assertFalse(result["engineering_release"])
            json.dumps(result, allow_nan=False)

    def test_no_locking_or_other_execution_fields(self):
        for field in ("macro", "fixed", "phase_deg", "equation", "lock_rotation", "mates",
                      "path", "motion_verified", "plan_sha256"):
            req = example()
            with self.subTest(top=field), self.assertRaises(ValueError):
                plan(dict(req, **{field: True}))
            req["parts"][0][field] = True
            with self.subTest(component=field), self.assertRaises(ValueError):
                plan(req)

    def test_missing_driver_extra_dof_or_cycles(self):
        for idx, change in ((0, {"kind": "prismatic"}), (0, {"parent": "Wheel"}),
                            (1, {"parent": "Unknown"}), (1, {"parent": "Cam"}),
                            (2, {"parent": "Base"}), (2, {"parent": "Cam"}),
                            (2, {"parent": "Rack"}), (3, {"parent": "Rack"}),
                            (2, {"id": "SHAFT"}), (1, {"id": "BASE"})):
            req = example()
            req["parts"][idx].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan(req)
        req = example()
        req["parts"][2]["parent"] = "Gear"
        req["parts"].append(dict(req["parts"][2], id="Gear", parent="Wheel"))
        with self.assertRaisesRegex(ValueError, "cyclic"):
            plan(req)
        req = example()
        req["parts"].append(dict(req["parts"][0], id="FreeShaft"))
        with self.assertRaises(ValueError):
            plan(req)

    def test_bad_dimensions_or_axes(self):
        for idx, key, value in ((0, "axis", [0,0,0]), (0, "axis", [True,0,0]),
                                (0, "axis", [0,0]), (2, "axis", [0,0,2]),
                                (2, "axis", [0,0,float("nan")]), (3, "axis", [0,0,1]),
                                (2, "ratio", 0), (2, "ratio", "2"), (2, "ratio", 10**400),
                                (2, "ratio", 1e308), (3, "pitch_mm_per_rev", 0),
                                (3, "pitch_mm_per_rev", 1e-12)):
            req = example()
            req["parts"][idx][key] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                plan(req)

    def test_invalid_schema_travel_and_precision(self):
        for key,value in (("schema", True), ("input", "Missing"), ("parts", []),
                          ("travel_deg", [5,10]), ("travel_deg", [0,0]),
                          ("travel_deg", [45,-45]), ("travel_deg", [-1,float("nan")]),
                          ("angle_tol_deg", False), ("angle_tol_deg", 0), ("angle_tol_deg", 20),
                          ("length_tol_mm", -1), ("length_tol_mm", 5)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                plan(dict(example(), **{key: value}))


if __name__ == "__main__":
    unittest.main()
