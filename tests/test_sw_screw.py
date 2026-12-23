"""Signed screw leads in motion planning and in measured rigid poses."""

import json
from pathlib import Path
import unittest

from mechrunbook import sw
from mechrunbook.sw.motion_plan import plan


class ScrewTests(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads((Path(__file__).resolve().parents[1]/"examples/sw/motion/screw.json").read_bytes())
        self.nut = self.spec["parts"][1]

    def test_signed_screw(self):
        for lead in (5, -5):
            self.nut["lead_mm_per_rev"] = lead
            p = plan(self.spec)
            self.assertEqual(p["rates"]["Nut"], lead/360)
            self.assertEqual(p["design_dof"], 1)
            self.assertIn(dict(kind="screw", parent="Spindle", part="Nut", lead_mm_per_rev=lead), p["mates"])
            self.assertIn(dict(kind="prismatic", part="Nut", parent="Frame", axis=[0,0,1]), p["mates"])
            self.assertEqual(p["native_status"], "NOT_RUN")

    def test_reversal_and_stops(self):
        self.spec["parts"].append(dict(kind="revolute", id="Driven", parent="Spindle", ratio=-1.2, axis=[0,0,1]))
        self.nut["parent"] = "Driven"
        self.assertAlmostEqual(plan(self.spec)["rates"]["Nut"]*120, -2)
        self.nut["limits_mm"] = [-1.9999,2]
        with self.assertRaisesRegex(ValueError, "limits"):
            plan(self.spec)

    def test_invalid_axis_lead_and_direction(self):
        for axis in ([1,0,0],[0,0,-1],[0.000001,0,1]):
            self.nut["axis"] = axis
            with self.assertRaises(ValueError):
                plan(self.spec)
        self.nut["axis"] = [0,0,1]
        for lead in (False,0,"1",float("inf"),1e-10):
            self.nut["lead_mm_per_rev"] = lead
            with self.assertRaises(ValueError):
                plan(self.spec)

    def test_real_pose_format_direction_and_rigid_coupling(self):
        p = plan(self.spec)
        identity = [1,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0]
        before = {k: identity[:] for k in ("Frame","Spindle","Nut","Platform")}
        after = {k: row[:] for k,row in before.items()}
        after["Spindle"][:6] = [0,1,0,-1,0,0]
        pair = dict(schema=1,plan_sha256=p["plan_sha256"],pivots_mm={"Spindle":[0,0,0]},
                    before=before,after=after,delta_deg=90)
        for nut,stage,good in [(1.25,1.25,True),(-1.25,-1.25,False),(1.25,0,False),(0,0,False)]:
            after["Nut"][11] = nut/1000
            after["Platform"][11] = stage/1000
            result = sw.motion_pair(self.spec,pair)
            self.assertEqual(result["status"], "UNVERIFIED" if good else "FAIL")
            self.assertFalse(result["motion_verified"])
