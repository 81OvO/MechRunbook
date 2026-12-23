"""Recorded-motion checks only. Never invoke a native application."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from examples.sw.motion.fixture import generate
from mechrunbook import sw


EXAMPLES=Path(__file__).resolve().parents[1]/"examples/sw/motion"


class Drag(unittest.TestCase):
    def setUp(self):
        self.req=json.loads((EXAMPLES/"rack.json").read_bytes())
        self.data=generate(self.req)

    def fails(self,d,code):
        result=sw.drag_check(self.req,d)
        self.assertEqual(result["status"],"FAIL")
        self.assertIn(code,{issue["code"] for issue in result["issues"]})
        self.assertFalse(result["motion_verified"])
        self.assertFalse(result["engineering_release"])

    def test_nonzero_origin_offset_rigid_member_and_two_directions(self):
        for name in ("rack","rotary"):
            req=json.loads((EXAMPLES/(name+".json")).read_bytes())
            doc=generate(req)
            for source in ("synthetic","native_client"):
                doc["source"]=source
                r=sw.drag_check(req,doc)
                self.assertEqual((r["status"],r["violations"],r["checked_frames"]),("UNVERIFIED",0,30))
                self.assertFalse(r["motion_verified"])
                self.assertFalse(r["cad_started"])

    def test_drag_return_cannot_override_stationary_follower(self):
        # Exact input movement from zero to -28 degrees, no follower motion.
        src=self.data["original"]
        frames=dict(schema=1,plan_sha256=self.data["plan_sha256"],pivots_mm=self.data["pivots_mm"],
                    before=src["initial"]["poses"],after=deepcopy(src["initial"]["poses"]),delta_deg=-28)
        frames["after"]["Shaft"]=self.data["saved"]["poses"]["Shaft"]
        r=sw.motion_pair(self.req,frames)
        self.assertEqual(r["status"],"FAIL")
        self.assertAlmostEqual(r["measured_input_deg"],-28)
        self.assertAlmostEqual(r["by_part"]["Cam"]["rotation_deg"],28)
        self.assertAlmostEqual(r["by_part"]["Wheel"]["rotation_deg"],56)
        self.assertAlmostEqual(r["by_part"]["Rack"]["position_mm"],28/9)
        frames["after"]=self.data["saved"]["poses"]
        self.assertEqual(sw.motion_pair(self.req,frames)["status"],"UNVERIFIED")

    def test_opposing_subtolerance_offsets_break_a_rigid_joint(self):
        trace=self.data
        start=trace["original"]["initial"]
        step=trace["original"]["steps"][0]
        for stage in ("held","released","rebuilt"):
            for name,sign in (("Shaft",1),("Cam",-1)):
                step[stage]["poses"][name][11]+=sign*.000008
                step[stage]["witness_mm"][name][2]+=sign*.008
        self.fails(trace,"rigid_relative_drift")
        pair=dict(schema=1,plan_sha256=trace["plan_sha256"],pivots_mm=trace["pivots_mm"],
                  before=start["poses"],after=step["released"]["poses"],delta_deg=20)
        record=sw.motion_pair(self.req,pair)
        self.assertEqual(record["status"],"FAIL")
        self.assertAlmostEqual(record["by_part"]["Cam"]["position_mm"],.016)
        self.assertEqual(record["issues"][0]["code"],"rigid_relative_drift")

    def test_api_only_does_not_decide_client_behavior(self):
        d = dict(self.data,source="drag_api")
        r = sw.drag_check(self.req,d)
        self.assertEqual((r["status"],r["violations"]),("UNVERIFIED",0))
        d["saved"]["poses"]["Cam"][11]+=.001
        r = sw.drag_check(self.req,d)
        self.assertEqual((r["status"],r["record_status"]),("UNVERIFIED","FAIL"))
        self.assertIn("该接口未验证",r["assessment"])
        self.assertFalse(r["within_checked_limits"])
        pair=dict(schema=1,source="drag_api",plan_sha256=d["plan_sha256"],pivots_mm=d["pivots_mm"],
                  before=d["original"]["initial"]["poses"],after=d["saved"]["poses"],delta_deg=-28)
        r=sw.motion_pair(self.req,pair)
        self.assertEqual((r["status"],r["record_status"]),("UNVERIFIED","FAIL"))
        with self.assertRaises(ValueError):
            sw.motion_pair(self.req,dict(pair,source="unknown"))

    def test_cannot_accept_macro(self):
        for k,v,why in [("corrections",True,"forced_motion"),("macro_driven",True,"forced_motion"),
                        ("save_ok",False,"save_or_close_not_demonstrated"),
                        ("closed",False,"save_or_close_not_demonstrated")]:
            self.fails(dict(self.data,**{k:v}),why)

    def test_retention_each_stage(self):
        for session in ("original","relocated"):
            for which in ("held","released","rebuilt"):
                d=deepcopy(self.data)
                d[session]["steps"][0][which]["poses"]["Cam"][11]+=.001
                self.fails(d,"retention_failure")
        self.data["saved"]["poses"]["Wheel"][10]+=.001
        self.fails(self.data,"retention_failure")

    def test_prove_moving_inputs_with_independent_observations(self):
        d=self.data
        d["relocated"]["steps"][0]["held"]["witness_mm"]["Shaft"][0]+=.1
        self.fails(d,"measurement_disagreement")
        d["relocated"]["steps"][0]["held"]=d["saved"]
        self.fails(d,"input_missed")

    def test_locking_dof_and_floating_components(self):
        for k,v,why in [("fixed",["Base","Wheel"],"fixed_set"),("fixed",[],"fixed_set"),
                        ("dof",0,"constraint_failure"),("dof",2,"constraint_failure"),
                        ("mate_errors",["Overdefined"],"constraint_failure"),
                        ("free_components",["Cam"],"constraint_failure")]:
            d=deepcopy(self.data)
            d["original"]["initial"][k]=v
            self.fails(d,why)

    def test_wrong_reopen_configuration_and_paths(self):
        for k,v,why in [("path","c:/first/RackDrive.SLDASM","relocation_or_identity_failure"),
                        ("path","C:/FIRST/test/RackDrive.SLDASM","relocation_or_identity_failure"),
                        ("bundle_sha256","b"*64,"relocation_or_identity_failure"),
                        ("configuration","Other","relocation_or_identity_failure"),
                        ("local_references",False,"foreign_references")]:
            d=deepcopy(self.data)
            d["relocated"][k]=v
            self.fails(d,why)
        for path in ("C:/First/../First/RackDrive.SLDASM","C:/FIRST./RackDrive.SLDASM","//server/a/RackDrive.SLDASM"):
            self.data["relocated"]["path"]=path
            with self.assertRaises(ValueError):
                sw.drag_check(self.req,self.data)

    def test_overtravel_and_missing_limit(self):
        d=self.data
        d["original"]["steps"][1]["command_deg"]=40
        self.fails(d,"incomplete_bidirectional_or_limit_test")
        d["original"]["steps"][1]["held"]["poses"]["Rack"][9]=.080
        self.fails(d,"linear_stop_overrun")

    def test_valid_storage_format_required(self):
        for k,val in [(0,True),(0,float("nan")),(8,-1),(12,0),(15,1)]:
            d=deepcopy(self.data)
            d["saved"]["poses"]["Rack"][k]=val
            with self.assertRaises(ValueError):
                sw.drag_check(self.req,d)
        del self.data["saved"]["poses"]["Shaft"]
        with self.assertRaises(ValueError):
            sw.drag_check(self.req,self.data)

    def test_detect_slip_drift_and_bad_status(self):
        for name,code in (("Base","base_drift"),("Shaft","axis_drift"),("Wheel","linkage_or_drift")):
            d=deepcopy(self.data)
            d["relocated"]["initial"]["poses"][name][9]+=.001
            self.fails(d,code)
        for flag in ("end_ok","rebuild_ok"):
            d=deepcopy(self.data)
            d["original"]["steps"][0][flag]=False
            self.fails(d,"release_or_rebuild_error")

    def test_snapshot_and_changed_design_never_qualify(self):
        for req in (dict(self.req,mode="snapshot",name="Example_snapshot"),
                    dict(self.req,angle_tol_deg=.1)):
            with self.assertRaises(ValueError):
                sw.drag_check(req,self.data)

    def test_undersampled_transmission_rejected(self):
        req=json.loads((EXAMPLES/"rotary.json").read_bytes())
        d=generate(req)
        req["parts"][-1]["ratio"]=-10
        d["plan_sha256"]=sw.motion_plan(req)["plan_sha256"]
        with self.assertRaisesRegex(ValueError,"undersampled"):
            sw.drag_check(req,d)

    def test_cli_receipt_failure_and_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"motion"
            base=[sys.executable,"-B","-S","-m","mechrunbook","sw"]
            def cli(cmd,rc):
                p=subprocess.run(base+cmd,capture_output=True,timeout=20)
                self.assertEqual(p.returncode,rc,p.stdout)
                return json.loads(p.stdout)
            args=["motion-plan",EXAMPLES/"rack.json","--out",target]
            out=cli(args,0)
            self.assertEqual(out["plan_sha256"],json.loads((target/"motion.json").read_bytes())["plan_sha256"])
            cli(args,2)
            evidence=Path(tmp)/"evidence.json"
            args=["drag-check",EXAMPLES/"rack.json","--trace",evidence]
            for code in (3,1,2):
                evidence.write_text(json.dumps(self.data),encoding="utf8")
                cli(args,code)
                if code==3:
                    self.data["macro_driven"]=True
                elif code==1:
                    del self.data["saved"]
