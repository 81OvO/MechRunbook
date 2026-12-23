"""Automatic planning, conservative repairs and invalid-input handling. No CAD."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mechrunbook.sw import (mate_autofix, mate_catalog, mate_compose, mate_diagnose,
                            mate_patch, mate_plan, mate_resolve)
from mechrunbook.sw.mate_compose import _job_id
from mechrunbook.sw import mate_planner as planner


BASE = Path(__file__).resolve().parents[1]
EX = BASE/"examples"/"sw"/"mates"


def read(path):
    return path_to_data(path.read_bytes())


def path_to_data(value):
    return json.loads(value.decode("utf-8-sig"))


def load(name):
    return read(EX/(name+".json"))


def dump(path,value):
    path.write_text(json.dumps(value,allow_nan=False),encoding="utf-8")
    return path


def invoke(*args,code=0,stdin=None):
    cmd = [sys.executable,"-B","-S","-X","utf8","-m","mechrunbook","sw",*map(str,args)]
    result = subprocess.run(cmd,cwd=BASE,input=stdin,capture_output=True,timeout=35)
    if result.returncode!=code or result.stderr:
        raise AssertionError((result.returncode,result.stdout[:1000],result.stderr[:1000]))
    data = path_to_data(result.stdout)
    assert data["operation"]==args[0] and data["native_status"]=="NOT_RUN"
    if code==2:
        assert data["status"]=="ERROR" and data["error"]["message"]
    else:
        assert data["cad_started"] is False and data["engineering_release"] is False
    return data


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.source = load("joints/gear-discover")
        self.intent = load("joints/gear-intent")

    def test_infer_without_joint_rules(self):
        for tag,count in (("gear",5),("guide",3),("rocker",7),("laminated",4)):
            with self.subTest(tag=tag):
                source = dict(load(tag),operation="discover",mates=[])
                intent = load("diagnostics/"+tag)
                data = mate_plan(source,intent)
                self.assertEqual(data["status"],"DRAFT")
                self.assertEqual(data["diagnosis"]["instantaneous_dof"],1)
                self.assertEqual(len(data["ordered_mates"]),count)
                self.assertEqual(data["bindings"],mate_resolve(data["request"],mate_catalog(source))["bindings"])
                self.assertEqual(mate_diagnose(data["request"],intent)["status"],"OK")
                for key in ("motion_verified","native_direction_verified","client_drag_verified","cad_verified",
                            "full_travel_verified","engineering_release","references_verified","optimality_proven"):
                    self.assertFalse(data[key])
                kinds = [r["kind"] for r in data["request"]["mates"]]
                if tag=="rocker":
                    self.assertEqual(kinds.count("concentric"),4)
                    self.assertNotIn("gear",kinds)
                if tag=="laminated":
                    self.assertEqual(kinds.count("concentric_locked"),1)
                if tag=="guide":
                    self.assertEqual(data["request"]["mates"][-1]["id"],"Travel")
                    self.assertEqual(data["plane_offsets"][0]["signed_offset_mm"],-20)
                    self.assertFalse(data["plane_offsets"][0]["job_direction_verified"])

    def test_same_file_two_occurrences_and_catalog_order(self):
        catalog = mate_catalog(self.source)
        a = mate_plan(self.source,self.intent,catalog=catalog)
        catalog["faces"].reverse()
        b = mate_plan(self.source,self.intent,catalog=catalog)
        self.assertEqual(a["request"],b["request"])
        self.assertEqual(a["bindings"],b["bindings"])
        gear = a["bindings"][-1]
        self.assertEqual(gear["a"]["file"],gear["b"]["file"])
        self.assertEqual([gear[k]["instance"] for k in ("a","b")],["Input","Output"])
        self.assertEqual(a["support_rank"],10)
        self.assertEqual(a["target_rank"],11)

    def test_rotated_renamed_reordered_occurrences(self):
        def transform(p):
            x,y,z = p
            return [x+43,-z+11,y-7]
        for item,new_id in zip(self.source["instances"],("Housing","Drive","Result")):
            item.update(id=new_id,origin_mm=transform(item["origin_mm"]),rotation=[1,0,0,0,0,1,0,-1,0])
        self.source["instances"].reverse()
        self.source["base"] = self.intent["base"] = "Housing"
        for entry,new_id in zip(self.intent["inputs"]+self.intent["followers"],("Drive","Result")):
            entry.update(instance=new_id,point_mm=transform(entry["point_mm"]),axis=[0,-1,0])
        self.intent["followers"][0]["gains"]=[3/7]
        result = mate_plan(self.source,self.intent)
        gear = result["request"]["mates"][-1]
        self.assertEqual([gear["a"]["instance"],gear["b"]["instance"]],["Drive","Result"])
        self.assertEqual((gear["numerator"],gear["denominator"],gear["reverse"]),(3,7,1))

    def test_independent_inputs_never_coupled(self):
        second = self.intent["followers"].pop()
        second.pop("gains")
        self.intent["inputs"].append(second)
        data = mate_plan(self.source,self.intent)
        self.assertEqual(data["diagnosis"]["instantaneous_dof"],2)
        self.assertEqual(len(data["ordered_mates"]),4)
        self.assertNotIn("gear",{r["kind"] for r in data["candidates"]})

    def test_several_paths_rejected(self):
        data = mate_plan(load("planner/ambiguous-discover"),load("planner/ambiguous-intent"))
        self.assertEqual((data["status"],data["reason"]),("FAIL","ambiguous_transmission"))
        self.assertEqual(len(data["alternatives"]),3)
        self.assertIsNone(data["request"])

    def test_coincident_catalog_entities_rejected(self):
        catalog = mate_catalog(self.source)
        first = next(f for f in catalog["faces"] if f["instance"]=="Input" and f["surface"]=="cylinder")
        catalog["faces"].append(dict(first,key="AnotherCopy"))
        data = mate_plan(self.source,self.intent,catalog=catalog)
        self.assertEqual((data["status"],data["reason"]),("FAIL","ambiguous_geometry"))
        self.assertTrue(data["alternatives"])

    def test_loss_of_bearing_cannot_be_hidden_by_gear(self):
        self.source["parts"][0]["plate"]["holes"].pop()
        result = mate_plan(self.source,self.intent)
        self.assertEqual((result["status"],result["reason"]),("FAIL","unresolved_motion"))
        self.assertIn("underconstrained",{r["code"] for r in result["diagnosis"]["issues"]})
        self.assertNotIn("gear",{row["kind"] for row in result["candidates"]})

    def test_wrong_axis_rate_or_rigid_partner(self):
        self.intent["followers"][0]["point_mm"][0]+=1
        self.assertEqual(mate_plan(self.source,self.intent)["status"],"FAIL")
        self.intent = load("joints/gear-intent")
        self.intent["followers"][0]["gains"]=[-1e-6]
        self.assertEqual(mate_plan(self.source,self.intent)["status"],"FAIL")
        self.intent = load("joints/gear-intent")
        self.intent["rigid_pairs"]=[["Input","Output"]]
        self.assertEqual(mate_plan(self.source,self.intent)["status"],"FAIL")

    def test_discovery_intent_schema_and_digests(self):
        for source in (dict(self.source,foreign=True),dict(self.source,mates=[{}]),load("gear")):
            with self.assertRaises(ValueError):
                mate_plan(source,self.intent)
        with self.assertRaises(ValueError):
            mate_plan(self.source,dict(self.intent,followers=[]))
        with self.assertRaises(ValueError):
            mate_plan(self.source,self.intent,catalog=dict(mate_catalog(self.source),job_sha256="0"*64))
        with self.assertRaises(ValueError):
            mate_autofix(dict(load("gear"),mates=[None]),self.intent)

    def test_explicit_budgets(self):
        for name,reason in (("MAX_BODIES","instance_budget"),("MAX_CANDIDATES","candidate_budget")):
            with patch.object(planner,name,1):
                result = mate_plan(self.source,self.intent)
                self.assertEqual(result["reason"],reason)
                self.assertIsNone(result["request"])


class AutoFixTests(unittest.TestCase):
    def setUp(self):
        self.intent = load("joints/gear-intent")

    def test_each_single_missing_constraint(self):
        for tag in ("gear","guide","rocker"):
            request = load(tag)
            intent = load("diagnostics/"+tag)
            for i,row in enumerate(request["mates"]):
                with self.subTest(tag=tag,id=row["id"]):
                    source = deepcopy(request)
                    source["mates"].pop(i)
                    data = mate_autofix(source,intent)
                    self.assertEqual((data["status"],data["changes"]),("DRAFT",1))
                    self.assertEqual(len(data["patch"]["add"]),1)
                    self.assertEqual(data["request"]["mates"][:-1],source["mates"])
                    self.assertTrue(data["patch_replayable"])
                    self.assertEqual(mate_patch(source,data["patch"])["request"],data["request"])
                    if tag=="rocker":
                        self.assertNotIn("gear",{r["kind"] for r in data["candidates"]})

    def test_signed_parameters_and_original_objects_preserved(self):
        for tag in ("gear-ratio","gear-reverse"):
            source = load("diagnostics/cases/"+tag)
            original = deepcopy((source,self.intent))
            data = mate_autofix(source,self.intent)
            self.assertEqual(data["before"]["status"],"FAIL")
            self.assertEqual(data["diagnosis"]["status"],"OK")
            self.assertEqual(data["changes"],1)
            self.assertTrue(data["patch_replayable"])
            row = data["patch"]["replace"][0]
            self.assertEqual((row["id"],row["reverse"]),("Transmission",0))
            self.assertEqual(row["numerator"]/row["denominator"],2)
            data["request"]["mates"][0]["id"]="Edited"
            row["a"]["instance"]="Edited"
            self.assertEqual((source,self.intent),original)

    def test_duplicate_keeps_first_id_but_requires_rebuild(self):
        source = load("planner/duplicate-gear")
        data = mate_autofix(source,self.intent)
        self.assertEqual(data["patch"]["remove"],["ExtraAxis"])
        self.assertEqual(data["request"],load("gear"))
        self.assertFalse(data["patch_replayable"])
        with self.assertRaises(ValueError):
            mate_patch(source,data["patch"])

    def test_parallel_off_axis_hole_is_replaced_on_the_same_occurrence(self):
        source = load("gear")
        source["mates"][-1]["a"]["point_mm"][0] = 25
        data = mate_autofix(source,self.intent)
        self.assertEqual(data["changes"],1)
        self.assertEqual(data["unchanged"],[m["id"] for m in source["mates"][:-1]])
        replacement = data["patch"]["replace"][0]
        self.assertEqual(replacement["id"],"Transmission")
        self.assertEqual(replacement["a"]["instance"],"Input")
        self.assertEqual(replacement["a"]["point_mm"][:2],[5,5])
        self.assertEqual(replacement["b"],source["mates"][-1]["b"])
        self.assertEqual(mate_patch(source,data["patch"])["request"],data["request"])

    def test_two_independent_corrections(self):
        source = load("joints/gear-wrong")
        source["mates"].pop(1)
        data = mate_autofix(source,self.intent)
        self.assertEqual(data["changes"],2)
        self.assertEqual(data["patch"]["replace"][0]["id"],"Transmission")
        self.assertEqual(data["patch"]["add"][0]["kind"],"coincident")
        self.assertEqual(mate_patch(source,data["patch"])["request"],data["request"])
        data = mate_autofix(load("diagnostics/cases/laminated-grounded"),load("diagnostics/laminated"))
        self.assertEqual(data["changes"],2)
        self.assertEqual(data["diagnosis"]["status"],"OK")

    def test_fix_existing_rack_and_worm_coefficients_only(self):
        for tag,kind in (("transmission","rack_pinion"),("radial_train","worm_gear")):
            with self.subTest(tag=tag):
                source = mate_compose(load(tag+"/discover"),load(tag+"/plan"))["request"]
                row = next(s for s in source["mates"] if s["kind"]==kind)
                prior = deepcopy(row)
                row["reverse"]=1-row["reverse"]
                data = mate_autofix(source,load(tag+"/intent"))
                self.assertEqual(data["patch"]["replace"],[prior])
                self.assertEqual(data["changes"],1)
                self.assertFalse(data["native_direction_verified"])

    def test_keep_explicit_limit_datum(self):
        source = load("guide")
        source["mates"][-1]["max_mm"] = 57
        data = mate_autofix(source,load("diagnostics/guide"))
        self.assertEqual(data["patch"]["replace"],[load("guide")["mates"][-1]])
        self.assertEqual(data["changes"],1)

    def test_no_change_has_no_replayable_patch(self):
        source = load("gear")
        data = mate_autofix(source,self.intent)
        self.assertEqual(data["request"],source)
        self.assertEqual((data["changes"],data["branch"]),(0,"unchanged"))
        self.assertFalse(data["patch_replayable"])

    def test_ambiguous_repair_yields_no_patch(self):
        source = load("laminated")
        source["mates"].pop(0)
        data = mate_autofix(source,load("diagnostics/laminated"))
        self.assertEqual((data["status"],data["reason"]),("FAIL","ambiguous_repair"))
        self.assertGreater(len(data["alternatives"]),1)
        self.assertIsNone(data["patch"])

    def test_trial_exhaustion_and_unreachable_case(self):
        with patch.object(planner,"MAX_TRIALS",1):
            data = mate_autofix(load("joints/gear-wrong"),self.intent)
            self.assertEqual(data["reason"],"trial_budget")
            self.assertIsNone(data["patch"])
        source = dict(load("gear"),mates=[])
        data = mate_autofix(source,self.intent)
        self.assertEqual((data["status"],data["reason"]),("FAIL","no_bounded_repair"))


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root/"out"
        self.plan = ["mate-plan",EX/"joints/gear-discover.json","--intent",EX/"joints/gear-intent.json"]
        self.fix = ["mate-autofix",EX/"planner/missing-gear.json","--intent",EX/"joints/gear-intent.json"]

    def test_cli_job_written_once_and_patch_roundtrip(self):
        for cli in (self.plan,self.fix):
            out = self.root/cli[0]
            data = invoke(*cli,"--out",out)
            self.assertEqual(data["status"],"PREPARED")
            self.assertEqual(read(out/"request.json"),data["request"])
            self.assertEqual(read(out/"report.json"),data)
            job = Path(data["prepared"]["artifact"])
            self.assertEqual(job,out/"job"/"job.json")
            self.assertEqual(sha256(job.read_bytes()).hexdigest(),data["prepared"]["job_sha256"])
            if cli==self.fix:
                self.assertEqual(mate_patch(read(cli[1]),read(out/"patch.json"))["request"],data["request"])
            previous = job.read_bytes()
            invoke(*cli,"--out",out,code=2)
            self.assertEqual(job.read_bytes(),previous)

    def test_cli_stdin_draft_and_failure_atomicity(self):
        data = invoke("mate-plan","-",*self.plan[2:],stdin=self.plan[1].read_bytes())
        self.assertEqual(data["status"],"DRAFT")
        bad = self.root/"missing"/"result"
        data = invoke("mate-plan",EX/"planner/ambiguous-discover.json","--intent",EX/"planner/ambiguous-intent.json",
                      "--out",bad,code=1)
        self.assertEqual(data["reason"],"ambiguous_transmission")
        invoke(*self.fix,"--catalog",dump(self.root/"bad.json",None),"--out",bad,code=2)
        invoke("mate-autofix",self.plan[1],*self.plan[2:],"--out",bad,code=2)
        self.assertFalse(bad.parent.exists())

    def test_imported_catalog_requires_matching_source_and_bytes(self):
        folder = self.root/"parts"
        folder.mkdir()
        request = load("joints/gear-discover")
        catalog = mate_catalog(request)
        request["source_dir"]=folder.name
        for item in request["parts"]:
            item.pop("plate")
            content = ("fixture "+item["file"]).encode()
            (folder/item["file"]).write_bytes(content)
            item["sha256"] = sha256(content).hexdigest()
        catalog["job_sha256"] = _job_id(request)
        self.plan[1] = dump(self.root/"input.json",request)
        invoke(*self.plan,"--out",self.out,code=2)
        self.plan.extend(["--catalog",dump(self.root/"catalog.json",catalog)])
        invoke(*self.plan,"--out",folder/"bad",code=2)
        self.assertFalse((folder/"bad").exists())
        data = invoke(*self.plan,"--out",self.out)
        self.assertEqual(data["prepared"]["imported"],2)
        self.assertNotIn("source_dir",read(self.out/"job"/"job.json"))
        self.assertEqual(data["request"]["source_dir"],str(folder))
        (folder/"ShortBar.SLDPRT").write_bytes(b"changed")
        failure = invoke(*self.plan,"--out",self.root/"bad",code=2)
        self.assertIn("digest mismatch",failure["error"]["message"])
        self.assertFalse((self.root/"bad").exists())


if __name__=="__main__":
    unittest.main(verbosity=2)
