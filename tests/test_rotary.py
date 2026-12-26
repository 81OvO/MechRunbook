"""Synthetic records only. These tests never launch a CAD process."""
from copy import deepcopy
from hashlib import sha256
import json
from math import cos, dist, pi, radians, sin
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from mechrunbook import api
from mechrunbook.rotary import plan, review
from mechrunbook.rotary.design import FRAME, OLD, LEVER, TOP, ROLES, LINKS, end_gap, span, pose
from mechrunbook.rotary.evidence import Fault, records

ROOT=Path(__file__).resolve().parents[1]
PACKAGE=runpy.run_path(str(ROOT/"examples/sw/rotary/package.py"))


def case(name):
    return json.loads((ROOT/"examples/rotary"/(name+".json")).read_bytes())


def synthetic_trace(issue=True):
    sample=case("travel")
    spec=sample["design"]
    ref=plan(spec)
    trace=[]
    def add(kind,**data):
        trace.append(dict(kind=kind,data=data))

    def part(file,phase):
        g=ref["bodies"][file]
        t=spec["thickness_mm"]
        h=t+.5 if phase=="trial" else t
        plate=file!=FRAME
        spans=list(g["spans_mm"])
        if plate:
            spans[-1]=h
        equations=[dict(index=i,status=i,expression=expr,value=h,**{"global":i==0})
                   for i,expr in enumerate([f'"MR_Gauge" = {h}mm','"D1@MR_Plate" = "MR_Gauge"'])]
        add("part",phase=phase,file=file,features=[dict(name=f,type="synthetic",id=i+1)
            for i,f in enumerate(g["features"])],role=ROLES[file],revision=spec["revision"],
            equations=equations if plate else [],spans_mm=spans,volume_mm3=g["volume_mm3"]*h/t,
            depth_mm=h if plate else None,dimension="D1@MR_Plate@demo" if plate else None)

    def assembly(phase,file):
        folder="C:\\Example\\lab\\"+("relocated" if phase=="relocated" else "models")+"\\"
        components=[]
        for i,f in enumerate([FRAME,file]):
            metrics=ref["bodies"][f]
            components.append(dict(id=f+"-1",occurrence=i+1,file=f,path=folder+f,model=folder+f,
                                   grounded=i==0,status=3-i,suppression=2,config="demo",
                                   virtual_part=False,nested=False,suppressed=False,hidden=False,
                                   pose=pose(spec,0,True) if i==0 else pose(spec,spec["saved_deg"]),
                                   role=ROLES[f],revision=spec["revision"],cylinders_mm=metrics["cylinders_mm"],
                                   volume_mm3=metrics["volume_mm3"]))
        links=[]
        refs=[]
        for i,(name,kind) in enumerate(LINKS.items()):
            owners=[x["id"] for x in components]
            links.append(dict(assembly=TOP,name=name,type=kind,id=i+10,refs=owners,
                              files=[FRAME,file],entity_types=[2,2],locked=False))
            refs.append(dict(name=name,entries=[dict(owner=o,matched=True,type=2) for o in owners]))
        add("assembly",phase=phase,path=folder+TOP,read_only=phase not in ("before_change","repaired"),
            components=components,links=links,refs=refs,pending=0,bound=dict(advanced=True,
            min_mm=ref["span_mm"][0],max_mm=ref["span_mm"][1],distance_mm=ref["saved_span_mm"]))
        return links

    def exercise(phase,file):
        links=assembly(phase,file)
        add("interference",phase=phase,count=0,returned=0,coincidence=False)
        for r in deepcopy(sample["synthetic"]):
            for v in r["samples"]:
                angle=v["angle_deg"]
                v.update(phase=phase,file=file,sign=r["sign"],back=r["back"],arm_id=2,frame_id=1,
                         arm_fixed=False,frame_fixed=True,gap_minus_mm=end_gap(spec,angle,-1),
                         gap_plus_mm=end_gap(spec,angle,1),span_mm=span(spec,angle))
            add("drag",**dict(r,phase=phase,file=file,links=deepcopy(links)))
            add("interference",phase=phase,count=0,returned=0,coincidence=False)

    if issue:
        part(FRAME,"built")
        part(FRAME,"reopened")
        for key in (OLD,LEVER):
            for p in ("linked","trial","restored","reopened"):
                part(key,p)
        exercise("original",OLD)
        links=assembly("before_change",OLD)
        for i in (2,1,0):
            add("invalidated",**deepcopy(links[i]))
        assembly("repaired",LEVER)
    for phase in ("saved","relocated"):
        part(FRAME,phase)
        part(LEVER,phase)
        exercise(phase,LEVER)
    return spec,trace


