"""Protocol-only records and abstract geometric primitives. No engineering prompts."""
from copy import deepcopy
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import api, blind, design


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT/"examples/blind"


def example(name="record"):
    return json.loads((EXAMPLE/(name+".json")).read_bytes())


def header(s):
    return {k:v for k,v in s.items() if k!="results"}


def cli(*args, code=0, data=b""):
    p = subprocess.run([sys.executable,"-B","-m","mechrunbook","blind",*args],cwd=ROOT,
                       input=data,capture_output=True,timeout=120)
    if p.returncode != code or p.stderr:
        raise AssertionError((p.returncode,p.stdout[:1000],p.stderr[:500]))
    return json.loads(p.stdout)


class Commitment(unittest.TestCase):
    def test_exact_draw_with_order(self):
        s = example("header")
        before = deepcopy(s)
        p = blind.pin(s)
        self.assertEqual(s, before)
        self.assertEqual(p["status"],"OK")
        self.assertEqual(p["draw_sha256"],api.digest(s))
        s["draw"]["samples"].reverse()
        self.assertNotEqual(p["draw_sha256"],blind.pin(s)["draw_sha256"])

    def test_timestamp_order_and_zones(self):
        s = example("header")
        s["freeze"]["at"] = "2000-01-01T09:00:00+08:00"
        self.assertIn("FREEZE_ORDER",blind.pin(s)["issues"])
        s["freeze"]["at"] = "2000-01-01T08:59:59.999999+08:00"
        self.assertEqual(blind.pin(s)["status"], "OK")
        for timestamp in ("2000-01-01", "2000-02-30T12:30:00Z", "2000-01-01T12:00:00"):
            s["freeze"]["at"] = timestamp
            with self.subTest(at=timestamp), self.assertRaises(ValueError):
                blind.pin(s)

    def test_draw_coverage_and_historical_aliases(self):
        for change, reason in ((dict(device="x_0"), "SEEN_BEFORE"),
                               (dict(device="Ｘ-Ｂ"), "DUPLICATE_SAMPLE"),
                               (dict(id="c"), "DUPLICATE_ID"),
                               (dict(brief_sha256=example()["results"]["B"]["brief_sha256"]), "DUPLICATE_SAMPLE")):
            s = example("header")
            s["draw"]["samples"][0].update(change)
            self.assertIn(reason, blind.pin(s)["issues"])
        s["draw"]["samples"].pop()
        s["draw"]["prior"] = []
        self.assertTrue({"INSUFFICIENT_DRAW","EMPTY_HISTORY"} <= set(blind.pin(s)["issues"]))

    def test_header_change_and_swapped_brief(self):
        s = example()
        pin = blind.pin(header(s))["draw_sha256"]
        s["results"]["A"]["brief_sha256"] = s["results"]["B"]["brief_sha256"]
        r = blind.review(s,expect_sha256=pin)
        self.assertIn("BRIEF_CHANGED",r["cases"]["A"]["issues"])
        s["draw"]["samples"][0]["brief_sha256"] = "1"*64
        with self.assertRaises(ValueError):
            blind.review(s,expect_sha256=pin)


