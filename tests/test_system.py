"""Hand checks and adversarial inputs for modular system review."""
from copy import deepcopy
import json
import math
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from mechrunbook import api
from mechrunbook.system import review


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT/"examples/system/review.json"


def example():
    return json.loads(EXAMPLE.read_bytes())


def codes(case):
    return {row["code"] for row in case["issues"]}


def failure(spec):
    result = review(spec)
    if result["status"] != "FAIL":
        raise AssertionError("expected a failed baseline")
    return codes(result["baseline"])


class Interfaces(unittest.TestCase):
    def test_baseline_and_separate_substitutions(self):
        s = example()
        result = review(s)
        self.assertEqual(s, example())
        self.assertEqual((result["screening_status"], result["status"]), ("PASS", "UNVERIFIED"))
        self.assertFalse(result["engineering_release"])
        primary = result["baseline"]
        self.assertEqual(primary["links"]["left"]["margin"], 30)
        self.assertEqual(primary["pools"]["Source.bus"]["total"], 140)
        self.assertEqual(primary["pools"]["Source.bus"]["margin"], 10)
        upgraded = result["replacements"]["boost"]
        self.assertEqual(upgraded["pools"]["Source.bus"]["margin"], 20)
        compact = result["replacements"]["compact"]
        self.assertEqual(compact["revisions"]["Source"], "A")
        self.assertEqual(compact["pools"]["Source.bus"]["margin"], 10)
        self.assertEqual(compact["tasks"]["RunB"]["duration_s"], 1.2)
        self.assertEqual(compact["performance"]["precedence_bound_s"], 2.7)
        self.assertEqual(compact["performance"]["cycle_s"], 3)

    def test_euclidean_position_inclusive_limit(self):
        s = example()
        target = s["modules"]["First"]["ports"]["load"]
        target["xyz_mm"] = [11.03, 5.04, 5]
        self.assertEqual(review(s)["baseline"]["links"]["left"]["offset_mm"], .05)
        self.assertEqual(review(s)["status"], "UNVERIFIED")
        target["xyz_mm"][-1] += .001
        self.assertIn("POSITION", failure(s))

    def test_angle_is_between_opposing_axes(self):
        s = example()
        port = s["modules"]["First"]["ports"]["load"]
        port["axis"] = [-2, 0, 0]
        s["links"]["left"]["angle_tol_deg"] = 0
        self.assertEqual(review(s)["status"], "UNVERIFIED")
        port["axis"] = [-1, 1, 0]
        self.assertEqual(review(s)["baseline"]["links"]["left"]["angle_deg"], 45)
        self.assertIn("ANGLE", failure(s))
        port["axis"] = [1, 0, 0]
        self.assertEqual(review(s)["baseline"]["links"]["left"]["angle_deg"], 180)

    def test_protocol_unit_version_direction_and_capacity(self):
        for key, value, expected in (("standard", "AC", "STANDARD"), ("version", "2", "VERSION"),
                                     ("role", "provide", "ROLE"), ("value", 91, "CAPACITY"),
                                     ("unit", "kW", "UNIT")):
            s = example()
            s["modules"]["First"]["ports"]["load"][key] = value
            with self.subTest(key=key):
                self.assertIn(expected, failure(s))
                if expected in ("UNIT", "ROLE"):
                    baseline = review(s)["baseline"]
                    self.assertIsNone(baseline["links"]["left"]["margin"])
                    self.assertIsNone(baseline["pools"]["Source.bus"]["total"])

    def test_individually_adequate_ports_overload_shared_supply(self):
        s = example()
        s["modules"]["First"]["ports"]["load"]["value"] = 80
        baseline = review(s)["baseline"]
        self.assertTrue(all(row["status"] == "PASS" for row in baseline["links"].values()))
        self.assertEqual(codes(baseline), {"POOL_OVERLOAD"})
        self.assertEqual(baseline["pools"]["Source.bus"]["margin"], -10)
        self.assertEqual(review(s)["replacements"]["boost"]["status"], "PASS")
        self.assertEqual(review(s)["status"], "FAIL")

    def test_obsolete_missing_and_reassigned_pools(self):
        for update, expect in ((dict(unit="kW"), "POOL_UNIT"), (dict(capacity=100), "POOL_OVERLOAD")):
            s = example()
            s["modules"]["Source"]["pools"]["bus"].update(update)
            self.assertIn(expect, failure(s))
        s = example()
        s["modules"]["Source"]["ports"]["a"]["pool"] = "unknown"
        self.assertIn("POOL_BINDING", failure(s))
        s = example()
        ports = deepcopy(s["modules"]["Source"]["ports"])
        ports["a"]["pool"] = None
        s["replacements"]["boost"]["patch"]["ports"] = ports
        self.assertIn("POOL_REASSIGNMENT", codes(review(s)["replacements"]["boost"]))

    def test_connectivity_and_exact_once(self):
        s = example()
        s["links"]["right"]["to"] = "Unknown.port"
        self.assertTrue({"MISSING_ENDPOINT", "UNLINKED_PORT", "DISCONNECTED"} <= failure(s))
        s = example()
        s["links"]["again"] = s["links"]["left"]
        self.assertIn("MULTIPLE_LINKS", failure(s))
        s = example()
        s["links"]["left"]["to"] = "Source.b"
        self.assertIn("SELF_LINK", failure(s))

    def test_substitutions_must_keep_all_constraints(self):
        for change, code in ((dict(revision="A"), "UNCHANGED_REVISION"),
                             (dict(ports={}), "MISSING_ENDPOINT"),
                             (dict(hazards=[]), "REMOVED_DEPENDENCY"),
                             (dict(remove_after=[]), "REMOVED_DEPENDENCY")):
            s = example()
            s["replacements"]["boost"]["patch"].update(change)
            r = review(s)
            self.assertEqual(r["failed_replacements"], ["boost"])
            self.assertEqual(r["status"], "FAIL")
            self.assertIn(code,codes(r["replacements"]["boost"]))
        s = example()
        s["replacements"]["compact"]["base_revision"] = "old"
        self.assertIn("STALE_BASE",codes(review(s)["replacements"]["compact"]))

    def test_substitutions_recheck_position_and_version(self):
        s = example()
        ports = deepcopy(s["modules"]["Second"]["ports"])
        ports["load"].update(version="2", xyz_mm=[11,17,7])
        s["replacements"]["compact"]["patch"]["ports"] = ports
        result = review(s)
        self.assertEqual(result["baseline"]["status"], "PASS")
        self.assertEqual(codes(result["replacements"]["compact"]), {"VERSION", "POSITION"})
        self.assertEqual(result["status"], "FAIL")