def fake_failed_host(root):
    """A deliberately incomplete host after an internally consistent synthetic motion trace."""
    design,trace=synthetic_trace()
    lab=root/"lab"
    for p in (root/"reviewed-copy",lab/"prior",lab/"models",lab/"relocated"):
        p.mkdir(parents=True)
    def save(path,data):
        path.write_text(json.dumps(data),encoding="utf8")
    save(root/"reviewed-copy/rotary.json",design)
    mode="rotary-issue"
    files=PACKAGE["inventory"](mode,root/"reviewed-copy")
    raw=PACKAGE["encoded"](mode,files)
    (root/"reviewed-index.json").write_bytes(raw)
    for folder,keys in (("models",[TOP,FRAME,LEVER]),("relocated",[TOP,FRAME,LEVER]),("prior",[TOP,FRAME,OLD])):
        for key in keys:
            text="synthetic-only-"+key+("-prior" if key==TOP and folder=="prior" else "")
            (lab/folder/key).write_text(text,encoding="utf8")
    output=PACKAGE["scan"](lab/"models",{TOP,FRAME,LEVER})
    prior=PACKAGE["scan"](lab/"prior",{TOP,FRAME,OLD})
    result=dict(operation=mode,requested_lead_mm_rev=None,manual_drag_verified=False,engineering_release=False,
                sha256=output,rotary=dict(revision=design["revision"],records=trace,previous=prior,
                relocated=output,input=files))
    save(lab/"results.json",result)
    save(root/"before.json",dict(axis=mode,source_sha256=files,change_sha256=sha256(raw).hexdigest()))
    save(root/"after.json",dict(checks={}))
    save(root/"execute.json",dict(code=2))
    for file in ("worker","supervisor"):
        save(lab/(file+".json"),dict(axis_mode=mode,sw_exit_code=-1,sw_exit_hex="0xFFFFFFFF",
                                    error={"message":"synthetic exit error"}))
    events=[]
    for r in trace:
        row=r["data"]
        if r["kind"]=="assembly":
            phase=row["phase"]
            events.extend(dict(stage="rotary_component",details=dict(phase=phase,component=c))
                          for c in row["components"])
            for link in row["refs"]:
                for ref in link["entries"]:
                    events.append(dict(stage="rotary_reference",details=dict(phase=phase,name=link["name"],**ref)))
            events.append(dict(stage="rotary_bound",details=dict(phase=phase,bound=row["bound"])))
        if r["kind"]=="drag":
            events.extend(dict(stage="rotary_sample",details=s) for s in row["samples"])
        events.append(dict(stage="rotary",details=r))
    events.append(dict(stage="rebuild",details=dict(ok=True,pending=0)))
    for key in (FRAME,OLD,LEVER,TOP):
        events.append(dict(stage="save",details=dict(ok=True,file=key,e=0,w=0)))
    events.append(dict(stage="axis_save_edit",details=dict(ok=True,file=TOP,e=0,w=0,original=prior[TOP])))
    (lab/"events.jsonl").write_text("\n".join(json.dumps(x) for x in events)+"\n",encoding="utf8")
    return design


