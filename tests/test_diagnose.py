"""Independent analytic checks and linked design replay for counterfactual repairs."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import __version__, design
from mechrunbook.diagnose import rebuild, search, verify


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT/"examples/diagnose/study.json"


def example():
    return json.loads(EXAMPLE.read_bytes())


def simple():
    return dict(schema=1, source="Short calculation for a bounded domain",
                calculation=dict(schema=1, mode="engineering", requirements=dict(limit=5),
                                 inputs=dict(x=0, y=0, fixed=1),
                                 nodes=dict(total=dict(op="calc", args=dict(
                                     value="=$inputs.x + $inputs.y + $inputs.fixed"))),
                                 checks=dict(size=dict(actual="$total.value", cmp=">=",
                                                       limit="$requirements.limit", unit="mm"))),
                domains={k:dict(values=[0, 2, 4], unit="mm", scale=1, source="trial")
                         for k in ("x", "y")})


def invoke(*args, data=b"", code=0):
    p = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "diagnose", *args],
                       cwd=ROOT, input=data, capture_output=True, timeout=120)
    if p.returncode != code or p.stderr:
        raise AssertionError((p.returncode, p.stdout[:1000], p.stderr[:1000]))
    return json.loads(p.stdout)


class Search(unittest.TestCase):
    def test_full_domain_against_direct_calculation(self):
        s = example()
        r = search(s)
        self.assertEqual(s, example())
        self.assertEqual((r["version"], r["status"]), (__version__, "UNVERIFIED"))
        self.assertFalse(r["physical_cause_confirmed"])
        self.assertFalse(r["geometry_evaluated"])
        self.assertEqual(r["baseline"]["checks"]["reach"]["margin"], -5)
        self.assertEqual(len(r["trials"]), 35)
        self.assertEqual(len(r["order"]), 6)
        for row in r["trials"]:
            p = s["calculation"]["inputs"] | row["changes"]
            edge = p["start_mm"]+18+p["block_side_mm"]/2
            side = (p["deck_width_mm"]-p["block_side_mm"])/2
            deck = next(k for k in (72, 80, 100) if k/2-edge >= 5)
            self.assertEqual(row["checks"]["reach"]["margin"], edge-39)
            self.assertEqual(row["checks"]["side"]["margin"], side-5)
            self.assertEqual(row["checks"]["end_margin"]["margin"], deck/2-edge-5)
            self.assertEqual(row["status"] == "PASS", edge >= 39 and side >= 5)
        self.assertEqual(r["selected"], "T0015")
        self.assertEqual(r["changes"], dict(start_mm=13, deck_width_mm=26, block_side_mm=16))
        self.assertEqual(r["corrected"]["nodes"]["section"]["length_mm"], 100)

    def test_joint_intervention_and_secondary_fault(self):
        r = search(example())
        cause, = r["diagnosis"]
        self.assertEqual(cause["upstream_inputs"], ["block_side_mm", "start_mm"])
        self.assertEqual(cause["outside_dependency"], ["deck_thickness_mm", "deck_width_mm"])
        rows = {t["id"]:t for t in r["trials"]}
        for hypothesis in cause["hypotheses"]:
            self.assertEqual(hypothesis["outcome"], "CONTEXTUAL_RESOLUTION")
            a,b = hypothesis["contextual_pair"]
            self.assertEqual(rows[a]["checks"]["reach"]["status"], "FAIL")
            self.assertEqual(rows[b]["checks"]["reach"]["status"], "PASS")
        fault, = r["secondary"]
        self.assertEqual((fault["issue"], fault["differences"]), ("check:side", ["deck_width_mm"]))
        self.assertEqual(rows[fault["trial"]]["regressions"], ["check:side"])
        self.assertEqual(rows[fault["trial"]]["resolved"], ["check:reach"])

    def test_all_nodes_and_checks_recomputed(self):
        r = search(example())
        audit = r["revalidation"]
        self.assertEqual(audit["independent_nodes"], ["ratio"])
        self.assertEqual(set(audit["rechecked"]), set(r["baseline"]["nodes"]))
        self.assertEqual(r["corrected"]["reused"], [])
        self.assertEqual(audit["checks"]["travel"]["before"], audit["checks"]["travel"]["after"])
        for item in audit["checks"].values():
            self.assertEqual(item["before"]["limit"], item["after"]["limit"])
            self.assertEqual(item["after"]["status"], "PASS")

    def test_ties_and_minimal_sets(self):
        spec = simple()
        r = search(spec)
        self.assertEqual(r["selected"], "T0002")
        self.assertEqual(r["changes"], {"y":4})
        self.assertEqual([item["inputs"] for item in r["minimal_sets"]], [["y"], ["x"]])
        self.assertTrue(all(h["outcome"] == "SINGLE_RESOLUTION" for h in r["diagnosis"][0]["hypotheses"]))
        spec["domains"]["x"]["scale"] = 3
        self.assertEqual(search(spec)["changes"], {"x":4})

    def test_no_repair_in_finite_domain(self):
        spec = simple()
        spec["calculation"]["requirements"]["limit"] = 10
        r = search(spec)
        self.assertEqual((r["status"], r["stop"]), ("FAIL", "NO_REPAIR_IN_DOMAIN"))
        self.assertEqual(r["order"], [])
        self.assertIsNone(r["selected"])
        self.assertIsNone(r["corrected"])
        self.assertEqual(len(r["trials"]), 8)
        self.assertEqual(r["diagnosis"][0]["hypotheses"][1]["outcome"], "CHANGES_RESPONSE")

    def test_healthy_baseline_never_modified(self):
        spec = simple()
        spec["calculation"]["inputs"]["x"] = 4
        r = search(spec)
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["trials"], [])
        self.assertEqual(r["changes"], {})

    def test_ancestry_does_not_prove_effect(self):
        spec = simple()
        spec["calculation"]["nodes"]["total"]["args"]["value"] = "=$inputs.x*0 + $inputs.y"
        r = search(spec)
        self.assertEqual(r["diagnosis"][0]["hypotheses"][0]["outcome"], "NO_OBSERVED_EFFECT")

    def test_missing_reference_and_blocked_downstream(self):
        spec = simple()
        spec["calculation"]["nodes"]["total"]["args"]["value"] = "$inputs.unknown"
        r = search(spec)
        self.assertEqual(r["baseline"]["nodes"]["total"]["status"], "MISSING")
        self.assertEqual(r["baseline"]["checks"]["size"]["status"], "BLOCKED")
        self.assertEqual(r["diagnosis"][1]["upstream_inputs"], ["unknown"])
        self.assertEqual(r["diagnosis"][0]["hypotheses"], [])
        self.assertIsNone(r["corrected"])

    def test_invalid_intervention_and_successful_alternative(self):
        spec = simple()
        spec["calculation"]["nodes"]["total"]["args"]["value"] = "=12/($inputs.x-2)"
        r = search(spec)
        self.assertEqual(len(r["incomplete"]), 3)
        self.assertEqual(r["changes"], {"x":4})
        self.assertTrue(r["diagnosis"][0]["hypotheses"][0]["incomplete"])
        spec["calculation"]["requirements"]["limit"] = 100
        self.assertEqual(search(spec)["stop"], "INCOMPLETE")

    def test_immutable_model_and_input_pins(self):
        spec = simple()
        base = search(spec)
        self.assertEqual(base, search(json.loads(json.dumps(spec, sort_keys=True))))
        spec["calculation"]["inputs"]["x"] = 2
        revised = search(spec)
        self.assertNotEqual(base["search_sha256"], revised["search_sha256"])
        self.assertEqual(base["model_sha256"], revised["model_sha256"])
        spec["calculation"]["inputs"]["fixed"] = 2
        self.assertNotEqual(base["model_sha256"], search(spec)["model_sha256"])
        spec["calculation"]["checks"]["size"]["limit"] = "$inputs.x"
        with self.assertRaises(ValueError):
            search(spec)

    def test_course_scrubs_optional_prices_and_rejects_unexpected_terms(self):
        s = example()
        expected = search(s)
        s["calculation"]["nodes"]["stock"]["args"]["candidates"][0]["quote"] = {"ignored": "USD"}
        self.assertEqual(search(s), expected)
        for hidden in ("cost", "报价", "$200", "ＵＳＤ"):
            with self.subTest(hidden=hidden), self.assertRaises(ValueError):
                search(dict(s, source=hidden))
        s["calculation"]["checks"]["side"]["actual"] = "$inputs.price"
        with self.assertRaises(ValueError):
            search(s)

    def test_malformed_inputs(self):
        for patch in (dict(values=[1,2]), dict(values=[0,0]), dict(values=[0]), dict(values=[False,2]),
                      dict(scale=0), dict(scale=float("inf")), dict(source=" "), dict(unit=None)):
            s = simple()
            s["domains"]["x"].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                search(s)
        for patch in (dict(schema=True), dict(assembly={}), dict(source=None), dict(domains={}),
                      dict(domains={"limit":simple()["domains"]["x"]})):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                search(dict(simple(), **patch))

    def test_search_limits(self):
        s = simple()
        s["domains"]["fixed"] = deepcopy(s["domains"]["x"])
        for axis in s["domains"].values():
            axis["values"] = list(range(17))
        with self.assertRaises(ValueError):
            search(s)

    def test_cli_discovery_and_errors(self):
        tools = invoke("tools")
        r = invoke("search", tools["example"], code=3)
        self.assertEqual(r["search_sha256"], search(example())["search_sha256"])
        self.assertEqual(r, invoke("search", "-", data=EXAMPLE.read_bytes(), code=3))
        s = simple()
        s["calculation"]["requirements"]["limit"] = 42
        self.assertEqual(invoke("search", "-", data=json.dumps(s).encode(), code=1)["status"], "FAIL")
        for data in (b"[]", b'{"schema":1,"schema":1}', EXAMPLE.read_bytes().replace(b"39",b"39.00000000000000001")):
            self.assertEqual(invoke("search", "-", data=data, code=2)["status"], "ERROR")

    def test_pins_reject_stale_geometry_or_different_model_before_write(self):
        before = search(example())
        with TemporaryDirectory() as d:
            root = Path(d)/"run"
            for edit in ("geometry", "domain", "check", "source"):
                s = example()
                if edit == "geometry":
                    s["assembly"]["parts"]["Wheel"]["density_kg_m3"] = 7780
                elif edit == "domain":
                    s["domains"]["start_mm"]["scale"] = 1
                elif edit == "source":
                    s["source"] = "changed record"
                else:
                    s["calculation"]["requirements"]["min_reach_mm"] = 38
                with self.subTest(edit=edit), self.assertRaises(ValueError):
                    rebuild(s, out=root, expect_sha256=before["search_sha256"])
                self.assertFalse(root.exists())


@unittest.skipUnless(find_spec("OCP"), "optional OCP geometry")
class Geometry(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)/"trial"
        self.spec = example()

    def execute(self):
        return rebuild(self.spec, out=self.root, expect_sha256=search(self.spec)["search_sha256"])

    def test_verified_parts_sheets_and_bom(self):
        r = self.execute()
        self.assertTrue(r["verified"])
        self.assertEqual((r["status"],r["selected"]), ("UNVERIFIED", "T0015"))
        self.assertEqual(r["before"]["status"], "FAIL")
        self.assertEqual(r["after"]["status"], "PASS")
        self.assertEqual(r["before"]["requirements_sha256"],r["after"]["requirements_sha256"])
        impact = r["impact"]
        self.assertTrue(all(impact[k] for k in ("assembly_changed", "motion_changed", "bom_changed")))
        for key in ("Deck", "Block", "Wheel"):
            for field in ("solid_changed", "drawing_changed"):
                self.assertEqual(impact["parts"][key][field], key != "Wheel")
        expected_delta = (100*26*6 - 80*24*6 + (16**2 - 12**2)*7)*2700e-9
        self.assertAlmostEqual(impact["delta_mass_kg"], expected_delta)
        for folder in ("before", "after"):
            nested = design.verify(self.root/folder, expect_sha256=r[folder]["manifest_sha256"])
            self.assertTrue(nested["verified"])
            self.assertEqual(nested["status"], r[folder]["status"])

    def test_secondary_assembly_failure_triggers_fallback(self):
        self.spec["assembly"]["nodes"][2]["joint"]["limits"][1] = "=$inputs.deck_width_mm-9"
        r = self.execute()
        self.assertEqual(r["model_choice"], "T0015")
        self.assertEqual(r["selected"], "T0017")
        self.assertEqual(r["changes"]["deck_width_mm"], 28)
        self.assertEqual(r["trials"][0]["status"], "FAIL")
        self.assertEqual(design.verify(self.root/"rejected/T0015")["status"], "FAIL")

    def test_rebuild_limit_never_claims_exhaustion(self):
        self.spec["assembly"]["nodes"][2]["joint"]["limits"][1] = 17
        r = self.execute()
        self.assertEqual((r["status"], r["stop"], r["remaining"]), ("FAIL", "REBUILD_LIMIT", 2))
        self.assertTrue(r["verified"])
        self.assertIsNone(r["after"])
        self.assertIsNone(r["selected"])
        self.assertEqual(len(r["trials"]), 4)

    def test_tamper_extra_and_overwrite(self):
        result = self.execute()
        pin = result["manifest_sha256"]
        self.assertEqual(sha256((self.root/"manifest.json").read_bytes()).hexdigest(), pin)
        with self.assertRaises(FileExistsError):
            self.execute()
        with self.assertRaises(ValueError):
            verify(self.root, expect_sha256="0"*64)
        extra = self.root/"after"/"extra"
        extra.write_bytes(b"extra")
        with self.assertRaises(ValueError):
            verify(self.root, expect_sha256=pin)
        extra.unlink()
        file = self.root/"before/assembly/bom.csv"
        file.write_bytes((self.root/"after/assembly/bom.csv").read_bytes())
        with self.assertRaises(ValueError):
            verify(self.root, expect_sha256=pin)

    def test_cli_rebuild_and_pinned_replay(self):
        key = search(self.spec)["search_sha256"]
        r = invoke("rebuild",EXAMPLE,"--expect-sha256",key,"--out",self.root,code=3)
        v = invoke("verify",self.root,"--expect-sha256",r["manifest_sha256"],code=3)
        self.assertTrue(v["verified"])
        self.assertEqual(r["impact"], v["impact"])
        self.assertEqual(invoke("verify",self.root,"--expect-sha256","0"*64,code=2)["status"],"ERROR")
