"""Independent geometric controls for the offline contact review."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import asin, cos, pi, radians, sin, sqrt
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from mechrunbook import api
from mechrunbook.contact import review

ROOT = Path(__file__).resolve().parents[1]


def case(key):
    return json.loads((ROOT/"examples/contact"/(key+".json")).read_bytes())


def block(key, frame, center, size=(2, 2, 2), role="part"):
    row = dict(id="blank", op="box", size=list(size), origin=[-x/2 for x in size])
    return dict(id=key, role=role, mount=dict(frame=frame, origin_mm=list(center)),
                solid=dict(schema=1, features=[row], result="blank"))


def slides():
    d = case("arc")
    d.update(joints=case("service")["joints"], bodies=[block("rail", 0, [0, 4, 0]),
             block("moving", 2, [0, 0, 0])], path=[[-5, 0], [5, 10]])
    d["joints"][0]["limits_mm"] = [-5, 5]
    return d


def run_cli(*args, raw=None, code=0):
    p = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "contact", *args],
                       cwd=ROOT, input=raw, capture_output=True, timeout=45)
    if p.returncode != code or p.stderr:
        raise AssertionError((p.returncode, p.stderr, p.stdout[:500]))
    return json.loads(p.stdout)


class Transport(unittest.TestCase):
    def test_discovery(self):
        self.assertIn("contact", api.tools()["tools"])
        d = run_cli("tools")
        self.assertEqual(d["api"], "mechrunbook.contact.review")
        self.assertEqual(d["modes"], ["path", "domain", "route"])
        self.assertTrue((ROOT/d["guide"]).is_file())
        self.assertTrue((ROOT/d["example"]).is_file())

    def test_fail_closed_transport(self):
        bad = run_cli("review", "-", "--expect-sha256", "0"*64, raw=b'{}', code=2)
        self.assertIn("digest", bad["error"]["message"])
        for raw in (b'{"x":1,"x":2}', b'{"budget":NaN}', b'{"mode":"arc"}'):
            self.assertEqual(run_cli("review", "-", raw=raw, code=2)["status"], "ERROR")

    def test_invalid_requests(self):
        d = case("arc")
        for changes in (dict(schema=True), dict(mode="sweep"), dict(revision=""),
                        dict(contacts=[],ignored_pairs=[["finger","stud"]]),
                        dict(time_s=[1, 1]), dict(time_s=[0, 1, 2]), dict(path=[[0], [1]]),
                        dict(budget=0), dict(budget=True), dict(clearance_mm=float("nan")),
                        dict(clearance_mm=-1), dict(clearance_mm=True), dict(states=[])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                review(dict(d, **changes))

    def test_invalid_tree(self):
        for changes in (dict(parent=1), dict(parent=-1), dict(limits_mm=[-1,1]),
                        dict(axis=[0,0,0]), dict(limits_deg=[1,1])):
            d = case("arc")
            d["joints"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                review(d)

    def test_invalid_grid(self):
        d = case("service")
        for changes in (dict(grid=[[0],[0]]), dict(grid=[[0,2,1],[0]]),
                        dict(grid=[[-15,15],[0,11]]), dict(operation="move"),
                        dict(waypoints=[[-15,0],[-15,0],[15,0]])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                review(dict(d, **changes))


@unittest.skipUnless(find_spec("OCP"), "optional OCCT kernel")
class SolidPaths(unittest.TestCase):
    def test_cli_codes_digest_and_api(self):
        for key, expected, code in (("domain","PASS",0), ("arc","FAIL",1), ("budget","UNVERIFIED",3)):
            raw = (ROOT/"examples/contact"/(key+".json")).read_bytes()
            digest = sha256(raw).hexdigest()
            r = run_cli("review", "-", "--expect-sha256", digest, raw=raw, code=code)
            self.assertEqual((r["status"], r["request_sha256"]), (expected, digest))
            self.assertEqual(r["input_sha256"], review(case(key))["input_sha256"])
            self.assertEqual(r["continuous_coverage"], code == 0)
            self.assertFalse(r["safety_release"] or r["engineering_release"])
            self.assertEqual(r["native_status"], "NOT_RUN")

    def test_between_three_clear_samples(self):
        d = case("arc")
        for q in ([-90,-2], [0,0], [90,2]):
            self.assertEqual(review(dict(d,path=[q,q]))["status"], "PASS")
        r = review(d)
        self.assertEqual((r["status"], r["reason"]), ("FAIL","intersection"))
        w = r["witness"]
        self.assertEqual((w["q"], w["fraction"], w["time_s"]), ([-45,-1],.25,1))
        self.assertAlmostEqual(w["volume_mm3"], 4*pi, places=7)
        d["path"].reverse()
        self.assertAlmostEqual(review(d)["witness"]["time_s"],3)

    def test_signed_multiple_turns(self):
        d = case("arc")
        d["joints"][0]["limits_deg"] = [-720,720]
        d["path"] = [[-405,0],[315,0]]
        self.assertEqual(review(d)["reason"], "intersection")

    def test_oblique_axis(self):
        d = case("arc")
        d["joints"][0]["axis"] = [0,.6,.8]
        t = radians(-45)
        d["path"] = [[-90,0],[90,0]]
        d["bodies"][0]["mount"]["origin_mm"] = [20*cos(t),16*sin(t),-12*sin(t)]
        w = review(d)["witness"]
        self.assertEqual(w["q"], [-45,0])
        self.assertGreater(w["volume_mm3"], 1)

    def test_clear_envelope_through_bore(self):
        d = case("bore")
        original = deepcopy(d)
        r = review(d)
        self.assertEqual(d, original)
        self.assertEqual(r["status"], "PASS")
        self.assertGreater(r["stats"]["envelope_overlaps_cleared"],0)
        self.assertAlmostEqual(r["body_metrics"][0]["volume_mm3"], 450*pi, places=6)
        self.assertAlmostEqual(r["envelope_cleared_example"]["distance_mm"], 2, places=6)
        self.assertTrue(1 < r["segments"][0]["clearance_lower_mm"] <= 2)
        d["bodies"][1]["solid"]["features"][0]["radius"] = 5.1
        altered = review(d)
        self.assertEqual(altered["reason"], "intersection")
        self.assertNotEqual(r["input_sha256"], altered["input_sha256"])
        self.assertNotEqual(r["body_metrics"][1]["solid_sha256"], altered["body_metrics"][1]["solid_sha256"])

    def test_disconnected_overlap_summed(self):
        d = case("bore")
        d["bodies"][1] = block("bar", 1, [0,0,0], [2,24,2])
        # Area within the vertical strip |x|<=1, integrated from two circular domains.
        strip = lambda r: 2*(sqrt(r*r-1)+r*r*asin(1/r))
        self.assertAlmostEqual(review(d)["witness"]["volume_mm3"], 2*(strip(10)-strip(5)), places=6)

    def test_containment_is_interference(self):
        d = slides()
        d["bodies"][0] = block("nest",0,[0,5,0],[6,6,6])
        self.assertAlmostEqual(review(d)["witness"]["volume_mm3"], 8, places=7)

    def test_nonzero_gap_still_fails(self):
        r = review(case("clearance"))
        self.assertEqual(r["reason"], "clearance")
        self.assertEqual(r["witness"]["volume_mm3"], 0)
        self.assertAlmostEqual(r["witness"]["distance_mm"], .5)

    def test_ambiguous_threshold_and_zero_gap(self):
        d = slides()
        d["path"] = [[2,4],[2,4]]
        d["clearance_mm"] = 0
        self.assertEqual(review(d)["reason"], "unresolved_contact")
        d["path"] = [[3,4],[3,4]]
        d["clearance_mm"] = 1
        self.assertEqual(review(d)["status"], "UNVERIFIED")

    def test_budget_retains_cells(self):
        r = review(case("budget"))
        self.assertEqual((r["status"],r["reason"],r["verified_segments"]), ("UNVERIFIED","budget",0))
        self.assertEqual(r["stats"]["checks"], 1)
        self.assertGreater(r["pending_cells"],0)
        self.assertIn("interval", r["more_pending_examples"][0])

    def test_limit_before_geometry_claim(self):
        d = case("arc")
        d["path"][-1][1] = 5.01
        r = review(d)
        self.assertEqual((r["status"],r["reason"],r["joint"]), ("FAIL","limit","lift"))
        self.assertEqual(r["stats"]["checks"],0)

    def test_kernel_error_stays_unverified(self):
        with patch("mechrunbook.contact.proof.measure",side_effect=ValueError("invalid common solid")):
            r = review(case("arc"))
        self.assertEqual((r["status"],r["reason"]), ("UNVERIFIED","geometry"))
        self.assertIn("invalid common solid",r["unresolved"]["error"])

    def test_synchronized_path_vs_product_domain(self):
        d = slides()
        d["path"] = [[-5,0],[5,10]]
        d["bodies"][0]["mount"]["origin_mm"] = [0,0,0]
        self.assertEqual(review(d)["status"], "PASS")
        d["mode"] = "domain"
        del d["path"], d["time_s"]
        r = review(d)
        self.assertEqual((r["status"],r["reason"]), ("FAIL","intersection"))
        self.assertIn("cell",r["witness"])

    def test_domain_multiple_states_and_budget(self):
        d = case("domain")
        d["states"] = ["empty","loaded"]
        self.assertEqual(review(d)["verified_segments"],2)
        self.assertEqual(review(dict(d,budget=1))["reason"],"budget")
        d["bodies"][1].pop("mount")
        d["bodies"][1]["mounts"] = dict(empty=dict(frame=2,origin_mm=[12,0,0]),
                                          loaded=dict(frame=2,origin_mm=[-2.5,0,0]))
        r = review(d)
        self.assertEqual((r["status"],r["state"],r["verified_segments"]), ("FAIL","loaded",1))

    def test_two_arms_and_common_rotation(self):
        d = slides()
        d["joints"] = [case("arc")["joints"][0], d["joints"][0], deepcopy(d["joints"][0])]
        for j in d["joints"][1:]:
            j["parent"] = 1
        d["joints"][2]["id"] = "second"
        d["bodies"] = [block("a",2,[0,0,0]),block("b",3,[0,0,0])]
        d["path"] = [[-180,-5,5],[180,5,-5]]
        w = review(d)["witness"]
        self.assertAlmostEqual(w["motion_bound_mm"],10)
        self.assertAlmostEqual(w["volume_mm3"],8)

    def test_all_pairs_including_stationary(self):
        d = case("domain")
        d["bodies"].append(block("extra",0,[0,0,0]))
        self.assertEqual(review(d)["witness"]["pair"], ["post","extra"])


@unittest.skipUnless(find_spec("OCP"), "optional OCCT kernel")
class Handoff(unittest.TestCase):
    def test_transfer_and_contact_area(self):
        r = review(case("handoff"))
        self.assertEqual((r["status"],r["verified_segments"],r["pairs_per_state"]), ("PASS",5,10))
        self.assertEqual([s["vertex"] for s in r["switches"]],[1,4])
        self.assertEqual(len(r["contact_measurements"]),10)
        for row in r["contact_measurements"]:
            self.assertAlmostEqual(row["area_mm2"],4*pi,places=6)

    def test_mount_jump_orientation_even_for_round_piece(self):
        r = review(case("jump"))
        self.assertEqual(r["reason"], "discontinuous_mount")
        self.assertEqual(r["witness"]["origin_error_mm"],0)
        self.assertGreater(r["witness"]["rotation_residual"],1)

    def test_mount_jump_translation(self):
        d = case("handoff")
        d["bodies"][1]["mounts"]["dock"]["origin_mm"][0] = .001
        self.assertEqual(review(d)["reason"],"discontinuous_mount")

    def test_payload_hits_rail(self):
        d = case("handoff")
        d["path"][2][1] = d["path"][3][1] = 3
        r = review(d)
        self.assertEqual((r["status"],r["witness"]["pair"]),("FAIL",["piece","rail"]))
        self.assertEqual(r["segment"],2)

    def test_declared_faces_do_not_exempt_overlap(self):
        d = case("handoff")
        d["bodies"][0]["mount"]["origin_mm"][2] = -.2
        r = review(d)
        self.assertEqual(r["reason"],"intersection")
        self.assertAlmostEqual(r["witness"]["volume_mm3"],.8*pi,places=6)

    def test_bad_contact_specs(self):
        for extra in (dict(faces=["-z","+x"]),dict(touch_at=[4]),dict(touch_at=[1,1]),
                      dict(minimum_area_mm2=0),dict(pair=["clamp","clamp"])):
            d = case("handoff")
            d["contacts"][0].update(extra)
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                review(d)
        d = case("handoff")
        d["contacts"].append(d["contacts"][0])
        with self.assertRaises(ValueError):
            review(d)

    def test_insufficient_and_missing_contact(self):
        d = case("handoff")
        d["contacts"][0]["minimum_area_mm2"] = 13
        self.assertEqual(review(d)["reason"], "contact_area")
        d["contacts"][0]["touch_at"] = [0]
        r = review(d)
        self.assertEqual((r["reason"], r["witness"]["area_mm2"]), ("contact_area",0))

    def test_opposed_faces_and_wrong_side(self):
        d = case("handoff")
        d["contacts"][0]["faces"] = ["+z","-z"]
        self.assertEqual(review(d)["reason"],"clearance")

    def test_invalid_mounts_and_duplicate_body(self):
        d = case("handoff")
        del d["bodies"][1]["mounts"]["dock"]
        with self.assertRaises(ValueError):
            review(d)
        d = case("arc")
        d["bodies"][1]["id"] = d["bodies"][0]["id"]
        with self.assertRaises(ValueError):
            review(d)


@unittest.skipUnless(find_spec("OCP"), "optional OCCT kernel")
class Routing(unittest.TestCase):
    def test_detour_both_directions(self):
        for key in ("install","remove","service"):
            d = case(key)
            r = review(d)
            self.assertEqual((r["status"],r["operation"]),("PASS",key))
            for leg,a,b in zip(r["segments"],d["waypoints"],d["waypoints"][1:]):
                path = leg["route"]
                self.assertEqual((path[0],path[-1]),(a,b))
                self.assertGreater(leg["rejected_edges"],0)
                self.assertEqual(max(q[1] for q in path),10 if key=="service" else 7)
                direct = dict(d,mode="path",path=path,time_s=list(range(len(path))),
                              states=[leg["state"]]*(len(path)-1))
                del direct["operation"], direct["waypoints"], direct["grid"]
                self.assertEqual(review(direct)["status"],"PASS")

    def test_blocked_service_grid(self):
        r = review(case("blocked"))
        self.assertEqual((r["status"],r["reason"],r["cut_edges"],r["unresolved_edges"]),
                         ("FAIL","no_feasible_grid_route",2,0))
        self.assertEqual({edge["reason"] for edge in r["cut_examples"]},
                         {"access_obstructed","intersection"})

    def test_unknown_cut_prevents_no_path_claim(self):
        d = case("install")
        d["clearance_mm"] = 0
        d["bodies"].append(block("unknown",0,[2,0,0]))
        r = review(d)
        self.assertEqual((r["status"],r["reason"]),("UNVERIFIED","unresolved_grid_cut"))
        self.assertGreater(r["unresolved_edges"],0)
        self.assertEqual(review(dict(d,budget=1))["reason"], "budget")

    def test_rotation_needed_for_slot(self):
        d = case("install")
        d["joints"][1] = dict(case("arc")["joints"][0], parent=1)
        d.update(grid=[[-8,8],[0,90]],waypoints=[[-8,0],[8,0]],
                 bodies=[block("top",0,[0,3.5,0]),block("bottom",0,[0,-3.5,0]),
                         block("bar",2,[0,0,0],[2,8,2])])
        r = review(d)
        self.assertEqual(r["segments"][0]["route"],[[-8,0],[-8,90],[8,90],[8,0]])
        d["grid"][1] = [0]
        self.assertEqual(review(d)["reason"],"no_feasible_grid_route")

    def test_service_needs_active_tool_or_space(self):
        d = case("install")
        with self.assertRaises(ValueError):
            review(dict(d,operation="service"))

