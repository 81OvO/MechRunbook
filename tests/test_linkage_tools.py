"""Offline regression tests. Never open live assemblies or submit a solver job."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from examples.sw.linkage.fixture import generate
from mechrunbook import sw


CASES = Path(__file__).resolve().parents[1]/"examples/sw/linkage"


class LoopEvidence(unittest.TestCase):
    def setUp(self):
        self.req = json.loads((CASES/"slider.json").read_bytes())
        self.doc = generate(self.req)

    def fails(self,doc,why):
        result = sw.linkage_check(self.req,doc)
        self.assertEqual(result["status"],"FAIL")
        self.assertIn(why,{x["code"] for x in result["issues"]})
        self.assertFalse(result["motion_verified"] or result["engineering_release"])

    def test_real_and_synthetic_labels_cannot_verify_motion(self):
        for name in ("slider","rocker"):
            req = json.loads((CASES/(name+".json")).read_bytes())
            trace = generate(req)
            for source in ("synthetic","native_client","drag_api"):
                r = sw.linkage_check(req,dict(trace,source=source))
                self.assertEqual((r["checked_frames"],r["violations"],r["status"]),(69,0,"UNVERIFIED"))
                self.assertEqual(r["sessions"]["original"]["full_turn_directions"],[1])
                self.assertEqual(r["sessions"]["relocated"]["full_turn_directions"],[-1])
                self.assertLess(r["maximum_errors"]["joint_mm"],1e-10)
                self.assertFalse(r["motion_verified"] or r["provenance_verified"])

    def test_frozen_output_even_with_success_return(self):
        for name,k in (("slider","Slider"),("rocker","Rocker")):
            req = json.loads((CASES/(name+".json")).read_bytes())
            trace = generate(req)
            origin = trace["original"]["initial"]
            for stage in ("held","released","rebuilt"):
                for field in ("poses","witness_mm"):
                    trace["original"]["steps"][0][stage][field][k] = origin[field][k]
            for source,status in (("native_client","FAIL"),("drag_api","UNVERIFIED")):
                r = sw.linkage_check(req,dict(trace,source=source))
                self.assertEqual((r["status"],r["record_status"]),(status,"FAIL"))
                self.assertIn("joint_mismatch",{x["code"] for x in r["issues"]})
                self.assertGreater(r["maximum_errors"]["joint_mm"],1)

    def test_nonzero_motion_and_reversal(self):
        d = self.doc
        del d["original"]["steps"][5]
        self.fails(d,"incomplete_full_turn_or_reversal")
        d["original"]["steps"][0]["command_deg"] = 360
        with self.assertRaises(ValueError):
            sw.linkage_check(self.req,d)

    def test_subthreshold_world_errors_separate_pins(self):
        f = self.doc["original"]["initial"]
        for k,sgn in (("Crank",1),("Rod",-1)):
            f["poses"][k][11] += sgn*8e-6
            f["witness_mm"][k][2] += sgn*.008
        self.fails(self.doc,"joint_mismatch")
        self.assertAlmostEqual(sw.linkage_check(self.req,self.doc)["maximum_errors"]["joint_mm"],.016)

    def test_forced_and_incomplete(self):
        for k in ("corrections","macro_driven"):
            self.fails(dict(self.doc,**{k:True}),"forced_motion")
        for k in ("closed","save_ok"):
            self.fails(dict(self.doc,**{k:False}),"save_or_close_not_demonstrated")
        for field,bad in (("fixed",["Base","Crank"]),("dof",0),("dof",2),
                          ("mate_errors",["redundant"]),("free_components",["Slider"])):
            d = deepcopy(self.doc)
            d["saved"][field] = bad
            self.fails(d,"fixed_set" if field=="fixed" else "constraint_failure")

    def test_release_rebuild_and_identity(self):
        for stage in ("released","rebuilt"):
            d = deepcopy(self.doc)
            d["original"]["steps"][0][stage] = d["original"]["initial"]
            self.fails(d,"retention_failure")
        for field,bad in (("bundle_sha256","b"*64),("configuration","B"),
                          ("path","C:/First/SliderCrank.SLDASM")):
            d = deepcopy(self.doc)
            d["relocated"][field] = bad
            self.fails(d,"relocation_or_identity_failure")
        self.doc["relocated"]["initial"]["witness_mm"]["Rod"][2] += 1
        self.fails(self.doc,"measurement_disagreement")

    def test_large_design_witnesses_use_mm(self):
        req = dict(self.req,parameters={"crank":[2e8,"mm"],"rod":[8e8,"mm"]})
        self.assertEqual(sw.linkage_check(req,generate(req))["violations"],0)

    def test_bad_data(self):
        for doc in (dict(self.doc,source="api"),dict(self.doc,schema=True),
                    dict(self.doc,plan_sha256="0"*64),dict(self.doc,pivots_mm={})):
            with self.assertRaises(ValueError):
                sw.linkage_check(self.req,doc)
        self.doc["original"]["initial"]["witness_mm"]["Rod"] = [25,0,0]
        with self.assertRaises(ValueError):
            sw.linkage_check(self.req,self.doc)

    def test_cli_and_new_output(self):
        def cli(code,*args):
            r = subprocess.run([sys.executable,"-B","-S","-m","mechrunbook","sw",*args],
                               capture_output=True,timeout=20)
            self.assertEqual(r.returncode,code,r.stdout)
            return json.loads(r.stdout)
        case = CASES/"slider.json"
        pose = cli(0,"linkage-pose",case,"--phase","-270")
        self.assertAlmostEqual(pose["output"],28.17541634481458)
        self.assertEqual(pose["output_unit"],"mm")
        cli(2,"linkage-pose",case,"--phase","nan")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)/"view new"
            view = cli(0,"linkage-view",case,"--out",target)
            self.assertEqual(view["plan_sha256"],pose["plan_sha256"])
            page = Path(view["artifact"]).read_text(encoding="utf8")
            self.assertIn("onpointermove",page)
            self.assertNotIn("https://",page)
            cli(2,"linkage-view",case,"--out",target)
            file = Path(tmp)/"trace.json"
            self.doc["saved"]["dof"] = 0
            for src,code in (("synthetic",1),("drag_api",3),("fake",2)):
                file.write_text(json.dumps(dict(self.doc,source=src)),encoding="utf-8")
                cli(code,"linkage-check",case,"--trace",file)
