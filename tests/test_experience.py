"""Recompute imported observations before reusing a procedure on fresh inputs."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from mechrunbook import knowledge, verification


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/knowledge"


class ExperienceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.req = json.loads((EXAMPLES / "experience.json").read_bytes())
        for name in ("experience-case.json", "experience-target.json"):
            shutil.copyfile(EXAMPLES / name, self.root / name)
        self.case = self.req["records"][0]
        self.target = self.req["target"]
        self.before = json.loads((self.root / self.case["source"]["file"]).read_bytes())
        self.after = json.loads((self.root / self.target["source"]["file"]).read_bytes())

    def pin(self, record, data, pointer=""):
        ref = record["source"]
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        (self.root / ref["file"]).write_bytes(raw)
        ref.update(pointer=pointer, sha256=sha256(raw).hexdigest())

    def call(self, req=None):
        return knowledge.experience(req or self.req, self.root)

    def failed(self, reason):
        r = self.call()
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["issues"][0]["reason"], reason)
        self.assertFalse(r["engineering_release"])
        return r

    def test_reuse_does_not_inherit_constants_or_status(self):
        result = self.call()
        self.assertEqual(result["status"], "PASS")
        case = result["records"][0]
        self.assertEqual(case["fact"]["status"], "FAIL")
        self.assertEqual(case["fact"]["observations"]["upper"]["nominal_kind"], "CONTACT")
        self.assertNotIn("travel_mm", json.dumps(case))
        self.assertEqual(result["result"]["travel_mm"], [-20, 22])
        self.assertEqual(result["result"]["upper"]["worst_gap_mm"], 1.8)
        self.assertEqual(result["result"]["upper"]["margin_mm"], 0.2)
        self.assertFalse(result["engineering_release"])
        self.assertEqual(result, self.call(dict(self.req, mode="engineering")) | {"mode": "course"})

    def test_ledger_round_trip_and_search(self):
        req = {k: v for k, v in self.req.items() if k not in ("target", "id")}
        req["operation"] = "record"
        second = dict(self.case, id="other", project="SecondCase", source=self.target["source"])
        req["records"].append(second)
        saved = self.call(req)
        self.assertEqual(saved["ledger"], req)
        self.assertEqual(self.call(saved["ledger"]), saved)
        query = dict(saved["ledger"], operation="search", query=dict(finding="CONTACT", status="FAIL"))
        self.assertEqual([r["id"] for r in self.call(query)["records"]], ["face-gap"])
        query["query"] = dict(method="axial_stops", status="PASS")
        self.assertEqual([r["id"] for r in self.call(query)["records"]], ["other"])
        query["query"] = dict(project="Absent")
        self.assertEqual(self.call(query)["issues"], [dict(reason="NO_MATCH")])

    def test_reconstruct_pinned_nested_output(self):
        evidence = verification.clearance(self.before)
        self.pin(self.case, dict(reviews=[evidence]), "/reviews/0")
        self.assertEqual(self.call()["status"], "PASS")
        evidence["upper"]["nominal_gap_mm"] = 50
        self.pin(self.case, dict(reviews=[evidence]), "/reviews/0")
        self.failed("EVIDENCE_MISMATCH")

    def test_target_must_be_input(self):
        self.pin(self.target, verification.clearance(self.after))
        self.failed("INVALID_TARGET")

    def test_reject_cloned_or_aliased_sources(self):
        self.pin(self.target, self.before)
        self.failed("DISTINCT_TARGET_EVIDENCE_REQUIRED")
        self.target["source"] = self.case["source"]
        self.failed("DISTINCT_TARGET_EVIDENCE_REQUIRED")

    def test_unsupplied_loss_is_not_zero(self):
        self.after["upper"].pop("overshoot_mm")
        self.pin(self.target, self.after)
        r = self.failed("MISSING_INPUTS")
        self.assertEqual(r["result"]["missing"], ["upper.overshoot_mm"])
        self.assertIsNone(r["result"]["upper"]["worst_gap_mm"])

    def test_complete_target_can_fail(self):
        self.after["upper"]["overshoot_mm"] = 1.8
        self.pin(self.target, self.after)
        r = self.failed("TARGET_FAILED")
        self.assertEqual(r["result"]["upper"]["margin_mm"], -0.1)

    def test_missing_changed_and_unreadable(self):
        path = self.root / self.target["source"]["file"]
        path.write_bytes(path.read_bytes() + b" ")
        self.failed("SOURCE_CHANGED")
        path.unlink()
        self.failed("SOURCE_UNAVAILABLE")
        self.pin(self.target, b'{"schema":1,"schema":1}')
        self.failed("INVALID_SOURCE")
        self.pin(self.target, b'{"v": 0.100000000000000000000001}')
        self.failed("INVALID_SOURCE")
        self.pin(self.target, self.after, "/missing")
        self.failed("LOCATOR_MISSING")

    def test_old_source_and_scope(self):
        self.req["id"] = "missing"
        self.failed("UNKNOWN_CASE")
        self.req["id"] = self.case["id"]
        self.case["conditions"]["unit"] = "in"
        self.failed("CASE_SCOPE_MISMATCH")
        self.case["conditions"]["unit"] = "mm"
        self.case["source"]["sha256"] = "0"*64
        self.failed("SOURCE_CHANGED")

    def test_identical_conditions_required(self):
        for field, value in (("unit", "cm"), ("geometry", "moving_stops"),
                             ("criterion", "contact"), ("motion", "rotation")):
            with self.subTest(field=field):
                self.target["conditions"] = dict(self.case["conditions"], **{field: value})
                self.failed("OUT_OF_SCOPE")
        self.target["project"] = self.case["project"].lower()
        self.failed("SAME_PROJECT")

    def test_refuse_unearned_claims_and_unsafe_input(self):
        for mutate in (
            lambda r: r.update(engineering_release=True),
            lambda r: r["records"][0].update(fact={"status": "PASS"}),
            lambda r: r["records"][0].update(price=1),
            lambda r: r["target"].update(source=dict(r["target"]["source"], file="../local.json")),
            lambda r: r["target"].update(source=dict(r["target"]["source"], file="NUL.json")),
            lambda r: r["target"].update(source=dict(r["target"]["source"], pointer="foo")),
            lambda r: r["target"].update(source=dict(r["target"]["source"], sha256="000")),
            lambda r: r["target"].update(basis="approved"),
            lambda r: r["records"].append(deepcopy(r["records"][0])),
            lambda r: r["records"][0].update(method="custom"),
            lambda r: r.update(schema=True),
        ):
            req = deepcopy(self.req)
            mutate(req)
            with self.subTest(req=req), self.assertRaises(ValueError):
                self.call(req)

    def test_reuse_another_method_on_new_motion(self):
        for obj in (self.case, self.target):
            obj["conditions"] = dict(motion="piecewise_linear", geometry="planar_disks",
                                     criterion="noncontact", unit="mm")
        self.case["method"] = "linear_disks"
        data = dict(schema=1, model="linear_disks", time_ms=[0, 100], clearance_mm=0.5,
                    disks=[dict(id="A", radius_mm=1, xy_mm=[[-5, 0], [5, 0]]),
                           dict(id="B", radius_mm=1, xy_mm=[[0, 0], [0, 0]])])
        self.pin(self.case, data)
        data["disks"][1]["xy_mm"] = [[0, 3], [0, 3]]
        self.pin(self.target, data)
        r = self.call()
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["records"][0]["fact"]["observations"], dict(OVERLAP=1))
        self.assertEqual(r["result"]["pairs"][0]["time_ms"], 50)
        self.assertEqual(r["result"]["pairs"][0]["gap_mm"], 1)

    def test_cli(self):
        job = self.root / "request.json"
        for code in (0, 1, 2):
            if code == 1:
                self.target["source"]["sha256"] = "0"*64
            if code == 2:
                self.target["approval"] = "release"
            job.write_text(json.dumps(self.req), encoding="utf8")
            p = subprocess.run([sys.executable, "-B", "-m", "mechrunbook",
                                "knowledge", "experience", str(job)], cwd=ROOT, capture_output=True)
            self.assertEqual(p.returncode, code, p.stdout or p.stderr)
            self.assertEqual(json.loads(p.stdout)["status"], ("PASS", "FAIL", "ERROR")[code])