class Performance(unittest.TestCase):
    def test_precedence_bound_and_throughput(self):
        r = review(example())["baseline"]["performance"]
        self.assertEqual(r["critical_path"], ["Start", "RunB", "Reset"])
        self.assertEqual(r["cycle_s"], 3)
        self.assertEqual(r["cycle_margin_s"], 0)
        self.assertEqual(r["units_h"], 1080)
        self.assertEqual(r["rate_margin_h"], 80)
        self.assertTrue(r["schedule_feasible"])

    def test_resource_collision_without_precedence_edge(self):
        s = example()
        s["tasks"]["RunA"]["resources"].append("stationB")
        baseline = review(s)["baseline"]
        self.assertEqual(codes(baseline), {"RESOURCE_CONFLICT"})
        self.assertFalse(baseline["performance"]["schedule_feasible"])
        self.assertEqual(baseline["resource_conflicts"][0]["overlap_s"], 1)

    def test_decimal_boundary_and_zero_origin(self):
        s = example()
        t = s["tasks"]
        t["Start"].update(start_s=.1,duration_s=.2)
        t["RunA"].update(start_s=.3,resources=["line"])
        self.assertEqual(review(s)["status"], "UNVERIFIED")
        t["RunA"]["start_s"] = math.nextafter(.3,0)
        self.assertTrue({"RESOURCE_CONFLICT","PRECEDENCE"} <= failure(s))

    def test_wrong_order_cycles_and_capacity(self):
        s = example()
        s["tasks"]["Reset"]["start_s"] = 1.9
        self.assertIn("PRECEDENCE", failure(s))
        s["tasks"]["Start"]["after"] = ["Reset"]
        self.assertIn("TASK_CYCLE", failure(s))
        s = example()
        s["tasks"]["Reset"]["start_s"] = 3
        self.assertEqual(failure(s), {"CYCLE","THROUGHPUT"})
        self.assertEqual(review(s)["baseline"]["performance"]["units_h"], 810)

    def test_replacement_duration_rechecks_all_successors(self):
        s = example()
        s["replacements"]["compact"]["patch"]["time_factor"] = 1.4
        r = review(s)
        self.assertEqual(r["status"], "FAIL")
        self.assertIn("PRECEDENCE", codes(r["replacements"]["compact"]))
        self.assertEqual(r["replacements"]["compact"]["tasks"]["Reset"]["predecessor_margin_s"]["RunB"], -.6)


