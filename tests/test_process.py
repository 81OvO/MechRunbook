"""Numerical checks and adversarial changes to shop conditions, geometry and evidence."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import process
from mechrunbook.machine.graph import digest


ROOT=Path(__file__).resolve().parents[1]
CASES=ROOT/"examples/process"


def case(name):
    return json.loads((CASES/(name+".json")).read_bytes())


def reasons(report):
    return {row["reason"] for row in report["issues"]}


def command(*args,code=0,no_packages=False):
    opts=["-S"] if no_packages else []
    env=os.environ.copy()
    if no_packages:
        env.pop("PYTHONPATH",None)
    job=subprocess.run([sys.executable,"-B",*opts,"-m","mechrunbook",*args],
                       cwd=ROOT,env=env,capture_output=True,timeout=120)
    if job.returncode!=code:
        raise AssertionError((job.returncode,job.stdout[:1500],job.stderr[:500]))
    return json.loads(job.stdout)


class Discover(unittest.TestCase):
    def test_normal_discovery_without_kernel(self):
        names=command("tools",no_packages=True)
        self.assertIn("process",names["tools"])
        info=command("process","tools",no_packages=True)
        self.assertEqual(info["status"],"OK")
        self.assertIn("removal",info["operations"])
        for path in [info["guide"],*info["examples"]]:
            self.assertTrue((ROOT/path).is_file())

    def test_no_kernel_is_an_error(self):
        report=command("process","review",CASES/"revised.json",no_packages=True,code=2)
        self.assertEqual(report["tool"],"process review")
        self.assertEqual(report["status"],"ERROR")


@unittest.skipUnless(find_spec("OCP"),"requires the solid kernel")
class Route(unittest.TestCase):
    def setUp(self):
        self.data=case("revised")
        self.profile=self.data["profile"]
        self.choices=self.data["choices"]
        self.model=self.data["model"]
        self.req=self.data["requirements"]
        self.steps={row["id"]:row for row in self.req["operations"]}

    def review(self,status=None):
        report=process.review(self.data)
        if status is not None:
            self.assertEqual(report["status"],status,report["issues"])
        return report

    def select_steps(self,*names):
        self.req["operations"]=[self.steps[k] for k in names]
        for row in self.req["operations"]:
            row["after"]=[k for k in row["after"] if k in names]
        for key in list(self.choices):
            if key not in names:
                self.choices.pop(key)

    def pin(self):
        self.data["model_sha256"]=digest(self.model)

    def test_fixed_requirements_and_no_release(self):
        original=deepcopy(self.data)
        good=self.review("PASS")
        self.assertEqual(self.data,original)
        bad=process.review(case("blocked"))
        self.assertEqual(bad["status"],"FAIL")
        self.assertEqual(good["model_sha256"],bad["model_sha256"])
        self.assertEqual(good["requirements_sha256"],bad["requirements_sha256"])
        self.assertNotEqual(good["choices_sha256"],bad["choices_sha256"])
        self.assertEqual(good["factory_status"],"UNVERIFIED")
        self.assertEqual(good["native_status"],"NOT_RUN")
        self.assertFalse(any(good[k+"_release"] for k in ("manufacturing","engineering","safety")))

    def test_actual_fixture_walls_and_bore(self):
        result=self.review("PASS")["operations"]
        self.assertEqual(result["locate"]["rank"],6)
        self.assertEqual(result["locate"]["datum_contacts"],{"X-":1,"Y-":2,"Z-":3})
        ray=result["web"]["rays"][0]
        self.assertEqual(ray["intervals_mm"],[[0,14],[26,60]])
        self.assertEqual(ray["minimum_mm"],14)
        self.assertFalse(result["web"]["global_minimum_proven"])
        self.assertAlmostEqual(result["drill"]["depth_ratio"],14/12)
        self.assertAlmostEqual(result["drill"]["travel_mm"],24.5)
        self.assertAlmostEqual(result["probe"]["measurements"][0]["distance_mm"],1)

    def test_actual_blockage_of_cutter_gauge_and_repair_tool(self):
        bad=process.review(case("blocked"))["operations"]
        for key,member in (("drill","holder"),("probe","holder"),("adjust","tool")):
            self.assertEqual(bad[key]["status"],"FAIL")
            hit=next(r for r in bad[key]["measurements"] if r["member"]==member and r["obstacle"]=="guard")
            self.assertGreater(hit["overlap_mm3"],0)
            self.assertAlmostEqual(hit["distance_mm"],0)
        self.assertIn("locator_off_face",reasons(bad["locate"]))
        self.assertIn("flute_depth",reasons(bad["drill"]))
        self.assertIn("gauge_resolution",reasons(bad["probe"]))
        self.assertIn("blocked_removal",reasons(bad["extract"]))
        self.assertIn("flat_pattern_mismatch",reasons(bad["fold"]))
        self.assertIn("torch_blocked",reasons(bad["fillet"]))

    def test_collinear_fixture_and_downstream_hold(self):
        self.select_steps("locate","drill","probe")
        self.choices["locate"]["locators"][2]["point_mm"]=[25,5,0]
        rows=self.review("FAIL")["operations"]
        self.assertEqual(rows["locate"]["rank"],5)
        for key in ("drill","probe"):
            self.assertEqual(rows[key]["local_status"],"PASS")
            self.assertEqual(rows[key]["status"],"UNVERIFIED")
            self.assertIn("predecessor_pending",reasons(rows[key]))

    def test_missing_factory_data(self):
        self.profile.update(source="unknown",resolution_mm=None,min_wall_mm=None,min_ra_um=None,
                            max_hole_ratio=None,min_bend_ratio=None,weld_allowable_MPa=None)
        result=self.review("UNVERIFIED")
        self.assertTrue({"missing_resolution_mm","missing_min_wall_mm","missing_min_ra_um",
                         "missing_max_hole_ratio","missing_min_bend_ratio","missing_weld_allowable_MPa",
                         "shop_profile_pending"}<=reasons(result))

    def test_pending_and_unsupported_finish(self):
        self.select_steps("web")
        self.req["pending"]=["Obtain a process study."]
        self.req["dimensions"]["PinOD"]["ra_um"]=None
        result=self.review("UNVERIFIED")
        self.assertTrue({"finish_unspecified","open_requirement","dimensions_pending"}<=reasons(result))

    def test_shop_limits_and_thin_web(self):
        self.profile.update(min_wall_mm=15,min_tolerance_mm=.03,min_ra_um=2,resolution_mm=.003)
        self.assertTrue({"min_wall_mm","min_tolerance_mm","min_ra_um","factory_resolution",
                         "resolution_mm"}<=reasons(self.review("FAIL")))

    def test_wrong_ray_or_void_does_not_pass(self):
        self.select_steps("web")
        ray=self.steps["web"]["rule"]["rays"][0]
        for point in ([0,26,7],[0,90,7],[0,10,7],[0,20,0]):
            with self.subTest(point=point):
                ray["point_mm"]=point
                self.assertIn("unresolved_wall_ray",reasons(self.review("UNVERIFIED")))

    def test_stacks_exact_signed_boundaries(self):
        self.select_steps("web")
        stack=self.review("PASS")["chains"]["clearance"]
        self.assertEqual((stack["worst_min_mm"],stack["worst_max_mm"]),(.17,.23))
        self.assertEqual((stack["lower_margin_mm"],stack["upper_margin_mm"]),(0.,0.))
        self.req["chains"]["clearance"].update(min_mm=.17001,max_mm=.22999)
        self.assertIn("stack_outside_limits",reasons(self.review("FAIL")))

    def test_no_cancellation_or_duplicate_physical_term(self):
        self.select_steps("web")
        self.req["chains"]["clearance"]["terms"]=[["Bore",1],["Bore",-1]]
        with self.assertRaises(ValueError):
            self.review()
        self.req["chains"]={}
        self.req["dimensions"]["Alias"]=deepcopy(self.req["dimensions"]["Bore"])
        with self.assertRaises(ValueError):
            self.review()

    def test_wrong_drawing_size(self):
        self.select_steps("web")
        self.req["dimensions"]["Bore"]["nominal_mm"]=11.9
        self.assertIn("nominal_mismatch",reasons(self.review("FAIL")))

    def test_obsolete_revision_and_model_pin(self):
        self.select_steps("web")
        self.model["revision"]="B"
        result=self.review("FAIL")
        self.assertTrue({"model_digest_mismatch","revision_mismatch"}<=reasons(result))
        self.model["revision"]="A"
        self.model["nodes"][2]["xyz"][2]+=1
        self.assertIn("model_digest_mismatch",reasons(self.review("FAIL")))

    def test_gauge_lower_limit_and_clearance(self):
        self.select_steps("probe")
        self.choices["probe"]["diameter_mm"]=11.99
        self.assertIn("probe_does_not_fit_lower_limit",reasons(self.review("FAIL")))
        self.choices["probe"]["diameter_mm"]=11.69
        self.assertIn("probe_clearance_at_lower_limit",reasons(self.review("FAIL")))

    def test_wrong_tool_width_and_reach(self):
        self.select_steps("drill")
        self.choices["drill"].update(diameter_mm=11.9,reach_mm=10)
        self.assertTrue({"cut_diameter_mismatch","short_reach","flute_depth","tool_interference"}
                        <=reasons(self.review("FAIL")))

    def test_deep_x_bore_from_real_axial_face(self):
        self.select_steps("drill")
        self.model["parts"]["Block"]["solid"]["features"][1].update(origin=[-1,20,7],axis=[1,0,0],height=62)
        self.choices["drill"].update(reach_mm=75,flute_mm=70)
        self.pin()
        op=self.review("FAIL")["operations"]["drill"]
        self.assertEqual(op["depth_ratio"],5)
        self.assertIn("max_hole_ratio",reasons(op))

    def test_blind_end_intersects_planned_breakout(self):
        self.select_steps("drill")
        self.model["parts"]["Block"]["solid"]["features"][1].update(origin=[20,20,7],height=10)
        self.choices["drill"].update(side="+",reach_mm=55,flute_mm=20)
        self.pin()
        result=self.review("FAIL")["operations"]["drill"]
        self.assertTrue(any(v["member"]=="tool" and v["obstacle"]=="block" and v["overlap_mm3"]>0
                            for v in result["measurements"]))

    def test_rotated_occurrence_local_probe_axis(self):
        self.select_steps("locate","web","drill","probe","adjust")
        self.model["nodes"][0].update(basis=[[0,0,-1],[0,1,0],[1,0,0]])
        self.pin()
        result=self.review("PASS")["operations"]
        self.assertEqual(result["probe"]["outward_axis"],[-1,0,0])
        self.assertEqual(result["probe"]["tip_mm"],[14.5,20,-20])
        self.assertEqual(result["locate"]["datum_points_mm"][0],[0,5,-5])

    def test_port_in_hole_is_unsupported(self):
        self.select_steps("adjust")
        self.steps["adjust"]["rule"]["ports"][1]["point_mm"]=[20,20,0]
        self.assertIn("port_not_on_stock_face",reasons(self.review("FAIL")))

    def test_disassembly_collision_between_endpoints(self):
        self.select_steps("extract")
        self.choices["extract"]["offsets_mm"]=[[0,0,0],[300,0,0]]
        evidence=self.review("FAIL")["operations"]["extract"]
        self.assertTrue(any(hit["obstacle"]=="pin" and 0<hit["offset_mm"][0]<150 and hit["overlap_mm3"]>0
                            for hit in evidence["collisions"]))

    def test_continuous_budget_exhaustion(self):
        self.select_steps("extract","fillet")
        self.req["budget"]=1
        report=self.review("UNVERIFIED")
        self.assertTrue({"unproven_removal","torch_path_pending"}<=reasons(report))
        self.assertLessEqual(report["operations"]["extract"]["checks"],1)

    def test_seated_contact_requires_named_normal_departure(self):
        self.select_steps("extract")
        self.model["nodes"][2]["xyz"][2]=14
        self.pin()
        self.choices["extract"]["offsets_mm"]=[[0,0,0],[0,0,12],[60,0,12]]
        self.assertIn("blocked_removal",reasons(self.review("FAIL")))
        self.steps["extract"]["rule"]["seats"]=["block"]
        self.assertEqual(self.review("PASS")["operations"]["extract"]["departed"],["block"])
        self.choices["extract"]["offsets_mm"][1]=[0,0,-14]
        self.assertIn("blocked_removal",reasons(self.review("FAIL")))

    def test_seats_cannot_whitelist_overlap_or_arbitrary_peer(self):
        self.select_steps("extract")
        self.steps["extract"]["rule"]["seats"]=["block"]
        self.assertIn("unverified_departure",reasons(self.review("UNVERIFIED")))
        self.model["nodes"][2]["xyz"][2]=13
        self.pin()
        self.assertIn("blocked_removal",reasons(self.review("FAIL")))

    def test_too_short_to_remove(self):
        self.select_steps("extract")
        self.choices["extract"]["offsets_mm"]=[[0,0,0],[40,0,0]]
        self.assertIn("insufficient_removal",reasons(self.review("FAIL")))

    def test_mounted_tools_cannot_hide_neighbours(self):
        self.select_steps("probe")
        self.steps["probe"]["obstacles"]=["pin"]
        with self.assertRaises(ValueError):
            self.review()

    def test_fixture_cannot_mask_assembly_check(self):
        self.select_steps("adjust")
        self.steps["adjust"]["setup"]="bench"
        with self.assertRaises(ValueError):
            self.review()

    def test_forming_allowance_and_weld_area(self):
        self.select_steps("fold","fillet")
        report=self.review("PASS")["operations"]
        fold=report["fold"]
        self.assertAlmostEqual(fold["allowance_mm"],1.9*math.pi)
        self.assertAlmostEqual(fold["setback_mm"],5)
        self.assertAlmostEqual(fold["developed_mm"],100)
        weld=report["fillet"]
        self.assertEqual(weld["toe_areas_mm2"],{"foot":120,"fin":120})
        self.assertAlmostEqual(weld["shear_MPa"],1000*math.sqrt(2)/(3*34))
        self.assertEqual(weld["torch"]["collisions"],[])
        self.assertFalse(weld["weld_qualification_verified"])

    def test_toe_hole_between_sections(self):
        self.select_steps("fillet")
        solid=self.model["parts"]["Foot"]["solid"]
        solid["features"].extend([dict(id="hole",op="cylinder",radius=.5,height=7,origin=[26.5,2.5,-1]),
                                  dict(id="perforated",op="cut",base="stock",tool="hole")])
        solid["result"]="perforated"
        self.pin()
        weld=self.review("FAIL")["operations"]["fillet"]
        self.assertIn("fillet_toe_support",reasons(weld))
        self.assertAlmostEqual(weld["toe_areas_mm2"]["foot"],120-math.pi/4,places=6)

    def test_weld_joint_overlap_and_seam_reference(self):
        self.select_steps("fillet")
        self.model["nodes"][5]["xyz"][2]=-1
        self.pin()
        self.assertIn("invalid_joint_fit",reasons(self.review("FAIL")))
        self.steps["fillet"]["rule"]["end_mm"]=[325,41,0]
        self.assertIn("seam_off_face",reasons(self.review("FAIL")))

    def test_short_leg_die_and_radius(self):
        self.select_steps("fold")
        self.steps["fold"]["rule"]["outside_legs_mm"][0]=5
        self.choices["fold"].update(radius_mm=1,die_opening_mm=8)
        self.assertTrue({"min_bend_ratio","min_flange_mm","short_die_support","flat_pattern_mismatch"}
                        <=reasons(self.review("FAIL")))

    def test_nonrectangular_stock_blocks_blank_assumptions(self):
        self.select_steps("fold")
        solid=self.model["parts"]["Blank"]["solid"]
        solid["features"].extend([dict(id="hole",op="cylinder",radius=1,height=4,origin=[20,10,-1]),
                                  dict(id="panel",op="cut",base="stock",tool="hole")])
        solid["result"]="panel"
        self.pin()
        self.assertIn("nonrectangular_blank",reasons(self.review("UNVERIFIED")))

    def test_missing_cut_sequence_or_cycle(self):
        self.select_steps("drill","probe")
        self.steps["probe"]["after"]=[]
        with self.assertRaises(ValueError):
            self.review()
        self.steps["drill"]["after"]=["probe"]
        with self.assertRaises(ValueError):
            self.review()

    def test_unknown_or_ambiguous_inputs(self):
        self.select_steps("web")
        for key,val in (("budget",True),("clearance_mm",0),("resolution_fraction",1.1),
                        ("pending",[""]),("operations",[])):
            saved=self.req[key]
            self.req[key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.review()
            self.req[key]=saved
        self.choices["WEB"]={}
        with self.assertRaises(ValueError):
            self.review()

    def test_corrupt_and_extra_files(self):
        self.select_steps("web")
        with TemporaryDirectory() as folder:
            root=Path(folder)/"output"
            good=process.build(self.data,out=root)
            pin=good["manifest_sha256"]
            self.assertTrue(process.verify(root,expect_sha256=pin)["verified"])
            with self.assertRaises(FileExistsError):
                process.build(self.data,out=root)
            with self.assertRaises(ValueError):
                process.verify(root,expect_sha256="0"*64)
            for key in ("result.json","route.csv","inspection.csv","stacks.csv","manifest.json"):
                path=root/key
                original=path.read_bytes()
                path.write_bytes(original+b" ")
                with self.subTest(key=key),self.assertRaises(ValueError):
                    process.verify(root)
                path.write_bytes(original)
            (root/"extra").write_bytes(b"extra")
            with self.assertRaises(ValueError):
                process.verify(root)

    def test_cli_issues_and_replay(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)/"trial"
            work=command("process","review",CASES/"blocked.json","--out",root,code=1)
            pin=sha256((root/"manifest.json").read_bytes()).hexdigest()
            self.assertEqual(work["manifest_sha256"],pin)
            self.assertTrue(command("process","verify",root,"--expect-sha256",pin,code=1)["verified"])
            command("process","verify",root,"--expect-sha256","0"*64,code=2)
            command("process","review",CASES/"revised.json","--out",root,code=2)
            self.assertEqual(command("process","review",CASES/"revised.json")["status"],"PASS")
            self.select_steps("web")
            self.profile["min_wall_mm"]=None
            source=Path(folder)/"survey.json"
            source.write_text(json.dumps(self.data),encoding="ascii")
            self.assertEqual(command("process","review",source,code=3)["status"],"UNVERIFIED")


if __name__=="__main__":
    unittest.main()