class RotaryPlan(unittest.TestCase):
    def test_discovery_and_cli(self):
        self.assertIn("rotary",api.tools()["tools"])
        for key,status,code in (("rotary","PREPARED",0),("travel","PASS",0),("overrun","FAIL",1)):
            path=ROOT/"examples/rotary"/(key+".json")
            raw=path.read_bytes()
            sig=sha256(raw).hexdigest()
            p=subprocess.run([sys.executable,"-B","-S","-m","mechrunbook","rotary","review","-",
                              "--expect-sha256",sig],input=raw,capture_output=True,cwd=ROOT,timeout=30)
            self.assertEqual((p.returncode,p.stderr),(code,b""),p.stdout)
            row=json.loads(p.stdout)
            self.assertEqual((row["status"],row["request_sha256"]),(status,sig))
            self.assertEqual(row["native_status"],"NOT_RUN")
            self.assertFalse(row["manual_drag_verified"] or row["engineering_release"])

    def test_chord_and_physical_stops(self):
        for ratio in (4,5,8):
            for a in (15,27,43,55):
                spec=dict(case("rotary"),radius_mm=26*ratio,half_angle_deg=a,saved_deg=-5)
                ref=plan(spec)
                ax,ay,_=ref["anchor_mm"]
                x,y,_=ref["corner_mm"]
                previous=None
                for i in range(201):
                    angle=-a+2*a*i/200
                    t=radians(angle)
                    distance=dist([ax,ay],[x*cos(t)-y*sin(t),x*sin(t)+y*cos(t)])
                    self.assertAlmostEqual(span(spec,angle),distance,places=7)
                    if previous is not None:
                        self.assertLess(distance,previous)
                    previous=distance
                    for sign in (1,-1):
                        self.assertGreaterEqual(end_gap(spec,angle,sign),-1e-8)
                for sign in (1,-1):
                    self.assertAlmostEqual(end_gap(spec,sign*a,sign),0)
                    self.assertLess(end_gap(spec,sign*(a+.2),sign),0)

    def test_volume_and_variant(self):
        spec=case("rotary")
        out=plan(spec)
        self.assertAlmostEqual(out["bodies"][OLD]["volume_mm3"]-out["bodies"][LEVER]["volume_mm3"],7*9*pi)
        twin=plan(dict(spec,replacement_bore_mm=8))
        self.assertFalse(twin["changed_geometry"])
        self.assertEqual(twin["bodies"][OLD],twin["bodies"][LEVER])
        self.assertEqual(len(twin["invalidated_mates"]),3)

    def test_reject_outside_scope(self):
        for edits in (dict(schema=True),dict(revision="../tmp"),dict(width_mm=False),dict(radius_mm=-1),
                      dict(half_angle_deg=65),dict(saved_deg=0),dict(saved_deg=37),dict(extra=1),
                      dict(thickness_mm=float("nan")),dict(initial_bore_mm=30)):
            with self.subTest(edits=edits),self.assertRaises(ValueError):
                plan(dict(case("rotary"),**edits))


class RotaryMotion(unittest.TestCase):
    def test_good_and_stop_overrun(self):
        d=case("travel")
        initial=deepcopy(d)
        r=review(d)
        self.assertEqual(d,initial)
        self.assertEqual(r["status"],"PASS")
        self.assertEqual([t["overpush_deg"] for t in r["trials"]],[6,0,6,0])
        self.assertEqual(review(case("overrun"))["status"],"FAIL")

    def test_no_claim_for_missing_motion(self):
        for what in ("stuck","no_return","no_end","no_release","reply","teleport","wrong_ground","no_push"):
            d=case("travel")
            a=d["synthetic"][0]
            samples=a["samples"]
            if what=="stuck":
                for row in samples:
                    row.update(pose=samples[0]["pose"],angle_deg=5)
            elif what=="no_return":
                d["synthetic"].pop()
            elif what=="no_end":
                a["ended"]=False
            elif what=="no_release":
                samples.pop(-2)
            elif what=="reply":
                samples[1]["reply"]=False
            elif what=="teleport":
                samples[1]["pose"][9]=.01
            elif what=="wrong_ground":
                samples[1]["ground"][1]=.2
            else:
                samples[-3]["command_deg"]=samples[-4]["command_deg"]
            with self.subTest(what=what):
                self.assertEqual(review(d)["status"],"FAIL")

    def test_no_synthetic_upgrade(self):
        d=case("travel")
        with self.assertRaises(ValueError):
            review(d,package=".")
        d["synthetic"][0]["source"]="manual"
        with self.assertRaises(ValueError):
            review(d)

    def test_release_drift(self):
        d=case("travel")
        d["synthetic"][0]["samples"][-2].update(pose=pose(d["design"],14.98),angle_deg=14.98)
        self.assertEqual(review(d)["status"],"FAIL")


