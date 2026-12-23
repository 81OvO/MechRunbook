"""Public synthetic readback cases. The files here contain no actual CAD data."""

from copy import deepcopy
import json
from math import cos, radians, sin
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from examples.sw.mates.readback.fixture import make
from mechrunbook.sw import mate_compose, mate_readback, mate_train_cycle
from tests import test_mate_host as host

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT/"examples/sw/mates"
PHASES = ("assembled","saved","reopened","rebuilt")
read,write = host.read,host.write


def replace(path,fn):
    obj = read(path)
    fn(obj)
    write(path,obj)


def swap(row):
    for a,b in (("First","Second"),("KeyA","KeyB")):
        row[a],row[b] = row[b],row[a]


class Readback(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home/"synth"
        make(self.root)
        self.job = self.root/"job/job.json"
        self.results = self.root/"records"
        self.intent = read(EX/"diagnostics/gear.json")
        self.motion = read(self.root/"motion.json")
        self.raw = read(self.root/"observations.json")

    def inspect(self,**kwargs):
        return mate_readback(self.job,self.results,**kwargs)

    def change(self,fn,phases=PHASES):
        for stage in phases:
            replace(self.results/(stage+".json"),lambda d:fn(d["mates"][-1]))

    def cli(self,expected,*args):
        cmd = [sys.executable,"-B","-S","-m","mechrunbook","sw","mate-readback",self.job,
               "--results",self.results,*args]
        p = subprocess.run(cmd,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.assertEqual(p.returncode,expected,p.stderr or p.stdout[:500])
        return json.loads(p.stdout)

    def test_public_cli_is_read_only(self):
        def snapshot():
            return {f:f.read_bytes() for f in self.root.rglob("*") if f.is_file()}
        initial = snapshot()
        result = self.cli(3,"--intent",EX/"diagnostics/gear.json","--motion",self.root/"motion.json",
                          "--raw",self.root/"observations.json")
        self.assertEqual(snapshot(),initial)
        self.assertEqual((result["status"],result["comparison"]),("UNVERIFIED","MOTION_CORROBORATED"))
        self.assertEqual(result["strict_audit"]["status"],"UNAVAILABLE")
        self.assertEqual(result["process"]["status"],"UNKNOWN")
        for key in ("cad_started","cad_verified","full_travel_verified","provenance_verified",
                    "raw_provenance_verified","native_direction_verified","client_drag_verified","engineering_release"):
            self.assertIs(result[key],False)
        self.assertEqual(result["supplemental"]["observations"],self.raw["observations"])
        self.assertAlmostEqual(result["signed_motion"]["Transmission"]["measured_gain"],-2)
        self.change(lambda row:row.update(KeyB="wrong"))
        self.assertEqual(self.cli(1)["status"],"FAIL")
        write(self.results/"failure.json",{})
        self.assertEqual(self.cli(2)["status"],"ERROR")

    def test_unchanged_strict_audit_and_shutdown(self):
        h = host.SyntheticMateEvidence()
        h.setUp()
        self.addCleanup(h.doCleanups)
        h.synthetic()
        for directory in (h.session,h.lab,h.out):
            report = mate_readback(h.job,directory)
            self.assertEqual(report["strict_audit"],h.audit())
            self.assertEqual(report["process"]["status"],"EXIT_ZERO_RECORDED")
            self.assertEqual(report["comparison"],"MATCH")
        (h.session/"after.json").unlink()
        report = mate_readback(h.job,h.out)
        self.assertEqual((report["strict_audit"]["status"],report["status"]),("REJECTED","FAIL"))
        replace(h.lab/"worker.json",lambda r:r.update(sw_exit_code=7))
        # A misleading top-level result must not hide a failed session.
        write(h.session/"result.json",{})
        report = mate_readback(h.job,h.session)
        self.assertEqual(report["process"]["status"],"ERROR")
        self.assertEqual(report["status"],"ERROR")
        self.assertEqual(report["process"]["receipts"]["lab/worker"]["sw_exit_code"],7)
        self.assertIn("rebuilt",report["stages"])

    def test_interference_stays_visible(self):
        replace(self.results/"interference.json",lambda x:x.update(initial=2,relocated=2))
        replace(self.results/"result.json",lambda x:x.update(initial_interferences=2,status="INTERFERENCE"))
        self.assertEqual(self.inspect()["status"],"INTERFERENCE")

    def test_hash_and_archive_validation(self):
        for name,mutate in [
            ("rebuilt",lambda d:d.update(job_sha256="b"*64)),
            ("result",lambda d:d.update(open_warnings={})),
            ("result",lambda d:d.update(instantaneous_dof=True)),
            ("result",lambda d:d["records"].reverse()),
            ("result",lambda d:d.update(relocated_reopen=1)),
            ("result",lambda d:d.update(engineering_release=True)),
            ("interference",lambda d:d.update(full_travel_checked=True)),
            ("catalog",lambda d:d["faces"].clear()),
        ]:
            file = self.results/(name+".json")
            with self.subTest(name=name,mutation=mutate):
                previous = file.read_bytes()
                replace(file,mutate)
                self.assertEqual(self.inspect()["status"],"FAIL")
                file.write_bytes(previous)
        next((self.results/"relocated").glob("*.SLDASM")).write_bytes(b"changed")
        self.assertEqual(self.inspect(motion=self.motion)["status"],"FAIL")

    def test_identity_and_field_types(self):
        path = self.results/"saved.json"
        data = read(path)
        for mutate in [
            lambda d:d["instances"].pop(),
            lambda d:d["instances"][0].update(Id="Unknown"),
            lambda d:d["instances"].append(d["instances"][0]),
            lambda d:d["instances"][1].update(Name=d["instances"][0]["Name"].upper()),
            lambda d:d["instances"][1].update(Config="Changed"),
            lambda d:d["instances"][1].update(File="Changed.SLDPRT"),
            lambda d:d["instances"][1].update(Fixed=0),
            lambda d:d["instances"][1].update(Constraint=False),
            lambda d:d["instances"][1]["Origin"].__setitem__(0,.1),
            lambda d:d["instances"][1]["Rotation"].__setitem__(8,-1),
            lambda d:d["mates"].pop(),
            lambda d:d["mates"].append(d["mates"][1]),
            lambda d:d["mates"][0].update(Id="Wrong"),
            lambda d:d["mates"][0].update(Alignment=False),
            lambda d:d["mates"][1].update(Locked=True),
            lambda d:d["mates"][-1].update(First="Output"),
            lambda d:d["mates"][-1].update(KeyA="unknown"),
            lambda d:d["mates"][-1].update(Reverse=0),
            lambda d:d["mates"][-1].update(Denominator=True),
            lambda d:d["mates"][-1].update(Numerator=0),
            lambda d:d["mates"][-1].update(Kind="worm_gear"),
        ]:
            with self.subTest(mutation=mutate):
                value = deepcopy(data)
                mutate(value)
                write(path,value)
                report = self.inspect(motion=self.motion)
                self.assertEqual((report["status"],report["comparison"]),("FAIL","MISMATCH"))
                self.assertEqual(report["stages"]["saved"]["mates"],value["mates"])

    def test_swapped_reciprocal_and_scaling(self):
        self.assertEqual(self.inspect()["comparison"],"MATCH")
        self.change(lambda row:row.update(Numerator=8,Denominator=4))
        self.assertEqual(self.inspect()["comparison"],"EQUIVALENT")
        self.change(swap)
        self.assertEqual(self.inspect()["comparison"],"MISMATCH")
        self.change(lambda row:row.update(Numerator=1,Denominator=2))
        self.assertEqual(self.inspect()["comparison"],"EQUIVALENT")
        self.change(swap)
        self.assertEqual(self.inspect(intent=self.intent)["comparison"],"UNVERIFIED")
        report = self.inspect(motion=self.motion)
        self.assertEqual(report["comparison"],"MOTION_CORROBORATED")
        self.assertIn("reciprocal_readback",[r["message"] for r in report["findings"]])
        self.change(lambda row:row.update(Numerator=7))
        self.assertEqual(self.inspect(motion=self.motion)["comparison"],"MISMATCH")

    def test_drift_dominates_normalization(self):
        self.change(lambda row:row.update(Reverse=True),["reopened"])
        replace(self.results/"rebuilt.json",lambda d:d["instances"][1].update(Constraint=3))
        report = self.inspect(motion=self.motion)
        self.assertEqual((report["status"],report["comparison"]),("FAIL","DRIFT"))
        self.assertEqual({r["stage"] for r in report["findings"] if r["category"]=="DRIFT"},
                         {"reopened","rebuilt","motion"})

    def test_constraint_change_in_frames(self):
        self.motion["frames"][1]["instances"][1]["Constraint"]=3
        report = self.inspect(motion=self.motion)
        self.assertEqual(report["comparison"],"DRIFT")
        changes = [r for r in report["findings"] if r.get("field")=="Constraint"]
        self.assertEqual([(r["stage"],r["first_frame"],r["frames"]) for r in changes],[("motion",1,1)])
        self.assertEqual(report["signed_motion"]["Transmission"]["status"],"CORROBORATED")

    def test_motion_requires_both_directions(self):
        self.change(lambda r:r.update(Reverse=True))
        self.assertEqual(self.inspect()["comparison"],"UNVERIFIED")
        self.assertEqual(self.inspect(motion=self.motion)["comparison"],"MOTION_CORROBORATED")
        frames = self.motion["frames"]
        for sequence in [frames[:3], [frames[0]]*4]:
            motion = dict(self.motion,frames=[dict(f,index=j) for j,f in enumerate(sequence)])
            report = self.inspect(motion=motion)
            self.assertEqual(report["comparison"],"UNVERIFIED")
            self.assertEqual(report["signed_motion"]["Transmission"]["status"],"INSUFFICIENT")
        frames[1]["instances"][-1] = frames[0]["instances"][-1]
        report = self.inspect(motion=self.motion)
        self.assertEqual(report["signed_motion"]["Transmission"]["status"],"CONTRADICTED")
        self.assertEqual(report["status"],"FAIL")

    def test_motion_is_bound_to_assembly_and_frame_order(self):
        for mutate in [
            lambda x:x.update(job_sha256="c"*64),
            lambda x:x.update(assembly_sha256="d"*64),
            lambda x:x["frames"][0].update(index=False),
            lambda x:x["frames"].reverse(),
            lambda x:x["frames"][0]["instances"][1].update(Origin=[3,4,5]),
            lambda x:x["frames"][1]["instances"][1].update(Origin=[0,0,0]),
            lambda x:x["frames"][1]["instances"][0].update(Origin=[1,0,0]),
            lambda x:x["frames"][2]["instances"][-1].update(Name="other"),
        ]:
            motion = deepcopy(self.motion)
            mutate(motion)
            with self.subTest(mutation=mutate):
                self.assertEqual(self.inspect(motion=motion)["comparison"],"MISMATCH")

    def test_design_intent_cannot_establish_actual_motion(self):
        self.assertEqual(self.inspect(intent=self.intent,raw=self.raw)["comparison"],"UNVERIFIED")
        self.intent["followers"][0]["gains"]=[2]
        self.assertEqual(self.inspect(intent=self.intent,motion=self.motion)["status"],"FAIL")

    def test_raw_scope_is_retained(self):
        row = self.raw["observations"][0]
        row.update(stage="unassigned",binding_origin="catalog_inferred")
        report = self.inspect(raw=self.raw,motion=self.motion)
        self.assertEqual(report["comparison"],"UNVERIFIED")
        extra = report["supplemental"]
        self.assertEqual(extra["status"],"DIFFERENCES")
        self.assertEqual(extra["source_sha256"],self.raw["source_sha256"])
        self.assertEqual(set(extra["differences"][0]["against_structured"]),set(PHASES))
        self.assertIs(extra["provenance_verified"],False)
        row["readback"]["Reverse"]=False
        self.assertEqual(self.inspect(raw=self.raw)["comparison"],"DRIFT")

    def test_rejects_bad_raw(self):
        for mutate in [
            lambda d:d.update(source_sha256="invalid"),
            lambda d:d.update(assembly_sha256="a"*64),
            lambda d:d["observations"].append(d["observations"][0]),
            lambda d:d["observations"][0].update(stage="assumed"),
            lambda d:d["observations"][0].update(binding_origin="guessed"),
            lambda d:d["observations"][0]["readback"].update(KeyA="wrong"),
            lambda d:d["observations"][0]["readback"].update(Reverse=1),
            lambda d:d["observations"][0]["readback"].update(Numerator=3),
        ]:
            raw = deepcopy(self.raw)
            mutate(raw)
            with self.subTest(mutation=mutate):
                report = self.inspect(raw=raw,motion=self.motion)
                self.assertEqual(report["status"],"FAIL")
                self.assertEqual(report["supplemental"]["status"],"INVALID")
                self.assertEqual(report["supplemental"]["observations"],raw["observations"])


def move(pose,motion,distance):
    """Apply a synthetic world rotation or translation around a designated support."""
    if motion["kind"]=="translation":
        pose["Origin"] = [u+v*distance for u,v in zip(pose["Origin"],motion["axis"])]
        return
    i,j = ([1,2] if motion["axis"]==[1,0,0] else [0,1])
    c,s = cos(distance),sin(distance)
    origin = pose["Origin"]
    center = motion["point_mm"]
    x,y = origin[i]-center[i],origin[j]-center[j]
    origin[i],origin[j] = center[i]+c*x-s*y,center[j]+s*x+c*y
    matrix = pose["Rotation"]
    for k in (0,3,6):
        x,y = matrix[k+i],matrix[k+j]
        matrix[k+i],matrix[k+j] = c*x-s*y,s*x+c*y


class Trains(unittest.TestCase):
    def build(self,name):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()/"synthetic"
        folder = EX/name
        self.intent = read(folder/"intent.json")
        self.spec = mate_compose(read(folder/"discover.json"),read(folder/"plan.json"))["request"]
        make(root,self.spec)
        self.job,self.results = root/"job/job.json",root/"records"
        self.states = read(self.results/"rebuilt.json")["instances"]
        self.axes = {m["instance"]:m for m in self.intent["inputs"]+self.intent["followers"]}
        result = read(self.results/"result.json")
        self.common = dict(schema=1,job_sha256=result["job_sha256"],
                           assembly_sha256=result["files"][result["assembly"]])

    def samples(self,values):
        frames = []
        for index,displacements in enumerate(values):
            instances = deepcopy(self.states)
            for pose in instances:
                name = pose["Id"]
                if name in self.axes:
                    move(pose,self.axes[name],displacements[name])
            frames.append(dict(index=index,instances=instances))
        return dict(self.common,frames=frames)

    def raw(self,mutate):
        observations = []
        for stage in PHASES:
            for row in read(self.results/(stage+".json"))["mates"]:
                if row["Kind"] not in ("rack_pinion","worm_gear","cam_follower"):
                    continue
                row.pop("Locked")
                mutate(row)
                observations.append(dict(stage=stage,binding_origin="observed",readback=row))
        return dict(self.common,observations=observations,source_sha256="e"*64)

    def test_rack_signed_gain_and_operand_roles(self):
        self.build("transmission")
        motion = self.samples([{k:step*m.get("gains",[1])[0] for k,m in self.axes.items()}
                               for step in (0,1.5,3,.5,-1,0)])
        raw = self.raw(lambda r:r.update(DiameterType=0,Reverse=True))
        report = mate_readback(self.job,self.results,motion=motion,raw=raw,intent=self.intent)
        self.assertEqual(report["comparison"],"MOTION_CORROBORATED")
        for k,desired in [("InRackDrive",10),("OutRackDrive",25)]:
            self.assertAlmostEqual(report["signed_motion"][k]["measured_gain"],desired)
        for mutate in (swap,lambda r:r.update(DiameterType=False),lambda r:r.update(PitchDiameter=5)):
            data = deepcopy(raw)
            mutate(data["observations"][0]["readback"])
            self.assertEqual(mate_readback(self.job,self.results,raw=data,motion=motion)["status"],"FAIL")

    def test_worm_aliasing_cam_alignment_and_contact(self):
        self.build("radial_train")
        def sample(intervals):
            table = mate_train_cycle(self.spec,self.intent,"Follower1",samples=intervals)
            rows = []
            for i in (0,1,2,1,0):
                frame = table["curve"][i]
                rows.append({name:(radians(frame[name+"_deg"]) if axis["kind"]=="rotation"
                                   else frame[name+"_mm"]) for name,axis in self.axes.items()})
            return self.samples(rows)

        def resolved(row):
            if row["Kind"]=="cam_follower":
                row.update(Alignment=1,DefinitionAlignment=1)

        raw = self.raw(resolved)
        dense = sample(240)
        report = mate_readback(self.job,self.results,intent=self.intent,raw=raw,motion=dense)
        self.assertEqual(report["comparison"],"UNVERIFIED")
        self.assertEqual(report["signed_motion"]["CrossDrive"]["status"],"CORROBORATED")
        contact = report["signed_motion"]["Follower1"]
        self.assertEqual(contact["status"],"CONTACT_SAMPLED")
        self.assertFalse(contact["alignment_equivalence_verified"])
        self.assertTrue(contact["within_design_tolerance"])
        sparse = mate_readback(self.job,self.results,intent=self.intent,motion=sample(45))
        worm = sparse["signed_motion"]["CrossDrive"]
        self.assertEqual(worm["status"],"MODULO_ONLY")
        self.assertIsNone(worm["measured_gain"])
        self.assertFalse(worm["turns_verified"])
        row = next(x["readback"] for x in raw["observations"] if x["readback"]["Kind"]=="cam_follower")
        row.update(DefinitionAlignment=0)
        self.assertEqual(mate_readback(self.job,self.results,raw=raw)["comparison"],"MISMATCH")
        follower = next(p for p in dense["frames"][2]["instances"] if p["Id"]=="Roller1")
        follower["Origin"][0] += .1
        bad = mate_readback(self.job,self.results,intent=self.intent,motion=dense)
        self.assertEqual(bad["signed_motion"]["Follower1"]["status"],"CONTRADICTED")
        self.assertEqual(bad["status"],"FAIL")