class Cases(unittest.TestCase):
    def test_graph_replay_and_status_boundary(self):
        s = example()
        r = blind.review(s, expect_sha256=blind.pin(header(s))["draw_sha256"])
        self.assertEqual(s,example())
        self.assertEqual((r["status"],r["screening_status"]),("UNVERIFIED","PASS"))
        self.assertTrue(r["draw_pinned"])
        self.assertFalse(r["files_checked"])
        self.assertFalse(r["engineering_release"])
        for i,k in enumerate("ABC",1):
            case = r["cases"][k]
            self.assertEqual(case["history"][0]["checks"]["c"]["margin"],-i)
            self.assertEqual(case["final"]["checks"]["c"]["margin"],0)
            self.assertEqual(case["history"][0]["status"],"FAIL")
            self.assertEqual(case["final"]["status"],"PASS")
            self.assertTrue(case["requirements_pinned"])

    def test_missing_and_extra_samples(self):
        s = example()
        s["results"]["D"] = s["results"].pop("B")
        r = blind.review(s)
        self.assertEqual(r["status"],"FAIL")
        self.assertEqual(r["missing"],["B"])
        self.assertEqual(r["extra"],["D"])
        self.assertIn("SAMPLE_SET",r["issues"])

    def test_three_distinct_principles_required(self):
        s = example()
        s["results"]["A"]["principle"] = "Ｐ-b"
        result = blind.review(s)
        self.assertEqual(result["principle_count"],2)
        self.assertIn("PRINCIPLE_COUNT",result["issues"])

    def test_role_separation_across_results(self):
        s = example()
        s["results"]["B"]["designer"] = "auditor"
        s["results"]["A"]["reviewer"] = "AUDI_TOR"
        self.assertIn("ROLE_OVERLAP",blind.review(s)["cases"]["A"]["issues"])
        s["draw"]["by"] = "R-2"
        self.assertEqual(len(blind.review(s)["failed_cases"]),3)

    def test_times_and_changed_frozen_components(self):
        for name, bad, reason in (("started_at","2000-01-01T01:00:00Z","REVIEW_ORDER"),
                                  ("reviewed_at","2000-01-01T01:59:59Z","REVIEW_ORDER"),
                                  ("tools_sha256","a"*64,"CHANGED_TOOLS"),
                                  ("environment_sha256","a"*64,"CHANGED_ENVIRONMENT"),
                                  ("rules_sha256","a"*64,"CHANGED_RULES")):
            s = example()
            s["results"]["A"][name] = bad
            r = blind.review(s)
            self.assertIn(reason,r["cases"]["A"]["issues"])
            self.assertEqual(r["failed_cases"],["A"])

    def test_failure_record_cannot_claim_success(self):
        s = example()
        a = s["results"]["A"]
        a["history"][0]["status"] = "PASS"
        a["calculation"]["inputs"]["x"] = 0
        r = blind.review(s)
        self.assertTrue({"FINAL_CALCULATION","HISTORY_MISMATCH"} <= set(r["cases"]["A"]["issues"]))
        self.assertEqual(r["status"],"FAIL")

    def test_independent_criteria_and_graph_inputs(self):
        s = example()
        g = s["results"]["A"]["calculation"]
        g["requirements"]["minimum"] = 0
        g["checks"]["c"]["unit"] = "other"
        r = blind.review(s)
        self.assertTrue({"REQUIREMENTS_CHANGED","CRITERION_CHANGED"} <= set(r["cases"]["A"]["issues"]))
        s = example()
        s["results"]["A"]["calculation"]["checks"]["c"]["actual"] = "$requirements.minimum"
        self.assertIn("NO_DESIGN_REFERENCE",blind.review(s)["cases"]["A"]["issues"])
        s["results"]["A"]["calculation"]["checks"]["c"]["limit"] = "$inputs.x"
        with self.assertRaises(ValueError):
            blind.review(s)

    def test_optional_independent_numeric_constraints(self):
        s = example()
        sample = s["draw"]["samples"][0]
        del sample["requirements_sha256"], sample["criteria"]
        r = blind.review(s)
        self.assertFalse(r["cases"]["A"]["requirements_pinned"])
        self.assertEqual(r["cases"]["A"]["criteria_pinned"],[])
        self.assertFalse(r["draw_pinned"])

    def test_incomplete_evidence_and_unverified_assessment(self):
        s = example()
        a = s["results"]["A"]
        del a["evidence"]["selection"]
        a["evidence"]["brief"]["sha256"] = "0"*64
        a["audit"] = "UNVERIFIED"
        r = blind.review(s)
        self.assertEqual(r["cases"]["A"]["missing"],["selection"])
        self.assertEqual(set(r["cases"]["A"]["issues"]),
                         {"MISSING_EVIDENCE","BRIEF_EVIDENCE","INDEPENDENT_REVIEW"})
        self.assertEqual(r["status"],"FAIL")

    def test_no_reuse_of_design_manifest_or_directory(self):
        for field in ("design_dir","manifest_sha256"):
            s = example()
            s["results"]["B"][field] = s["results"]["A"][field]
            self.assertIn("REUSED_DESIGN",blind.review(s)["cases"]["B"]["issues"])

    def test_reject_motion_noise_but_keep_rotation(self):
        from mechrunbook.blind.verify import _moved
        before = {"Q":[[0,0,0],[[1,0,0],[0,1,0],[0,0,1]]]}
        after = deepcopy(before)
        after["Q"][0][0] = 1e-12
        self.assertFalse(_moved(before,after))
        after["Q"][1] = [[0,1,0],[-1,0,0],[0,0,1]]
        self.assertTrue(_moved(before,after))

    def test_reject_aliases_and_wrong_types(self):
        for value in ("../A","X/A/../C","/absolute","C:/root","X:a","con.txt","..","A//X","A\\X"):
            s = example()
            s["results"]["A"]["evidence"]["brief"]["path"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                blind.review(s)
        for name, value in (("audit", True),("limitations",None),("principle"," " * 4),
                            ("rules_sha256","abc"),("history",{})):
            s = example()
            s["results"]["A"][name] = value
            with self.assertRaises(ValueError):
                blind.review(s)

    def test_cli(self):
        info = cli("tools")
        p = cli("pin",info["examples"]["pin"])
        value = cli("review",info["examples"]["review"],"--expect-sha256",p["draw_sha256"],code=3)
        self.assertFalse(value["files_checked"])
        self.assertEqual(value["sample_count"],3)
        s = example()
        del s["results"]["A"]
        self.assertEqual(cli("review","-",data=json.dumps(s).encode(),code=1)["missing"],["A"])
        cli("review",info["examples"]["review"],"--expect-sha256","a"*64,code=2)
        cli("pin","-",data=b'{"x":1,"x":2}',code=2)


def primitive(graph, still=False):
    """A pair of anonymous boxes to exercise the real file API."""
    solid = dict(schema=1, features=[dict(id="B",op="box",size=[1,1,1])],result="B")
    assembly = dict(schema=1, parts=dict(Q=dict(solid=solid,density_kg_m3=1)),
                    nodes=[dict(id="q0",part="Q",parent=None),dict(id="q1",part="Q",parent="q0",
                           xyz=[2,0,0],joint=dict(type="slide",axis=[1,0,0],limits=[0,4]))],
                    relations=[],drives={"q1":[0,0 if still else "$n.y"]},expected_dof=1,
                    sequence={},contacts=[],clearance_mm=0)
    return dict(schema=1,calculation=graph,assembly=assembly,
                sheets={"Q":dict(number="Q",title="Q",revision="A")})


@unittest.skipUnless(find_spec("OCP"), "optional OCP geometry")
class Replay(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.record = example()
        self.pin = blind.pin(header(self.record))["draw_sha256"]
        for name, row in self.record["results"].items():
            for category,evidence in row["evidence"].items():
                path = self.root/evidence["path"]
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(f"synthetic {name} {category}".encode("ascii"))
            built = design.run(primitive(row["calculation"]),out=self.root/row["design_dir"])
            row["manifest_sha256"] = built["manifest_sha256"]

    def inspect(self):
        return blind.verify(self.record,root=self.root,expect_sha256=self.pin)

    def test_abstract_geometry_and_command(self):
        r = self.inspect()
        self.assertTrue(r["files_checked"])
        self.assertEqual(r["status"],"UNVERIFIED")
        self.assertEqual(r["cases"]["A"]["design"]["instances"],2)
        self.assertEqual(r["cases"]["B"]["design"]["samples"],2)
        command = cli("verify","-","--root",self.root,"--expect-sha256",self.pin,
                      data=json.dumps(self.record).encode(),code=3)
        self.assertEqual(command["verification_sha256"],r["verification_sha256"])

    def test_stale_design_and_stationary_pose(self):
        row = self.record["results"]["A"]
        row["calculation"]["inputs"]["x"] = 2
        alternate = self.record["results"]["B"]
        alternate["design_dir"] = "B/still"
        built = design.run(primitive(alternate["calculation"],True),out=self.root/"B/still")
        alternate["manifest_sha256"] = built["manifest_sha256"]
        r = self.inspect()
        self.assertIn("DESIGN_GRAPH_CHANGED",r["cases"]["A"]["issues"])
        self.assertIn("NO_MOTION",r["cases"]["B"]["issues"])
        self.assertEqual(r["status"],"FAIL")

    def test_wrong_files_and_missing_evidence_remain_failed(self):
        (self.root/"A/selection.txt").write_text("changed",encoding="ascii")
        (self.root/"B/independent.txt").unlink()
        (self.root/"C/design/assembly/bom.csv").write_text("changed",encoding="ascii")
        r = self.inspect()
        self.assertEqual(r["failed_cases"],["A","B","C"])
        self.assertIn("EVIDENCE_SELECTION",r["cases"]["A"]["issues"])
        self.assertIn("EVIDENCE_INDEPENDENT",r["cases"]["B"]["issues"])
        self.assertIn("DESIGN_REPLAY",r["cases"]["C"]["issues"])