class Maintenance(unittest.TestCase):
    def test_ordered_withdrawal_changes_available_space(self):
        baseline = review(example())["baseline"]
        sequence = baseline["service"]["renew"]["steps"]
        self.assertEqual([len(s["checks"]) for s in sequence],[3,2,1])
        self.assertEqual(sequence[0]["swept_mm"], [12,0,0,37,10,10])
        self.assertEqual(sequence[2]["swept_mm"], [-12,0,0,10,22,10])
        self.assertEqual(sequence[0]["travel_margin_mm"],5)
        self.assertEqual(baseline["untested_removals"],[])

    def test_middle_of_path_not_just_endpoints(self):
        s = example()
        s["obstacles"]["Crossbar"] = [24,2,2,25,8,8]
        self.assertIn("SERVICE_SPACE",failure(s))
        rows = review(s)["baseline"]["service"]["renew"]["steps"]
        self.assertEqual(next(c["issue"] for c in rows[0]["checks"] if c["id"]=="Crossbar"), "INTERSECTION")
        self.assertIn("First",rows[-1]["pending_removals"])

    def test_touch_only_permitted_if_immediately_separating(self):
        s = example()
        step = s["service"]["renew"]["steps"][0]
        step["clearance_mm"] = 0
        s["obstacles"]["Pad"] = [10,2,2,12,8,8]
        # A pad touching the source would fail when it is later extracted.
        s["obstacles"]["Pad"][0] = 11
        s["service"]["renew"]["steps"][-1]["clearance_mm"] = 1
        self.assertEqual(review(s)["status"],"UNVERIFIED")
        s["obstacles"]["Pad"] = [37,2,2,38,8,8]
        self.assertIn("SERVICE_SPACE",failure(s))

    def test_corner_gap_uses_euclidean_distance(self):
        s = example()
        s["obstacles"]["Corner"] = [23,-3,-3,26,-1.2,-1.6]
        self.assertEqual(review(s)["status"],"UNVERIFIED")
        s["obstacles"]["Corner"][5] = -1.59
        self.assertIn("SERVICE_SPACE",failure(s))

    def test_isolation_order_and_minimum_extraction(self):
        s = example()
        service = s["service"]["renew"]
        service["isolated"].remove("stored")
        self.assertTrue({"ISOLATION","REMOVAL_ORDER"} <= failure(s))
        service["isolated"].append("stored")
        service["steps"][0]["shift_mm"] = [9,0,0]
        self.assertIn("SHORT_EXTRACTION",failure(s))
        service["steps"].reverse()
        self.assertTrue({"REMOVAL_ORDER","SERVICE_TARGET"} <= failure(s))

    def test_removal_cycle_repeated_step_and_missing_module(self):
        s = example()
        s["modules"]["First"]["remove_after"] = ["Source"]
        self.assertIn("REMOVAL_CYCLE",failure(s))
        s["modules"]["First"]["remove_after"] = ["Lost"]
        self.assertIn("UNKNOWN_REMOVAL",failure(s))
        s = example()
        steps = s["service"]["renew"]["steps"]
        steps.insert(1, steps[0])
        self.assertIn("REPEATED_REMOVAL",failure(s))

    def test_replacement_changes_extraction_and_isolation(self):
        s = example()
        s["replacements"]["compact"]["patch"].update(box_mm=[12,12,0,29,22,10],
                                                      hazards=["power","stored","additional"])
        r = review(s)
        self.assertEqual(r["failed_replacements"],["compact"])
        self.assertTrue({"ISOLATION","SHORT_EXTRACTION"} <= codes(r["replacements"]["compact"]))


