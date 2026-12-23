"""Portable, offline geometry selection, assembly composition and diagnosis tests."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook.sw import mate_catalog, mate_compose, mate_prepare, mate_resolve, tools


ROOT = Path(__file__).resolve().parents[1]
EX = ROOT/"examples/sw/mates/transmission"


def read(name):
    return json.loads((EX/(name+".json")).read_bytes())


class Composition(unittest.TestCase):
    def setUp(self):
        self.spec = read("discover")
        self.plan = read("plan")
        self.intent = read("intent")
        self.cat = mate_catalog(self.spec)

    def compile(self, **kwargs):
        return mate_compose(self.spec, self.plan, **kwargs)

    def test_stock_to_job(self):
        original = deepcopy((self.spec,self.plan,self.cat))
        result = self.compile(intent=self.intent,catalog=self.cat)
        self.assertEqual(original,(self.spec,self.plan,self.cat))
        self.assertFalse(result["cad_started"] or result["references_verified"] or result["client_drag_verified"])
        self.assertEqual(result["status"],"COMPOSED")
        self.assertEqual(self.compile()["request"],result["request"])
        self.assertEqual(len(result["bindings"]),12)
        self.assertEqual(result["diagnosis"]["instantaneous_dof"],1)
        self.assertAlmostEqual(result["diagnosis"]["responses"][-1]["gains"][0],2.5)
        self.assertEqual(result["request"]["mates"][0]["kind"],"concentric")
        self.assertEqual(len([r for r in self.cat["faces"] if r["surface"]=="line"]),36)
        with TemporaryDirectory() as d:
            info = mate_prepare(self.spec,Path(d)/"input")
            self.assertEqual(info["job_sha256"],self.cat["job_sha256"])
            job = mate_prepare(result["request"],Path(d)/"assembled")
            self.assertEqual(job["mates"],12)
            self.assertEqual(mate_resolve(result["request"],self.cat)["bindings"],result["bindings"])
        for name in ("mate-catalog","mate-compose"):
            self.assertIn(name,tools()["tools"])

    def test_world_selectors_rotated_frame(self):
        def rotate(v):
            return [-v[1],v[0],v[2]]

        def point(p):
            return [v+d for v,d in zip(rotate(p),[20,-10,5])]

        for body in self.spec["instances"]:
            body.update(rotation=[0,1,0,-1,0,0,0,0,1],origin_mm=point(body["origin_mm"]))
        for q in self.plan["entities"].values():
            q["direction"] = rotate(q["direction"])
            if "through_mm" in q:
                q["through_mm"] = point(q["through_mm"])
        for part in self.intent["inputs"]+self.intent["followers"]:
            part["axis"] = rotate(part["axis"])
            if "point_mm" in part:
                part["point_mm"] = point(part["point_mm"])
        report = self.compile(intent=self.intent)
        self.assertEqual(report["status"],"COMPOSED")
        self.assertEqual(report["request"]["mates"][-1]["a"]["direction"],[1,0,0])

    def test_catalog_edge_order_and_axis_polarity(self):
        before = self.compile()["request"]
        for f in self.cat["faces"]:
            if f["surface"]=="line":
                f["point_mm"]=[p+n*f["length_mm"] for p,n in zip(f["point_mm"],f["direction"])]
            if f["surface"]!="plane":
                f["direction"]=[-n for n in f["direction"]]
        self.cat["faces"].reverse()
        self.assertEqual(self.compile(catalog=self.cat)["request"],before)

    def test_refuses_ambiguous_edge_and_extrapolation(self):
        edge = self.plan["entities"]["OutRackEdge"]
        saved = edge.pop("through_mm")
        with self.assertRaisesRegex(ValueError,"4 matches"):
            self.compile()
        edge["through_mm"]=[170,*saved[1:]]
        with self.assertRaisesRegex(ValueError,"0 matches"):
            self.compile()
        edge["through_mm"]=saved
        edge["length_mm"]=120
        self.assertEqual(self.compile()["status"],"COMPOSED")
        edge["length_mm"]=121
        with self.assertRaisesRegex(ValueError,"0 matches"):
            self.compile()

    def test_wrong_catalog_and_instance(self):
        for field,value in (("file","Unexpected.SLDPRT"),("instance","Absent")):
            bad=deepcopy(self.cat)
            bad["faces"][0][field]=value
            with self.assertRaises(ValueError):
                self.compile(catalog=bad)
        self.cat["faces"].append(dict(self.cat["faces"][0],key="different"))
        with self.assertRaisesRegex(ValueError,"matches"):
            self.compile(catalog=self.cat)
        self.spec["name"]="Other"
        with self.assertRaisesRegex(ValueError,"different discovery"):
            self.compile(catalog=self.cat)

    def test_wrong_direction_magnitude_and_free_hub(self):
        for mid,key,value,issue in (("OutRackDrive","reverse",1,"wrong_direction"),
                                    ("OutRackDrive","pitch_diameter_mm",45,"wrong_ratio"),
                                    ("LargeBore","kind","concentric","relative_rotation")):
            self.plan = read("plan")
            step = next(r for r in self.plan["mates"] if r["id"]==mid)
            step[key]=value
            report = self.compile(intent=self.intent)
            self.assertEqual(report["status"],"FAIL")
            self.assertIsNone(report["request"])
            self.assertIn(issue,[r["code"] for r in report["diagnosis"]["issues"]])

    def test_import_requires_catalog(self):
        for part in self.spec["parts"]:
            part.pop("plate")
            part["sha256"]="a"*64
        with self.assertRaisesRegex(ValueError,"supplied discovery"):
            self.compile()
        job = json.dumps(self.spec,sort_keys=True,separators=(",",":")).encode()
        self.cat["job_sha256"] = sha256(job).hexdigest()
        self.assertEqual(self.compile(catalog=self.cat)["catalog_source"],"supplied")

    def test_compact_hub_and_wrong_seat(self):
        self.spec["instances"]=self.spec["instances"][:3]
        self.spec["parts"]=self.spec["parts"][:3]
        self.spec["instances"][2]["origin_mm"][2]=13
        self.plan["mates"]=[self.plan["mates"][0],dict(id="Hub",kind="shaft_hub",a="ShaftAxis",
                b="SmallAxis",seat_a="ShaftTop",seat_b="SmallTop")]
        self.plan["entities"]={k:self.plan["entities"][k] for k in
            ("BedAxis","ShaftAxis","BedBottom","ShaftBottom","SmallAxis","SmallTop")}
        self.plan["entities"]["ShaftTop"]=dict(instance="Shaft",surface="plane",direction=[0,0,1])
        self.assertEqual([s["kind"] for s in self.compile()["request"]["mates"]],
                         ["concentric","coincident","concentric_locked","coincident"])
        self.plan["mates"][1]["seat_b"]="BedBottom"
        with self.assertRaisesRegex(ValueError,"axial seat"):
            self.compile()

    def test_invalid_plan_rejected(self):
        for change in ("unit","unused","bad_key","nominal","wrong_surface","field","bad_id"):
            self.plan=read("plan")
            sel=self.plan["entities"]
            if change=="unit":sel["BedAxis"]["direction"]=[0,0,2]
            if change=="unused":sel["Spare"]=sel["BedAxis"]
            if change=="bad_key":sel["BedAxis"]["key"]="stock_0"
            if change=="nominal":sel["InRackEdge"].pop("direction")
            if change=="wrong_surface":sel["InRackEdge"]["area_mm2"]=10
            if change=="field":self.plan["mates"][0]["flip"]=0
            if change=="bad_id":sel["bedaxis"]=sel["BedAxis"]
            with self.assertRaises(ValueError,msg=change):
                self.compile()

    def test_cli_does_not_export_bad_design(self):
        with TemporaryDirectory() as d:
            dest=Path(d)/"draft"
            plan=Path(d)/"input.json"
            args=[sys.executable,"-B","-S","-X","utf8","-m","mechrunbook","sw","mate-compose",
                  EX/"discover.json","--plan",plan,"--intent",EX/"intent.json","--out",dest]
            def call(code):
                plan.write_text(json.dumps(self.plan),encoding="utf-8")
                r=subprocess.run(args,cwd=ROOT,capture_output=True,timeout=30)
                self.assertEqual(r.returncode,code,r.stdout+r.stderr)
                return json.loads(r.stdout)
            self.plan["mates"][-1]["reverse"]=1
            self.assertEqual(call(1)["status"],"FAIL")
            self.assertFalse(dest.exists())
            self.plan=read("plan")
            result=call(0)
            saved=(dest/"request.json").read_bytes()
            self.assertEqual(result["request"],json.loads(saved))
            self.assertEqual(call(2)["status"],"ERROR")
            self.assertEqual((dest/"request.json").read_bytes(),saved)
