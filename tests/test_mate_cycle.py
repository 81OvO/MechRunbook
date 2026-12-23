"""Exercise real composition and analytic travel through the public API."""

from copy import deepcopy
import json
import math
from pathlib import Path
import runpy
import unittest

from mechrunbook.sw import mate_cam_cycle, mate_compose, mate_list, tools


HERE = Path(__file__).resolve().parents[1]/"examples/sw/mates/cam_train"


def inputs():
    return [json.loads((HERE/(s+".json")).read_bytes()) for s in ("discover","plan","intent")]


class CamTrain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc, plan, cls.intent = inputs()
        cls.design = mate_compose(doc,plan,intent=cls.intent)
        cls.request = cls.design["request"]

    def test_discovery(self):
        self.assertIn("mate-cam-cycle",tools()["tools"])
        self.assertIn("cam_follower",tools()["mates"]["kinds"])

    def test_reduction(self):
        self.assertEqual(self.design["status"],"COMPOSED")
        self.assertEqual(len(self.design["bindings"]),25)
        d = self.design["diagnosis"]
        self.assertEqual((d["constraint_rank"],d["instantaneous_dof"]),(65,1))
        gains = {row["instance"]:row["gains"][0] for row in d["responses"]}
        for name,gain in (("First",1),("Counter",-.5),("Second",-.5),("Cam",1/6),("Roller",-2/3)):
            self.assertAlmostEqual(gains[name],gain)

    def test_cycle_contact_and_derivative(self):
        d = mate_cam_cycle(self.request,self.intent,"Follower",samples=720)
        self.assertFalse(d["cad_started"] or d["full_assembly_travel_verified"])
        rows = d["curve"]
        self.assertEqual(len(rows),721)
        self.assertAlmostEqual(d["stroke_mm"],math.sqrt(29**2-16)-math.sqrt(21**2-16))
        self.assertAlmostEqual(rows[0]["slope_mm_per_rad"],-4)
        self.assertAlmostEqual(d["max_pressure_deg"],math.degrees(math.asin(8/25)))
        for i,r in enumerate(rows):
            t = math.radians(r["cam_deg"])
            # Evaluate geometric closure in assembly coordinates independently of the solver.
            dx = (131+r["travel_mm"])-(106-4*math.sin(t))
            dy = 50-(46+4*math.cos(t))
            self.assertAlmostEqual(math.hypot(dx,dy),25,places=9)
            slope = (rows[(i+1)%720]["travel_mm"]-rows[(i-1)%720]["travel_mm"])*180/math.pi
            self.assertAlmostEqual(r["slope_mm_per_rad"],slope,delta=1e-4)
            self.assertLessEqual(r["pressure_deg"],d["max_pressure_deg"]+1e-9)
        self.assertAlmostEqual(rows[0]["travel_mm"],rows[-1]["travel_mm"])

    def test_reversed_guide(self):
        intent = deepcopy(self.intent)
        for m in intent["followers"]:
            if m["kind"]=="translation":
                m.update(axis=[-1,0,0],gains=[2/3])
        result = mate_cam_cycle(self.request,intent,"Follower",samples=23)
        self.assertEqual(result["branch"],-1)
        self.assertAlmostEqual(result["curve"][0]["slope_mm_per_rad"],4)
        self.assertAlmostEqual(result["min_travel_mm"],25-math.sqrt(825))

    def test_reversed_cam_axis(self):
        intent = deepcopy(self.intent)
        m = next(x for x in intent["followers"] if x["instance"]=="Cam")
        m.update(axis=[0,0,-1],gains=[-1/6])
        result = mate_cam_cycle(self.request,intent,"Follower")
        self.assertAlmostEqual(result["curve"][0]["slope_mm_per_rad"],4)
        self.assertAlmostEqual(result["initial_cam_gains"][0],-1/6)

    def test_changed_stage_or_lock(self):
        for ident in ("ReductionA","ReductionB","CamLock"):
            doc,plan,intent = inputs()
            step = next(x for x in plan["mates"] if x["id"]==ident)
            if "reverse" in step:
                step["reverse"] = 1
            else:
                step["kind"] = "concentric"
            result = mate_compose(doc,plan,intent=intent)
            self.assertEqual(result["status"],"FAIL")
            self.assertIsNone(result["request"])

    def test_type_and_bounds(self):
        for n in (True,12.0,-1,11,4097):
            with self.assertRaises(ValueError):
                mate_cam_cycle(self.request,self.intent,"Follower",samples=n)
        for name in ("NotPresent","ReductionA"):
            with self.assertRaises(ValueError):
                mate_cam_cycle(self.request,self.intent,name)
        bad = deepcopy(self.intent)
        bad["followers"][-1]["gains"] = [3]
        with self.assertRaises(ValueError):
            mate_cam_cycle(self.request,bad,"Follower")

    def test_curve_singularity(self):
        # This initial pose has contact. The guide is too far off center for a full turn.
        doc,plan,intent = inputs()
        y = 23
        dx = math.sqrt(25**2-(y-4)**2)
        for obj in doc["instances"]:
            if obj["id"] in ("Slide","Pin","Roller"):
                obj["origin_mm"][1] += y-4
                obj["origin_mm"][0] += dx-25
        next(s for s in plan["mates"] if s["id"]=="GuideY")["distance_mm"] += y-4
        design = mate_compose(doc,plan,intent=intent)
        self.assertEqual(design["status"],"COMPOSED")
        with self.assertRaisesRegex(ValueError,"loses contact"):
            mate_cam_cycle(design["request"],intent,"Follower",samples=13)

    def test_bank_scaling(self):
        train = runpy.run_path(str(HERE/"bank.py"))["train"]
        doc,plan,intent = train(71)
        result = mate_compose(doc,plan,intent=intent)
        d = result["diagnosis"]
        self.assertEqual(result["status"],"COMPOSED")
        self.assertEqual(len(d["responses"]),142)
        self.assertEqual(d["constraint_rank"],851)
        self.assertEqual(len(result["bindings"]),354)
        self.assertAlmostEqual(d["responses"][-1]["gains"][0],1)
        self.assertEqual(len(mate_list(result["request"])["instances"]),143)
        for n in (1,96,2.0):
            with self.assertRaises(ValueError):
                train(n)


if __name__=="__main__":
    unittest.main()
