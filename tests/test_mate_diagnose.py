"""Independent local intent checks. Test inputs are JSON and pure geometry only."""

from copy import deepcopy
import json
from math import hypot, sqrt
from pathlib import Path
from runpy import run_path
import subprocess
import sys
import unittest

from mechrunbook.sw.mate_diagnose import mate_diagnose

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT/"examples"/"sw"/"mates"
INTENTS = SAMPLES/"diagnostics"


def inputs(stem):
    return (json.loads((folder/(stem+".json")).read_bytes()) for folder in (SAMPLES,INTENTS))


def codes(report):
    return {issue["code"] for issue in report["issues"]}


class LocalDiagnostic(unittest.TestCase):
    def test_examples(self):
        for stem, rank in (("rocker",17),("gear",11),("guide",5),("laminated",11)):
            spec, intent = inputs(stem)
            before = deepcopy((spec,intent))
            result = mate_diagnose(spec,intent)
            self.assertEqual(before,(spec,intent))
            self.assertEqual(result["status"],"OK",result)
            self.assertEqual(result["issues"],[])
            self.assertEqual(result["constraint_rank"],rank)
            self.assertEqual(result["expected_dof"],1)
            self.assertEqual(result["instantaneous_dof"],1)
            self.assertEqual(result["input_rank"],1)
            self.assertEqual(result["uncontrolled_dof"],0)
            self.assertEqual([x["id"] for x in result["mate_ranks"]],[x["id"] for x in spec["mates"]])
            self.assertEqual(result["native_status"],"NOT_RUN")
            for flag in ("cad_started","cad_verified","references_verified","motion_verified",
                         "native_direction_verified","client_drag_verified","full_travel_verified",
                         "engineering_release"):
                self.assertIs(result[flag],False)

    def test_rocker_velocity_loop(self):
        spec,intent = inputs("rocker")
        data = mate_diagnose(spec,intent)
        crank,rocker,coupler = data["responses"]
        # B velocity must agree from both adjacent rods. A moves left at 20 mm/s.
        def velocity_from(pivot, omega, velocity, point):
            x,y = [point[j]-pivot[j] for j in range(2)]
            return [velocity[0]-y*omega,velocity[1]+x*omega]
        b = [5+40+20*sqrt(80**2/(80**2+20**2)-.25),5+10+80*sqrt(80**2/(80**2+20**2)-.25)]
        self.assertEqual(crank["gains"],[1])
        self.assertAlmostEqual(coupler["point_gains"][0][0],-20)
        left = velocity_from([5,25],coupler["gains"][0],[-20,0],b)
        right = velocity_from([85,5],rocker["gains"][0],[0,0],b)
        self.assertLess(hypot(*[a-b for a,b in zip(left,right)]),1e-10)

    def test_local_dead_point_is_not_full_travel(self):
        fixture = run_path(str(SAMPLES/"fixture.py"))
        c,s = .625,sqrt(1-.625**2)
        spec = fixture["make"]((c,s))["rocker"]
        _,intent = inputs("rocker")
        coupler = intent["followers"][1]
        coupler.update(point_mm=[5+20*c,5+20*s,10],point_gains=[[-20*s,20*c,0]],gains=[-.25])
        result = mate_diagnose(spec,intent)
        self.assertEqual(codes(result),{"zero_response_at_pose"})
        self.assertEqual(result["instantaneous_dof"],1)
        self.assertEqual(result["stationary_at_pose"],[dict(input="Crank",instance="Rocker")])
        intent["followers"][0]["gains"] = [0]
        ok = mate_diagnose(spec,intent)
        self.assertEqual(ok["status"],"OK")
        self.assertFalse(ok["full_travel_verified"])
        self.assertTrue(ok["stationary_at_pose"])

    def test_wrong_gear_transfer_same_dof(self):
        original,intent = inputs("gear")
        for case, code, rate in (("reverse","wrong_direction",2),("ratio","wrong_ratio",-3)):
            spec = json.loads((INTENTS/"cases"/("gear-"+case+".json")).read_bytes())
            expected = deepcopy(original)
            expected["mates"][-1].update({"reverse":1} if case=="reverse" else {"numerator":3})
            self.assertEqual(spec,expected)
            bad = mate_diagnose(spec,intent)
            self.assertEqual(bad["instantaneous_dof"],1)
            self.assertEqual(bad["input_rank"],1)
            self.assertEqual(bad["status"],"FAIL")
            self.assertEqual(codes(bad),{code})
            self.assertAlmostEqual(bad["responses"][1]["gains"][0],rate)
            self.assertIn("Transmission",bad["issues"][0]["mates"])
            self.assertEqual([x["mate"] for x in bad["incompatible_mates"]],["Transmission"])

    def test_grounded_index_same_dof(self):
        good,intent = inputs("laminated")
        bad = json.loads((INTENTS/"cases"/"laminated-grounded.json").read_bytes())
        good["mates"][-1]["a"]["instance"] = "Base"
        self.assertEqual(bad,good)
        report = mate_diagnose(bad,intent)
        self.assertEqual(report["instantaneous_dof"],1)
        self.assertEqual(report["input_rank"],1)
        self.assertIn("zero_response_at_pose",codes(report))
        self.assertIn("relative_rotation",codes(report))
        self.assertIn("Index",report["issues"][0]["mates"])
        self.assertEqual([x["mate"] for x in report["incompatible_mates"]],["Index"])

    def test_free_spin_and_axial_slip(self):
        for name, expected in (("Index","relative_rotation"),("Doubler_seat","relative_translation")):
            spec,intent = inputs("laminated")
            spec["mates"] = [m for m in spec["mates"] if m["id"] != name]
            result = mate_diagnose(spec,intent)
            self.assertIn(expected,codes(result))
            self.assertIn("uncontrolled_motion",codes(result))
            self.assertEqual(result["instantaneous_dof"],2)
            self.assertEqual(result["uncontrolled_dof"],1)
            self.assertIsNone(result["responses"][1]["gains"])

    def test_redundancy_localized(self):
        spec,intent = inputs("laminated")
        spec["mates"].append(dict(spec["mates"][-1],id="Extra"))
        result = mate_diagnose(spec,intent)
        self.assertEqual(codes(result),{"redundant_or_singular"})
        self.assertEqual(result["issues"][0]["mates"],["Extra"])
        self.assertIn("Index",result["issues"][0]["dependent_on"])

    def test_guide_lost_anti_rotation(self):
        spec,intent = inputs("guide")
        spec["mates"] = spec["mates"][:1]
        result = mate_diagnose(spec,intent)
        self.assertEqual(result["instantaneous_dof"],3)
        self.assertTrue({"unexpected_rotation","unexpected_translation","missing_limit",
                         "underconstrained","uncontrolled_motion"} <= codes(result))

    def test_guide_boundary_free_travel_and_misplaced_stop(self):
        spec,intent = inputs("guide")
        spec["mates"][-1].update(min_mm=20)
        result = mate_diagnose(spec,intent)
        self.assertEqual(codes(result),{"wrong_limit"})
        self.assertEqual(result["instantaneous_dof"],1)
        self.assertEqual(result["limit_boundaries"],[dict(mate="Travel",at="min_mm")])
        spec["mates"].append(dict(spec["mates"][-1],id="LockTravel",kind="distance"))
        for key in ("min_mm","max_mm"):
            del spec["mates"][-1][key]
        result = mate_diagnose(spec,intent)
        self.assertEqual(result["instantaneous_dof"],0)
        self.assertIn("travel_locked_or_repeated",codes(result))
        self.assertIn("input_blocked_or_dependent",codes(result))
        self.assertIn("insufficient_mobility",codes(result))

    def test_disconnected_all_free(self):
        spec,intent = inputs("gear")
        spec["mates"] = []
        result = mate_diagnose(spec,intent)
        self.assertEqual(result["instantaneous_dof"],12)
        self.assertIn("disconnected",codes(result))

    def test_independent_input_channels(self):
        spec,intent = inputs("gear")
        out = intent["followers"].pop()
        del out["gains"]
        intent["inputs"].append(out)
        coupled = mate_diagnose(spec,intent)
        self.assertEqual(coupled["input_rank"],1)
        self.assertIn("input_blocked_or_dependent",codes(coupled))
        spec["mates"].pop()
        independent = mate_diagnose(spec,intent)
        self.assertEqual(independent["input_rank"],2)
        self.assertEqual(independent["status"],"OK")
        self.assertEqual([r["gains"] for r in independent["responses"]],[[1.,0.],[0.,1.]])

    def test_coordinate_frame_invariance(self):
        spec,intent = inputs("rocker")

        def point(v):
            x,y,z = v
            return [z+2200,x-3700,y+4000]

        def direction(v):
            x,y,z = v
            return [z,x,y]

        for item in spec["instances"]:
            item["origin_mm"] = point(item["origin_mm"])
            r = item["rotation"]
            item["rotation"] = sum([direction(r[i:i+3]) for i in (0,3,6)],[])
        for item in intent["inputs"]+intent["followers"]:
            item["point_mm"] = point(item["point_mm"])
            item["axis"] = direction(item["axis"])
            if "point_gains" in item:
                item["point_gains"] = list(map(direction,item["point_gains"]))
        result = mate_diagnose(spec,intent)
        self.assertEqual(result["status"],"OK",result)
        self.assertAlmostEqual(result["responses"][1]["gains"][0],.2003333569472097)

    def test_wrong_axis_and_point_gain(self):
        spec,intent = inputs("rocker")
        intent["inputs"][0]["axis"] = [0,1,0]
        result = mate_diagnose(spec,intent)
        self.assertIn("unexpected_rotation",codes(result))
        self.assertIn("input_blocked_or_dependent",codes(result))
        _,intent = inputs("rocker")
        intent["followers"][1]["point_gains"] = [[20,0,0]]
        self.assertEqual(codes(mate_diagnose(spec,intent)),{"wrong_point_velocity"})

    def test_invalid_intent_rejected(self):
        spec,intent = inputs("gear")
        for patch in (dict(schema=True), dict(other=0),dict(inputs=[]),dict(followers=[]),
                      dict(rigid_pairs=[["Input","Unknown"]]),dict(rigid_pairs=[["Output","Output"]])):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                mate_diagnose(spec,dict(intent,**patch))
        for patch in (dict(axis=[2,0,0]),dict(gains=[True]),dict(gains=[float("nan")]),
                      dict(gains=[1,2]),dict(instance="Input"),dict(kind="lock")):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                mate_diagnose(spec,dict(intent,followers=[dict(intent["followers"][0],**patch)]))

    def test_different_origins_in_a_rigid_group(self):
        folder = SAMPLES/"extra"
        spec = json.loads((folder/"hub.json").read_bytes())
        intent = json.loads((folder/"hub-intent.json").read_bytes())
        report = mate_diagnose(spec,intent)
        self.assertEqual(report["status"],"OK",report)
        for row in report["responses"]:
            self.assertAlmostEqual(row["gains"][0],1)
        spec["mates"].pop()
        bad = mate_diagnose(spec,intent)
        self.assertTrue({"relative_rotation","relative_translation"} <= codes(bad))

    def test_cli(self):
        for case, expected in (("gear.json",0),("cases/gear-reverse.json",1),("invalid",2)):
            source = SAMPLES/case if expected==0 else INTENTS/case
            data = source.read_bytes() if expected!=2 else b'{"schema":1,"schema":1}'
            proc = subprocess.run([sys.executable,"-B","-S","-m","mechrunbook","sw","mate-diagnose","-",
                                   "--intent",INTENTS/"gear.json"],cwd=ROOT,timeout=15,capture_output=True,input=data)
            self.assertEqual(proc.returncode,expected,proc.stdout+proc.stderr)
            self.assertFalse(proc.stderr)
            result = json.loads(proc.stdout)
            self.assertEqual(result["status"],("OK","FAIL","ERROR")[expected])
            self.assertEqual(result["native_status"],"NOT_RUN")