class Protocol(unittest.TestCase):
    def test_pin_is_version_independent_and_covers_even_source_changes(self):
        s = example()
        result = review(s)
        pin = result["review_sha256"]
        self.assertEqual(result, review(s,expect_sha256=pin))
        self.assertEqual(result, review(json.loads(json.dumps(s,sort_keys=True))))
        with patch("mechrunbook.__version__", "other"):
            self.assertEqual(review(s)["review_sha256"],pin)
        with self.assertRaises(ValueError):
            review(dict(s,source="different"),expect_sha256=pin)
        self.assertEqual(pin, api.digest({k:v for k,v in result.items() if k!="review_sha256"}))

    def test_malformed_and_incomplete(self):
        for path, value in (
            (("schema",),True), (("source",),""), (("replacements",),{}), (("links",),{}),
            (("modules","First","ports","load","axis"),[0,0,0]), (("service",),{}),
            (("modules","First","ports","load","value"),False),
            (("modules","Source","time_factor"),0), (("performance","availability"),1.5),
            (("tasks","Start","after"),["missing"]), (("tasks","RunB","resources"),["STATIONA"]),
            (("tasks","Start","duration_s"),float("nan")), (("performance","units_per_cycle"),1.5),
            (("links","right","angle_tol_deg"),180),
            (("service","renew","steps",0,"shift_mm"),[10,1,0]),
            (("obstacles","Rail"),[0,0,0,10,10,0]),
            (("replacements","boost","patch","unexpected"),"ignored")):
            s = example()
            node = s
            for k in path[:-1]:
                node = node[k]
            node[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                review(s)

    def test_cli(self):
        def invoke(*args,code=0,data=b""):
            p = subprocess.run([sys.executable,"-B","-m","mechrunbook","system",*args],cwd=ROOT,
                               input=data,capture_output=True,timeout=30)
            self.assertEqual(p.returncode,code,p.stdout[:500])
            self.assertEqual(p.stderr,b"")
            return json.loads(p.stdout)
        info = invoke("tools")
        r = invoke("review",info["example"],code=3)
        self.assertEqual(r["review_sha256"],review(example())["review_sha256"])
        self.assertEqual(r,invoke("review","-","--expect-sha256",r["review_sha256"],code=3,data=EXAMPLE.read_bytes()))
        s = example()
        s["performance"]["max_cycle_s"] = 2
        self.assertEqual(invoke("review","-",code=1,data=json.dumps(s).encode())["status"],"FAIL")
        self.assertEqual(invoke("review",info["example"],"--expect-sha256","0"*64,code=2)["status"],"ERROR")
        for data in (b"[]",b'{"schema":1,"schema":1}',EXAMPLE.read_bytes().replace(b"0.05",b"0.050000000000000001")):
            self.assertEqual(invoke("review","-",code=2,data=data)["status"],"ERROR")