class RotaryRecords(unittest.TestCase):
    def test_issue_and_copy(self):
        for issue in (True,False):
            design,trace=synthetic_trace(issue)
            result=records(design,plan(design),trace,issue)
            self.assertEqual(result["observed_invalidations"],3 if issue else 0)
            self.assertEqual(result["parameter_trials"],2 if issue else 0)
            self.assertEqual(len(result["trials"]),12 if issue else 8)
            self.assertEqual(result["interference_checks"],15 if issue else 10)

    def test_report_three_needs_full_motion(self):
        design,trace=synthetic_trace()
        for e in trace:
            if e["kind"]=="assembly":
                e["data"]["components"][1]["status"]=3
        r=records(design,plan(design),trace,True)
        self.assertEqual(r["constraint_reports"]["original"][OLD],3)
        self.assertEqual(r["measured_phases"],["original","saved","relocated"])
        for stage in r["measured_phases"]:
            damaged=deepcopy(trace)
            first=next(e for e in damaged if e["kind"]=="drag" and e["data"]["phase"]==stage)
            samples=first["data"]["samples"]
            for v in samples:
                v.update(pose=samples[0]["pose"],angle_deg=samples[0]["angle_deg"])
            with self.subTest(phase=stage),self.assertRaises(Fault):
                records(design,plan(design),damaged,True)

    def test_measured_ground_and_stop_checks(self):
        for mutation in ("file","moving_base","grounded_arm","arm_id","reverse","gap","span","post_link"):
            d,trace=synthetic_trace()
            drag=next(e["data"] for e in trace if e["kind"]=="drag")
            sample=drag["samples"][1]
            if mutation=="file":
                sample["file"]=LEVER
            if mutation=="moving_base":
                sample["frame_fixed"]=False
            if mutation=="grounded_arm":
                sample["arm_fixed"]=True
            if mutation=="arm_id":
                sample["arm_id"]=1
            if mutation=="reverse":
                sample["sign"]=-1
            if mutation=="gap":
                sample["gap_plus_mm"]+=.2
            if mutation=="span":
                sample["span_mm"]+=.2
            if mutation=="post_link":
                drag["links"][0]["locked"]=True
            with self.subTest(key=mutation),self.assertRaises(Fault):
                records(d,plan(d),trace,True)

    def test_reject_static_shortcuts(self):
        for index,key,value in [(0,"status",2),(0,"grounded",False),(1,"status",1),(1,"status",4),
                                (1,"status",3.0),(1,"nested",True),(1,"hidden",True),
                                (1,"suppressed",True),(1,"virtual_part",True),(1,"role","other")]:
            d,trace=synthetic_trace()
            snapshot=next(e["data"] for e in trace if e["kind"]=="assembly")
            snapshot["components"][index][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(Fault):
                records(d,plan(d),trace,True)

    def test_both_equation_values_required_in_mm(self):
        for i in (0,1):
            for phase in ("linked","trial","restored","reopened","saved","relocated"):
                d,trace=synthetic_trace()
                row=next(e["data"] for e in trace if e["kind"]=="part" and
                         e["data"]["phase"]==phase and e["data"]["file"]==LEVER)
                row["equations"][i]["value"]*=.001
                with self.subTest(i=i,phase=phase),self.assertRaises(Fault):
                    records(d,plan(d),trace,True)

    def test_raw_diagnostics_cannot_be_omitted(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            d=fake_failed_host(root)
            path=root/"lab/events.jsonl"
            data=json.loads((root/"lab/results.json").read_bytes())
            lines=path.read_text().splitlines()
            for name in ("rotary_component","rotary_reference","rotary_bound","rotary_sample"):
                altered=lines.copy()
                altered.pop(next(i for i,e in enumerate(lines) if json.loads(e)["stage"]==name))
                path.write_text("\n".join(altered)+"\n")
                with self.subTest(stage=name),self.assertRaises(ValueError):
                    PACKAGE["check_function"](root,"rotary-issue",data)
                self.assertEqual(review(d,package=root)["functional_status"],"FAIL")

    def test_assembly_mutations(self):
        for key in ("reference","locked","angle","bore","status","stale","lost","unsaved","limit","pending"):
            d,trace=synthetic_trace()
            row=[e["data"] for e in trace if e["kind"]=="assembly"][-1]
            part=row["components"][1]
            if key=="reference":
                part["model"]=part["model"].replace("relocated","models")
            if key=="locked":
                row["links"][0]["locked"]=True
            if key=="angle":
                part["pose"]=pose(d,0)
            if key=="bore":
                part["cylinders_mm"][1][-1]+=.05
            if key=="status":
                part["grounded"]=True
            if key=="stale":
                row["links"][0]["files"][1]=OLD
            if key=="lost":
                row["refs"][0]["entries"][0]["matched"]=False
            if key=="unsaved":
                row["path"]=row["path"].replace("relocated","models")
            if key=="limit":
                row["bound"]["max_mm"]+=.1
            if key=="pending":
                row["pending"]=1
            with self.subTest(key=key),self.assertRaises(Fault):
                records(d,plan(d),trace,True)

    def test_revision_and_linkage_mutations(self):
        for key in ("old_mate","trial","equation","wrong_revision","extra"):
            d,trace=synthetic_trace()
            row=next(e["data"] for e in trace if e["kind"]=="part" and e["data"]["phase"]=="trial")
            if key=="old_mate":
                trace.remove(next(e for e in trace if e["kind"]=="invalidated"))
            if key=="trial":
                row["spans_mm"][-1]-=.5
            if key=="equation":
                row["equations"][1]["expression"]='"D1@MR_Plate" = 6.5'
            if key=="wrong_revision":
                row["revision"]="Old"
            if key=="extra":
                trace.append(dict(kind="force",data={}))
            with self.subTest(key=key),self.assertRaises(Fault):
                records(d,plan(d),trace,True)

    def test_host_failure_does_not_erase_consistent_functional_records(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            d=fake_failed_host(root)
            r=review(d,package=root)
            self.assertEqual((r["status"],r["host_status"],r["functional_status"]),("FAIL","FAIL","PASS"),r)
            self.assertEqual(r["exit_status"],"FAIL")
            self.assertFalse(r["strict_receipt"])
            self.assertEqual(r["native_status"],"UNVERIFIED")
            (root/"lab/relocated"/LEVER).write_bytes(b"changed synthetic bytes")
            self.assertEqual(review(d,package=root)["functional_status"],"FAIL")

    def test_raw_trace_must_match(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            d=fake_failed_host(root)
            path=root/"lab/events.jsonl"
            data=json.loads((root/"lab/results.json").read_bytes())
            self.assertEqual(PACKAGE["check_function"](root,"rotary-issue",data)["parameter_trials"],2)
            lines=path.read_text().splitlines()
            path.write_text("\n".join(lines[1:])+"\n")
            with self.assertRaises(ValueError):
                PACKAGE["check_function"](root,"rotary-issue",data)
            self.assertEqual(review(d,package=root)["functional_status"],"FAIL")

    def test_missing_native_results(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            d=fake_failed_host(root)
            (root/"lab/results.json").unlink()
            r=review(d,package=root)
            self.assertEqual((r["functional_status"],r["host_status"]),("UNVERIFIED","FAIL"))

    def test_pinned_copy_staging(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=root/"spec"
            source.mkdir()
            (source/"rotary.json").write_bytes((ROOT/"examples/rotary/rotary.json").read_bytes())
            mode="rotary-issue"
            index=root/"index.json"
            files=PACKAGE["inventory"](mode,source)
            index.write_bytes(PACKAGE["encoded"](mode,files))
            out=root/"run"
            args=SimpleNamespace(axis=mode,controlled_local=True,change_set=source,manifest=index,
                                 expect_sha256=sha256(index.read_bytes()).hexdigest(),intake=None,source=None,
                                 drawings_from=None,lead_mm=None,out=out)
            advanced=runpy.run_path(str(ROOT/"examples/sw/advanced/run.py"))
            options,hashes=advanced["axis_args"](args)
            self.assertEqual(options[-1],str(out/"reviewed-copy"))
            self.assertEqual(hashes,files)
            out.mkdir()
            PACKAGE["isolate"](args,out,hashes)
            self.assertTrue(all(PACKAGE["checks"](args,out,hashes).values()))
            (source/"rotary.json").write_text("{}")
            self.assertFalse(PACKAGE["checks"](args,out,hashes)["source_unchanged"])
            args.out=root/"next"
            with self.assertRaises(ValueError):
                advanced["axis_args"](args)

