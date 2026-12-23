"""Offline only. Fixture bytes test staging integrity, never CAD validity."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook.sw import mate_catalog, mate_scan, mate_build, mate_repair, mate_from_receipt
from mechrunbook.sw.mate_compose import _job_id
from mechrunbook.sw.mate_edit import validate_edit
from mechrunbook.sw.mate_joints import Catalog, _equivalent, plan_jobs

BASE = Path(__file__).resolve().parents[1]
EX = BASE/"examples/sw/mates/joints"


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def fixture(name):
    return load(EX/(name+".json"))


def dump(path,value):
    path.write_text(json.dumps(value,allow_nan=False),encoding="utf-8")
    return path


def invoke(*args,code=0):
    cmd = [sys.executable,"-B","-S","-X","utf8","-m","mechrunbook","sw","mate-"+args[0],*map(str,args[1:])]
    p = subprocess.run(cmd,cwd=BASE,capture_output=True,text=True,timeout=35)
    if p.returncode!=code or p.stderr:
        raise AssertionError((p.returncode,p.stdout[:1000],p.stderr[:1000]))
    data = json.loads(p.stdout)
    assert data["operation"]=="mate-"+args[0] and data["native_status"]=="NOT_RUN"
    if code==2:
        assert data["status"]=="ERROR" and data["error"]["message"]
    else:
        assert data["cad_started"] is False and data["engineering_release"] is False
    return data


def converted(plan):
    """Translate selectors of an existing named mate plan into search hints."""
    rules = []
    for step in plan["mates"]:
        row = {k:v for k,v in step.items() if k not in ("a","b","seat_a","seat_b")}
        hints = {}
        for role in ("a","b","seat_a","seat_b"):
            if role not in step:
                continue
            ent = plan["entities"][step[role]]
            if role in ("a","b"):
                row[role] = ent["instance"]
            hints[role] = {p:v for p,v in ent.items() if p not in ("instance","surface")}
        row["hints"] = hints
        if "reverse" in row:
            row["reverse"] = "auto"
        rules.append(row)
    return dict(schema=1,joints=rules)


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.source = fixture("gear-discover")
        self.rules = fixture("gear-rules")
        self.intent = fixture("gear-intent")
        self.catalog = mate_catalog(self.source)
        self.job = fixture("gear-wrong")

    def plan(self):
        return plan_jobs(self.source,self.rules,self.intent,catalog=self.catalog)

    def test_public_draft_api(self):
        original = deepcopy((self.source,self.rules,self.intent,self.job))
        scan = mate_scan(self.source,between=["Base","Input"])
        self.assertEqual(scan["tool"],"sw mate-scan")
        self.assertEqual(len(scan["pairs"]),1)
        with self.assertRaises(ValueError):
            mate_scan(self.source,between="AB")
        build = mate_build(self.source,self.rules,self.intent)
        repair = mate_repair(self.job,fixture("gear-repair"),self.intent)
        self.assertEqual(build["status"],"DRAFT")
        self.assertEqual(repair["status"],"DRAFT")
        self.assertEqual(repair["patch"]["replace"][0]["id"],"Transmission")
        self.assertEqual(build["request"]["mates"][-1]["reverse"],0)
        repair["request"]["mates"][0]["id"]="Changed"
        self.assertEqual((self.source,self.rules,self.intent,self.job),original)

    def test_all_examples_and_standard_trains(self):
        for tag,count in (("gear",5),("guide",3),("rocker",7)):
            with self.subTest(tag=tag):
                report,request,_ = plan_jobs(*(fixture(tag+"-"+s) for s in ("discover","rules","intent")))
                self.assertEqual(len(request["mates"]),count)
                self.assertEqual(report["diagnosis"]["instantaneous_dof"],1)
                self.assertEqual(len(report["bindings"]),count)
        for tag,count in (("transmission",12),("cam_train",25),("radial_train",30)):
            with self.subTest(tag=tag):
                folder = BASE/"examples"/"sw"/"mates"/tag
                report,request,_ = plan_jobs(load(folder/"discover.json"),converted(load(folder/"plan.json")),
                                              load(folder/"intent.json"))
                self.assertEqual(len(request["mates"]),count)
                self.assertEqual(report["diagnosis"]["instantaneous_dof"],1)
                self.assertIs(report["native_direction_verified"],False)

    def test_occurrence_selection(self):
        selector = self.rules["joints"][0]["b"]
        selector.pop("origin_mm")
        with self.assertRaisesRegex(ValueError,"found 2"):
            self.plan()
        selector["origin_mm"] = [0,0,6]
        with self.assertRaisesRegex(ValueError,"found 0"):
            self.plan()

    def test_wrong_catalog(self):
        for key,value in (("job_sha256","0"*64),("schema",True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                Catalog(self.source,dict(self.catalog,**{key:value}))
        face = self.catalog["faces"][0]
        for key,value in (("file","Other.SLDPRT"),("instance","Missing"),("area_mm2",0)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                Catalog(self.source,dict(self.catalog,faces=[dict(face,**{key:value})]+self.catalog["faces"][1:]))

    def test_missing_or_ambiguous_face(self):
        original = self.catalog["faces"]
        key = next(f for f in original if f["instance"]=="Input" and f["key"]=="stock_0")
        self.catalog["faces"] = [f for f in original if f is not key]
        with self.assertRaisesRegex(ValueError,"no compatible"):
            self.plan()
        self.catalog["faces"] = original+[deepcopy(key)]
        with self.assertRaisesRegex(ValueError,"duplicate entity"):
            self.plan()
        self.catalog["faces"][-1]["key"] = "same_geometry"
        with self.assertRaisesRegex(ValueError,"ambiguous"):
            self.plan()
        self.rules["joints"][0]["hints"] = {"b":{"key":key["key"]}}
        with self.assertRaisesRegex(ValueError,"2 native references"):
            self.plan()

    def test_gear_requires_actual_rotation_axes(self):
        row = self.rules["joints"][-1]
        row.pop("hints")
        _,request,_ = self.plan()
        self.assertEqual(request["mates"][-1]["a"]["point_mm"][:2],[5,5])
        row["hints"] = {"a":{"through_mm":[25,5,5]}}
        with self.assertRaisesRegex(ValueError,"no compatible"):
            self.plan()

    def test_distance_branch_and_targeted_repair(self):
        folder = BASE/"examples"/"sw"/"mates"/"radial_train"
        source,intent,plan = [load(folder/(name+".json")) for name in ("discover","intent","plan")]
        rules = converted(plan)
        _,original,_ = plan_jobs(source,rules,intent)
        repair = fixture("radial-flip")
        report,corrected,patch = plan_jobs(original,repair,intent,repair=True)
        changes = {r["id"]:r["flip"] for r in patch["replace"]}
        self.assertEqual(changes,{"WormLevel":1,"WheelLevel":1})
        self.assertEqual(len(corrected["mates"]),30)
        self.assertTrue(all(r["flip"]==0 for r in original["mates"] if r["kind"]=="distance"))
        offsets = {x["id"]:x for x in report["plane_offsets"]}
        for key,expected in (("WormLevel",-54),("WheelLevel",-20)):
            self.assertEqual(offsets[key]["signed_offset_mm"],expected)
            self.assertEqual(offsets[key]["source"],"pose")
            self.assertEqual(offsets[key]["convention"],"signed_projection")
            self.assertFalse(offsets[key]["job_direction_verified"])
        self.assertFalse(offsets["Cam1Level"]["agrees_with_projection"])
        for ids in (["Cam1Lock"],["Missing"],["WormLevel","WormLevel"]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                plan_jobs(original,dict(repair,auto_flip=ids),intent,repair=True)
        for row in rules["joints"]:
            if row["kind"]=="distance":
                row["flip"]="auto"
        result,_,_ = plan_jobs(source,rules,intent)
        self.assertTrue(all(x["flip"]==1 for x in result["plane_offsets"]))
        self.assertEqual(len(result["plane_offsets"]),8)

    def test_limit_distance_projection_and_unverified_sign(self):
        source,intent,rules = [fixture("guide-"+s) for s in ("discover","intent","rules")]
        step = rules["joints"][-1]
        step["flip"] = "auto"
        for xpos,expected in ((20,1),(-20,0)):
            source["instances"][1]["origin_mm"][0]=xpos
            report,request,_ = plan_jobs(source,rules,intent)
            item = report["plane_offsets"][0]
            self.assertEqual(item["signed_offset_mm"],-xpos)
            self.assertEqual(item["convention"],"signed_projection")
            self.assertEqual(request["mates"][-1]["flip"],expected)
        source["instances"][1]["origin_mm"][0]=20
        step["distance_mm"]=44
        report,_,_ = plan_jobs(source,rules,intent)
        self.assertEqual(report["plane_offsets"][0]["alignment"],"opposed")
        self.assertEqual(report["plane_offsets"][0]["convention"],"signed_projection")

    def test_wrong_sign_ratio_and_hint(self):
        for key,value in (("reverse",1),("reverse",True),("reverse",2),("numerator",3),("denominator",0),
                          ("hints",{"a":{"direction":[0,0,0]}}),("hints",{"b":{"unsupported":1}})):
            with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                self.rules = fixture("gear-rules")
                self.rules["joints"][-1][key] = value
                self.plan()

    def test_incomplete_intent_or_joints(self):
        self.intent["followers"].clear()
        with self.assertRaisesRegex(ValueError,"every moving instance"):
            self.plan()
        self.intent = fixture("gear-intent")
        self.rules["joints"].pop()
        report,request,patch = self.plan()
        self.assertEqual(report["status"],"FAIL")
        self.assertIsNone(request)
        self.assertIsNone(patch)

    def test_same_key_on_other_occurrence_is_different(self):
        catalog = Catalog(self.source)
        old = self.job["mates"][0]
        wrong = deepcopy(old)
        wrong["b"]["instance"] = "Output"
        self.assertFalse(_equivalent(old,wrong,catalog))
        wrong = deepcopy(old)
        wrong["b"]["foreign"] = 42
        self.assertFalse(_equivalent(old,wrong,catalog))

    def test_repair_is_minimal(self):
        original = deepcopy(self.job)
        report,request,patch = plan_jobs(self.job,self.rules,self.intent,repair=True)
        self.assertEqual(self.job,original)
        self.assertEqual(report["before"]["status"],"FAIL")
        self.assertEqual(report["diagnosis"]["status"],"OK")
        self.assertEqual(len(report["unchanged"]),4)
        self.assertEqual([r["id"] for r in patch["replace"]],["Transmission"])
        self.assertEqual(request["mates"][:-1],self.job["mates"][:-1])
        with self.assertRaisesRegex(ValueError,"no requested change"):
            plan_jobs(request,self.rules,self.intent,repair=True)

    def test_repair_bad_draft_only(self):
        self.job["mates"][-1]["a"]["instance"] = "Missing"
        repair = fixture("gear-repair")
        report,request,_ = plan_jobs(self.job,repair,self.intent,repair=True)
        self.assertFalse(report["patch_replayable"])
        self.assertEqual(request["mates"][-1]["a"]["instance"],"Input")
        with self.assertRaises(ValueError):
            plan_jobs(self.job,repair,self.intent,repair=True,managed=True)

    def test_removal_and_addition(self):
        self.job["mates"][-1]["id"] = "Prior"
        fix = dict(fixture("gear-repair"),remove=["Prior"])
        _,request,patch = plan_jobs(self.job,fix,self.intent,repair=True)
        self.assertEqual(patch["remove"],["Prior"])
        self.assertEqual(patch["add"][-1]["id"],"Transmission")
        self.assertEqual(len(request["mates"]),5)
        for remove in (["Prior","Prior"],["prior"],["Absent"]):
            with self.subTest(remove=remove), self.assertRaises(ValueError):
                plan_jobs(self.job,dict(fix,remove=remove),self.intent,repair=True)


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.model = self.root/"parts"
        self.model.mkdir()
        self.out = self.root/"out"
        self.build = ["build",EX/"gear-discover.json","--rules",EX/"gear-rules.json","--intent",EX/"gear-intent.json"]
        self.repair = ["repair",EX/"gear-wrong.json","--rules",EX/"gear-repair.json","--intent",EX/"gear-intent.json"]

    def test_scan_between(self):
        row = invoke("scan",EX/"rocker-discover.json","--between","Base","Crank")
        self.assertEqual(len(row["pairs"]),1)
        self.assertEqual(len(row["instances"]),4)
        self.assertIn("world_point_mm",row["instances"][0]["entities"][0])
        self.assertIn("concentric",{x["relation"] for x in row["pairs"][0]["candidates"]})

    def test_receipt_round_trip_and_rejections(self):
        from tests import test_mate_host
        evidence = test_mate_host.SyntheticMateEvidence()
        self.addCleanup(evidence.doCleanups)
        evidence.setUp()
        evidence.synthetic()
        source,folder = evidence.job,evidence.out
        result = invoke("from-receipt",source,"--results",folder,"--out",self.out)
        self.assertEqual(result["status"],"BOUND")
        self.assertFalse(result["provenance_verified"])
        self.assertEqual(result["original_job_sha256"],sha256(source.read_bytes()).hexdigest())
        scan = invoke("scan",self.out/"discover.json","--catalog",self.out/"catalog.json")
        self.assertEqual(len(scan["instances"]),4)
        target = self.root/"rejected"
        for file,changes in (("saved.json",dict(job_sha256="0"*64)),
                             ("interference.json",dict(initial=1)),("result.json",dict(records=[]))):
            path = folder/file
            prior = load(path)
            dump(path,dict(prior,**changes))
            with self.subTest(file=file), self.assertRaises(ValueError):
                mate_from_receipt(source,folder,target)
            self.assertFalse(target.exists())
            dump(path,prior)
        for name in ("package","relocated"):
            path = folder/name/"LongBar.SLDPRT"
            original = path.read_bytes()
            path.write_bytes(b"changed")
            with self.subTest(name=name), self.assertRaises(ValueError):
                mate_from_receipt(source,folder,target)
            self.assertFalse(target.exists())
            path.write_bytes(original)
        dump(folder/"failure.json",dict(status="ERROR"))
        invoke("from-receipt",source,"--results",folder,"--out",target,code=2)
        self.assertFalse(target.exists())

    def test_build_no_overwrite(self):
        data = invoke(*self.build,"--out",self.out)
        artifact = Path(data["prepared"]["artifact"])
        self.assertEqual(artifact,self.out/"job"/"job.json")
        original = artifact.read_bytes()
        self.assertEqual(sha256(original).hexdigest(),data["prepared"]["job_sha256"])
        invoke(*self.build,"--out",self.out,code=2)
        self.assertEqual(artifact.read_bytes(),original)

    def test_diagnosis_failure_publishes_nothing(self):
        rules = fixture("gear-rules")
        rules["joints"].pop()
        self.build[3] = dump(self.root/"rules.json",rules)
        row = invoke(*self.build,"--out",self.out,code=1)
        self.assertEqual(row["status"],"FAIL")
        self.assertFalse(self.out.exists())

    def test_import_only_matching_files(self):
        data = fixture("gear-discover")
        catalog = mate_catalog(data)
        data["source_dir"] = self.model.name
        for item in data["parts"]:
            item.pop("plate")
            content = ("fixture "+item["file"]).encode()
            (self.model/item["file"]).write_bytes(content)
            item["sha256"] = sha256(content).hexdigest()
        catalog["job_sha256"] = _job_id(data)
        self.build[1] = dump(self.root/"input.json",data)
        invoke(*self.build,"--out",self.out,code=2)
        self.build.extend(["--catalog",dump(self.root/"catalog.json",catalog)])
        invoke(*self.build,"--out",self.model/"nested",code=2)
        self.assertFalse((self.model/"nested").exists())
        data = invoke(*self.build,"--out",self.out)
        self.assertEqual(data["prepared"]["imported"],2)
        self.assertNotIn("source_dir",load(self.out/"job"/"job.json"))
        (self.model/"ShortBar.SLDPRT").write_bytes(b"changed bytes")
        failure = invoke(*self.build,"--out",self.root/"bad",code=2)
        self.assertIn("digest mismatch",failure["error"]["message"])
        self.assertFalse((self.root/"bad").exists())

    def test_managed_copy_and_rejected_names(self):
        job = fixture("gear-wrong")
        names = {"Base":"LongBar-1","Input":"ShortBar-1","Output":"ShortBar-2"}
        for key in [p["file"] for p in job["parts"]]+[job["name"]+".SLDASM"]:
            (self.model/key).write_bytes(b"staging fixture "+key.encode())
        before = {f.name:f.read_bytes() for f in self.model.iterdir()}
        self.repair += ["--model",self.model,"--names",self.root/"names.json"]
        for incorrect in (dict(names,Output=names["Input"]),dict(names,Output="Wrong-1"),{}):
            dump(self.repair[-1],incorrect)
            row = invoke(*self.repair,"--out",self.out,code=2)
            self.assertIn("wrong",row["error"]["message"])
            self.assertFalse(self.out.exists())
            self.assertFalse(list(self.root.glob(".mate-*")))
            invoke(*self.repair,"--out",self.root/"missing-parent"/"nested"/"out",code=2)
            self.assertFalse((self.root/"missing-parent").exists())
        dump(self.repair[-1],names)
        invoke(*self.repair,"--out",self.model/"nested",code=2)
        self.assertFalse((self.model/"nested").exists())
        report = invoke(*self.repair,"--out",self.out)
        self.assertEqual(report["prepared"]["action"],"edit_copy")
        old,new = validate_edit(load(self.out/"job"/"job.json"))
        self.assertEqual(old,job)
        self.assertEqual(new["mates"][-1]["reverse"],0)
        self.assertEqual(before,{f.name:f.read_bytes() for f in self.model.iterdir()})
        self.assertEqual(before,{f.name:f.read_bytes() for f in (self.out/"job"/"model").iterdir()})


if __name__=="__main__":
    unittest.main(verbosity=2)
