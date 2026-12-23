"""Offline mate requests, geometric identity and file staging. No CAD entry points."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook.sw import mate_add, mate_insert, mate_list, mate_prepare, mate_resolve

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT/"examples"/"sw"/"mates"


def load(stem):
    return json.loads((SAMPLES/(stem+".json")).read_bytes())


class MateRecipes(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.temp = Path(folder.name).resolve()
        self.out = self.temp/"prepared set"
        self.rocker = load("rocker")
        self.catalog = load("catalog")

    def cli(self, *args, code=0, data=b""):
        proc = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "sw", *args],
                              input=data, capture_output=True, timeout=20, cwd=ROOT)
        self.assertEqual(proc.returncode, code, proc.stdout+proc.stderr)
        self.assertFalse(proc.stderr)
        value = json.loads(proc.stdout)
        self.assertEqual(value["native_status"], "NOT_RUN")
        if code == 2:
            self.assertEqual(value["status"], "ERROR")
        return value

    def test_reproducible_examples(self):
        subprocess.run([sys.executable, "-B", "-S", SAMPLES/"fixture.py", self.out],
                       check=True, capture_output=True, timeout=20, cwd=ROOT)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                         sorted(p.name for p in SAMPLES.glob("*.json")))
        for path in self.out.iterdir():
            self.assertEqual(json.loads(path.read_bytes()), load(path.stem))

    def test_prepare_discovery(self):
        result = mate_prepare(load("discover"),self.out)
        self.assertEqual(result["job_sha256"],self.catalog["job_sha256"])
        self.assertEqual(result["status"],"PREPARED")
        self.assertEqual(result["action"],"discover")
        self.assertEqual(result["mates"],0)
        self.assertEqual(set(self.out.iterdir()),{self.out/"job.json"})
        with self.assertRaises(FileExistsError):
            mate_prepare(load("discover"),self.out)

    def test_list_repeated_instances(self):
        result = mate_list(self.rocker)
        self.assertEqual(result["base"],"Base")
        self.assertEqual([x["id"] for x in result["instances"] if x["file"]=="LongBar.SLDPRT"],
                         ["Base","Rocker","Coupler"])
        self.assertEqual(result["mates"],self.rocker["mates"])
        self.assertFalse(result["client_drag_verified"])
        self.assertFalse(result["references_verified"])
        result["mates"].clear()
        self.assertEqual(len(self.rocker["mates"]),7)

    def test_resolution_by_instance(self):
        result = mate_resolve(self.rocker,self.catalog)
        self.assertEqual(result["status"],"RESOLVED")
        self.assertFalse(result["provenance_verified"])
        closure = result["bindings"][-1]
        self.assertEqual(closure["id"],"B_axis")
        self.assertEqual((closure["a"]["instance"],closure["b"]["instance"]),("Rocker","Coupler"))
        self.assertEqual(closure["a"]["file"], closure["b"]["file"])
        self.assertEqual(closure["a"]["key"], closure["b"]["key"])

    def test_incremental_composition(self):
        start = load("discover")
        draft = deepcopy(start)
        for step in self.rocker["mates"]:
            result = mate_add(draft,step)
            self.assertEqual(result["status"],"DRAFT")
            draft = result["request"]
        self.assertEqual(start, load("discover"))
        self.assertEqual(result["disconnected"], [])
        self.assertEqual(draft,self.rocker)
        self.assertEqual(mate_prepare(draft,self.out)["mates"],7)

    def test_insert_reuse_and_new_part(self):
        guide = load("guide")
        seed = dict(guide, operation="discover", instances=guide["instances"][:1],
                    parts=guide["parts"][:1], mates=[])
        fresh = mate_insert(seed,guide["instances"][1],guide["parts"][1])
        copy = mate_insert(fresh,dict(guide["instances"][1],id="Another",origin_mm=[60,0,5]))
        self.assertEqual([len(x["instances"]) for x in (seed,fresh,copy)],[1,2,3])
        self.assertEqual(copy["parts"],guide["parts"])
        with self.assertRaises(ValueError):
            mate_insert(copy,dict(guide["instances"][1],id="another"))

    def test_disconnected_draft_rejected_by_prepare(self):
        result = mate_add(load("discover"),load("first"))
        self.assertEqual(result["disconnected"],["Coupler","Rocker"])
        with self.assertRaisesRegex(ValueError,"disconnected"):
            mate_prepare(result["request"],self.out)
        self.assertFalse(self.out.exists())

    def test_unlocked_only(self):
        for wrong in (dict(kind="lock"),dict(lock=True),dict(fixed=True),dict(lock_rotation=1)):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                mate_add(load("discover"),dict(load("first"),**wrong))

    def test_ambiguous_missing_wrong_and_area(self):
        hole = next(f for f in self.catalog["faces"] if f["instance"] == "Base"
                    and f["key"] == "synthetic-hole0")
        self.catalog["faces"].remove(hole)
        with self.assertRaisesRegex(ValueError,"0 catalog matches"):
            mate_resolve(self.rocker,self.catalog)
        # Opposite axis direction and another point on the line describe the same bore.
        self.catalog["faces"].append(dict(hole,direction=[0,0,-1],point_mm=[5,5,20]))
        mate_resolve(self.rocker,self.catalog)
        self.catalog["faces"].append(dict(hole,key="smaller",area_mm2=20))
        with self.assertRaisesRegex(ValueError,"2 catalog matches"):
            mate_resolve(self.rocker,self.catalog)
        self.rocker["mates"][0]["a"]["area_mm2"] = hole["area_mm2"]
        resolved = mate_resolve(self.rocker,self.catalog)
        self.assertEqual(resolved["bindings"][0]["a"]["key"],hole["key"])

    def test_catalog_lies(self):
        for patch in (dict(file="Foreign.SLDPRT"),dict(key=""),dict(instance="Foreign"),
                      dict(area_mm2=-1),dict(direction=[1,1,1]),dict(fake=0)):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                cat = deepcopy(self.catalog)
                cat["faces"][0].update(patch)
                mate_resolve(self.rocker,cat)
        self.catalog["faces"].append(deepcopy(self.catalog["faces"][0]))
        with self.assertRaisesRegex(ValueError,"duplicate face key"):
            mate_resolve(self.rocker,self.catalog)

    def test_wrong_instance_axis_plane_and_pose(self):
        for i,side,patch in ((0,"a",dict(instance="Rocker")),(0,"b",dict(instance="Base")),
                             (1,"a",dict(direction=[0,0,-1])),(1,"a",dict(point_mm=[0,0,0])),
                             (2,"b",dict(radius_mm=2.01)),(6,"b",dict(point_mm=[5,5,5]))):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                r = deepcopy(self.rocker)
                r["mates"][i][side].update(patch)
                mate_list(r)
        self.rocker["instances"][2]["origin_mm"][1] += .01
        with self.assertRaisesRegex(ValueError,"axes"):
            mate_list(self.rocker)

    def test_duplicate_reversed_geometric_pair(self):
        step = load("first")
        step["a"],step["b"] = step["b"],step["a"]
        step["id"] = "Duplicate"
        step["b"].update(direction=[0,0,-1], point_mm=[5,5,5])
        with self.assertRaisesRegex(ValueError,"duplicate mate"):
            mate_add(self.rocker,step)

    def test_rigid_transform(self):
        for bad in ([1,0,0,0,-1,0,0,0,1], [1,0,0,0,.9999,0,0,0,1],
                    [1,0,0,0,1,0,0,.01,1], [True,0,0,0,1,0,0,0,1]):
            d = load("discover")
            d["instances"][1]["rotation"] = bad
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                mate_list(d)

    def test_file_and_id_rules(self):
        for bad in ("../Bar.SLDPRT","A.sldprt","NUL.SLDPRT","A.B.SLDPRT","1.SLDPRT","RockerDrive.SLDPRT"):
            d = load("discover")
            d["parts"][1]["file"] = d["instances"][1]["file"] = bad
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                mate_list(d)
        for patch in (dict(base="base"),dict(schema=True),dict(unknown=0),
                      dict(name="longbar"),dict(operation="discover"),dict(source_dir="wrong")):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                mate_list(dict(self.rocker,**patch))

    def test_gear_requires_two_supported_shafts(self):
        job = load("gear")
        self.assertEqual(mate_list(job)["mates"][-1]["kind"],"gear")
        for patch in (dict(numerator=0),dict(denominator=0),dict(reverse=True),dict(reverse=2),
                      dict(denominator=5e-324),dict(alignment="aligned")):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                bad = deepcopy(job)
                bad["mates"][-1].update(patch)
                mate_list(bad)
        with self.assertRaisesRegex(ValueError,"disconnected"):
            mate_list(dict(job,mates=job["mates"][:2]+job["mates"][-1:]))

    def test_guide_limits_and_other_mate_kinds(self):
        job = load("guide")
        step = job["mates"][-1]
        self.assertEqual(mate_list(job)["mates"][-1]["max_mm"],90)
        for patch in (dict(min_mm=24),dict(max_mm=10),dict(distance_mm=19.999),
                      dict(flip=1.0),dict(min_mm=-1),dict(alignment="opposed")):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                bad = deepcopy(job)
                bad["mates"][-1].update(patch)
                mate_list(bad)
        # Isolate an individual mate. Do not imply that it fully guides the slider.
        for kind,keys in (("distance",("distance_mm","flip")),("parallel",())):
            one = {k:step[k] for k in ("id","alignment","a","b",*keys)}
            mate_list(dict(job,mates=[dict(one,kind=kind)]))

    def test_import_and_generate_mixed(self):
        src = self.temp/"local source"
        src.mkdir()
        file = "LongBar.SLDPRT"
        data = b"offline staging unit test"
        (src/file).write_bytes(data)
        request = dict(self.rocker,source_dir=src.name)
        request["parts"][0] = dict(file=file,sha256=sha256(data).hexdigest())
        with self.assertRaises(ValueError):
            mate_prepare(request,src/"unsafe",base=self.temp)
        result = mate_prepare(request,self.out,base=self.temp)
        self.assertEqual(result["imported"],1)
        self.assertEqual(result["generated"],1)
        self.assertEqual((self.out/"model"/file).read_bytes(),data)
        job = (self.out/"job.json").read_bytes()
        self.assertNotIn("source_dir",json.loads(job))
        self.assertEqual(result["job_sha256"],sha256(job).hexdigest())
        (src/file).write_bytes(data+b"!")
        with self.assertRaisesRegex(ValueError,"digest mismatch"):
            mate_prepare(request,self.temp/"changed",base=self.temp)
        self.assertFalse((self.temp/"changed").exists())

    def test_one_candidate_against_discovery(self):
        result = mate_resolve(load("discover"),self.catalog,candidate=load("first"))
        self.assertEqual([x["id"] for x in result["bindings"]],["O_axis"])
        result = self.cli("mate-resolve",SAMPLES/"discover.json","--catalog",SAMPLES/"catalog.json",
                          "--mate",SAMPLES/"first.json")
        self.assertEqual([x["id"] for x in result["bindings"]],["O_axis"])
        with self.assertRaises(ValueError):
            mate_resolve(load("discover"),self.catalog)

    def test_cli_add_instance(self):
        item = dict(self.rocker["instances"][1],id="Arm",origin_mm=[0,0,20])
        file = self.temp/"instance.json"
        file.write_text(json.dumps(item),encoding="utf-8")
        draft = self.cli("mate-add",SAMPLES/"discover.json","--instance",file)
        self.assertEqual(draft["request"]["instances"][-1],item)
        self.assertEqual(len(draft["request"]["parts"]),2)
        self.cli("mate-add",SAMPLES/"discover.json","--instance",file,
                 "--mate",SAMPLES/"first.json",code=2)

    def test_cli(self):
        req = SAMPLES/"rocker.json"
        self.assertEqual(len(self.cli("mate-list",req)["mates"]),7)
        answer = self.cli("mate-resolve",req,"--catalog",SAMPLES/"catalog.json")
        self.assertEqual(len(answer["bindings"]),7)
        draft = self.cli("mate-add",SAMPLES/"discover.json","--mate",SAMPLES/"first.json",
                         "--out",self.temp/"draft")
        self.assertEqual(json.loads(Path(draft["artifact"]).read_bytes()),draft["request"])
        self.cli("mate-prepare",draft["artifact"],"--out",self.out,code=2)
        result = self.cli("mate-prepare","-","--out",self.out,data=req.read_bytes())
        self.assertEqual(json.loads(Path(result["artifact"]).read_bytes()),self.rocker)
        self.cli("mate-list","-",data=b'{"schema":1,"schema":2}',code=2)
