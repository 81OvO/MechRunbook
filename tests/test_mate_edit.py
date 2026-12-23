"""Exercise the public edit interface with opaque bytes, no external application."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import sys
import subprocess
import tempfile
import unittest

from mechrunbook.sw import mate_edit,mate_list,mate_patch,mate_diagnose
from mechrunbook.sw.mate_host import _job
from mechrunbook.sw.mate_edit import validate_edit

BASE=Path(__file__).resolve().parents[1]/"examples/sw/mates"
EX=BASE/"extra"


def load(name):
    return json.loads((BASE/(name+".json")).read_bytes())


class EditTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.out=self.root/"prepared"
        self.src=self.root/"original"
        self.src.mkdir()
        self.spec=load("rocker")
        self.patch=load("extra/rocker-change")
        self.names=load("extra/rocker-names")
        self.contents={name:name.encode()*50 for name in ("RockerDrive.SLDASM","LongBar.SLDPRT","ShortBar.SLDPRT")}
        for name,blob in self.contents.items():
            (self.src/name).write_bytes(blob)

    def ready(self):
        return mate_edit(self.spec,self.src,self.names,self.patch,self.out)

    def test_source_readonly_and_hash_binding(self):
        old=deepcopy(self.spec)
        result=self.ready()
        p,j,d=_job(self.out/"job.json")
        self.assertEqual(self.spec,old)
        self.assertEqual(d,result["job_sha256"])
        self.assertEqual(result["action"],"edit_copy")
        self.assertEqual(len(result["retained"]),6)
        self.assertEqual(result["changes"],dict(A_seat="remove",B_seat="add"))
        self.assertEqual(j["edit"]["before"],old["mates"])
        for k,v in self.contents.items():
            self.assertEqual((self.src/k).read_bytes(),v)
            self.assertEqual((p.parent/"model"/k).read_bytes(),v)
            self.assertEqual(j["edit"]["files"][k],sha256(v).hexdigest())
        with self.assertRaises(FileExistsError):
            self.ready()
        with self.assertRaises(ValueError):
            mate_edit(self.spec,self.src,self.names,self.patch,self.src/"bad")

    def test_reject_staged_substitution_and_extra_part(self):
        self.ready()
        extra=self.out/"model/Foreign.SLDPRT"
        extra.write_bytes(b"fake")
        with self.assertRaises(ValueError):
            _job(self.out/"job.json")
        extra.unlink()
        (self.out/"model/RockerDrive.SLDASM").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            _job(self.out/"job.json")

    def test_identity_binding(self):
        for name in ("LongBar-2","ShortBar-2","../LongBar-1","LongBar-01","LongBar-1\n",None):
            self.names["Base"]=name
            with self.assertRaises(ValueError):
                self.ready()
            self.assertFalse(self.out.exists())

    def test_replacement_and_unknown_operation(self):
        self.patch["replace"]=[dict(self.patch["add"][0],id="A_seat")]
        self.patch.update(remove=[],add=[])
        answer=mate_patch(self.spec,self.patch)
        self.assertEqual(answer["changes"],{"A_seat":"replace"})
        self.assertEqual(answer["request"]["mates"][-1]["a"]["instance"],"Rocker")
        for bad in (dict(self.patch,remove=["A_seat"]),dict(self.patch,remove=["unknown"]),
                    dict(self.patch,replace=[]),dict(self.patch,add=[self.spec["mates"][0]]),
                    dict(self.patch,edit_original=True)):
            with self.assertRaises(ValueError):
                mate_patch(self.spec,bad)

    def test_shape_and_manifest_rules(self):
        self.ready()
        _,job,_=_job(self.out/"job.json")
        for field,value in (("before",job["mates"]),("files",{}),("names",{})):
            with self.assertRaises(ValueError):
                validate_edit(dict(job,edit=dict(job["edit"],**{field:value})))

    def test_extra_examples(self):
        root=self.root/"new"
        subprocess.run([sys.executable,"-B","-S",BASE/"extra.py",root],check=True)
        self.assertEqual({p.name:json.loads(p.read_bytes()) for p in EX.glob("*.json")},
                         {p.name:json.loads(p.read_bytes()) for p in root.glob("*.json")})

    def test_drive_disk(self):
        hub=load("extra/hub")
        intent=load("extra/hub-intent")
        ok=mate_diagnose(hub,intent)
        self.assertEqual((ok["status"],ok["instantaneous_dof"]),("OK",1))
        hub["mates"].pop()
        failed=mate_diagnose(hub,intent)
        self.assertEqual(failed["status"],"FAIL")
        self.assertGreater(failed["instantaneous_dof"],1)
        gear=load("extra/gear_pair")
        self.assertEqual(mate_diagnose(gear,load("diagnostics/gear"))["status"],"OK")

    def test_disk_invalid(self):
        for key,n in (("width_mm",50),("profile","ellipse")):
            doc=load("extra/hub")
            doc["parts"][2]["plate"][key]=n
            with self.assertRaises(ValueError):
                mate_list(doc)
        doc=load("extra/hub")
        doc["parts"][2]["plate"]["holes"].append(dict(x_mm=3,y_mm=3,diameter_mm=2))
        with self.assertRaisesRegex(ValueError,"disk boundary"):
            mate_list(doc)

    def test_incomplete_edit_metadata(self):
        for job in (None, {}, {"edit":{}}, dict(self.spec,edit=None)):
            with self.assertRaises(ValueError):
                validate_edit(job)
        for bad in ([None],["A_seat", "a_SEAT"],[self.spec["mates"][0]]):
            with self.assertRaises(ValueError):
                mate_patch(self.spec,dict(self.patch,remove=bad))
