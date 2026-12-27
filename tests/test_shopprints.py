"""Measured STEP, installed geometry, rendered-mark defects and pinned evidence."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import pi
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree.ElementTree import fromstring, tostring, SubElement

from mechrunbook import api, shopprints
from mechrunbook.shopprints import intent

EXAMPLES=Path(__file__).resolve().parents[1]/"examples"/"shopprints"


def read(name):
    return json.loads((EXAMPLES/(name+".json")).read_bytes())


class Schema(unittest.TestCase):
    def test_discovery(self):
        self.assertIn("shopprints",api.tools()["tools"])
        for example in ("guide","assembly","conflict"):
            intent.validate(read(example))

    def test_revision_units_and_material(self):
        for key,value in (("revision","C"),("schema",True),("units","cm"),("bogus",None)):
            with self.assertRaises(ValueError):
                intent.validate(dict(read("guide"),**{key:value}))
        for key,value in (("revision","C"),("material","=SUM(1)")):
            req=read("guide")
            req["parts"]["Guide"][key]=value
            with self.assertRaises(ValueError):
                intent.validate(req)

    def test_pose(self):
        for basis in ([[1,0,0],[0,1,0],[0,0,-1]],[[1,0,0],[1,1,0],[0,0,1]]):
            req=read("assembly")
            req["instances"][1]["basis"]=basis
            with self.assertRaises(ValueError):
                intent.validate(req)
        req=read("assembly")
        req["instances"][2]["id"]=req["instances"][1]["id"]
        with self.assertRaises(ValueError):
            intent.validate(req)

    def test_bad_tolerances(self):
        for t in ([0,0],[.3,-.1],[-800,3],[False,1],[-.1,.12345678]):
            req=read("guide")
            req["requirements"][0]["tolerance_mm"]=t
            with self.assertRaises(ValueError):
                intent.validate(req)

    def test_datum_and_axis(self):
        req=read("guide")
        req["controls"][1]["datums"]=["A","X"]
        with self.assertRaises(ValueError):
            intent.validate(req)
        req=read("guide")
        req["requirements"][-1]["axis"]="Z"
        with self.assertRaises(ValueError):
            intent.validate(req)

    def test_source(self):
        req=read("guide")
        for bad in ("../part.stp","part:name.stp","part.txt","/part.stp","a/../p.step","a\\b.stp"):
            req["parts"]["Guide"]=dict(step=bad,sha256="0"*64,revision="B")
            with self.assertRaises(ValueError):
                intent.validate(req)


@unittest.skipUnless(find_spec("OCP"),"optional geometry bindings")
class Drawing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=TemporaryDirectory()
        cls.root=Path(cls.temp.name)
        cls.guide=read("guide")
        cls.sheet=cls.root/"guide"
        cls.result=shopprints.build(cls.guide,out=cls.sheet)
        cls.blob=(cls.sheet/"part-001.step").read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_body_and_section(self):
        result=self.result
        self.assertEqual(result["status"],"SCREENED")
        self.assertEqual(result["paper"]["issues"],[])
        self.assertEqual(result["manufacturing_status"],"UNVERIFIED")
        self.assertFalse(any(result[k+"_release"] for k in ("safety","manufacturing","engineering")))
        self.assertEqual(result["projection"]["section"]["loops"],3)
        self.assertAlmostEqual(result["projection"]["section"]["area_mm2"],112*14-2*(12*10+20*4))
        expected=112*54*14-2*pi*(6**2*10+10**2*4)
        self.assertAlmostEqual(result["parts"]["Guide"]["volume_mm3"],expected,places=5)
        self.assertEqual(result["coverage"]["unreferenced_full_cylinders"],[])
        self.assertEqual(result["dimensions"][3]["measured_mm"],[12,12])
        self.assertGreater(result["projection"]["views"]["XZ"]["hidden"]["Guide"],0)

    def test_other_section_normals(self):
        for axis,level,area in [("Z",12,112*54-2*pi*100),("X",20,54*14-12*10-20*4)]:
            req=dict(self.guide,section=dict(axis=axis,at_mm=level))
            self.assertAlmostEqual(shopprints.build(req)["projection"]["section"]["area_mm2"],area,places=5)
        with self.assertRaises(ValueError):
            shopprints.build(dict(self.guide,section=dict(axis="X",at_mm=0)))

    def test_external_step_and_relocation(self):
        target=self.root/"odd-name.STP"
        target.write_bytes(self.blob)
        survey=shopprints.survey(target)
        self.assertEqual(survey["sha256"],sha256(self.blob).hexdigest())
        spec=dict(step=target.name,sha256=survey["sha256"],revision="B",material="C45")
        req=dict(self.guide,parts={"Guide":spec})
        out=self.root/"roundtrip"
        result=shopprints.build(req,out=out,base_dir=self.root)
        target.unlink()
        self.assertEqual(result["status"],"SCREENED")
        self.assertTrue(shopprints.verify(out,expect_sha256=result["manifest_sha256"])["verified"])
        with self.assertRaises(ValueError):
            shopprints.build(req,sources={"Guide":self.blob+b" "})
        with self.assertRaises(ValueError):
            shopprints.build(req,sources={"Guide":self.blob},out=out)
        path=out/"part-001.step"
        path.write_bytes(self.blob+b" ")
        with self.assertRaises(ValueError):
            shopprints.verify(out,expect_sha256=result["manifest_sha256"])

    def test_named_assembly_and_wrong_placement(self):
        from mechrunbook.shopprints import brep
        from mechrunbook.assembly.engine import _stable
        from mechrunbook.solid import kernel as k
        a=k.make(dict(op="box",size=[32,32,12]),{})
        b=k.make(dict(op="cylinder",origin=[16,16,12],radius=6,height=15),{})
        data=_stable(k.step_bytes(brep.compound([a,b])))
        m=shopprints.survey(data)
        instances=[dict(id=f"item{i}",part=f"p{i}",products=[v["product"]],bounds_mm=v["bounds_mm"],
                        centroid_mm=v["centroid_mm"],volume_mm3=v["volume_mm3"])
                   for i,v in enumerate(m["bodies"])]
        req=dict(revision="B",schema=1,units="mm",drawing="A-1",title="Stack",
                 exchange=dict(sha256=m["sha256"],revision="B",step="body.step"),
                 parts=dict(p0=dict(revision="B"),p1=dict(revision="B")),instances=instances[::-1],
                 requirements=[dict(id="H",kind="span",axis="Z",nominal_mm=27,tolerance_mm=[-.1,.1])])
        source={"exchange":data}
        result=shopprints.build(req,sources=source)
        self.assertEqual(result["status"],"SCREENED")
        self.assertEqual(len(result["instances"]),2)
        instances[0]["bounds_mm"][0]+=1
        with self.assertRaises(ValueError):
            shopprints.build(req,sources=source)
        instances[0]["products"]=instances[1]["products"]
        with self.assertRaises(ValueError):
            shopprints.build(req,sources=source)

    def test_shared_step_product(self):
        from mechrunbook.assembly.engine import _stable
        from mechrunbook.shopprints import brep
        from mechrunbook.solid import kernel as k
        block=k.make(dict(op="box",size=[12,10,6]),{})
        instances=[dict(id=f"item{i}",part="Block",xyz_mm=[20*i,0,0]) for i in range(2)]
        data=_stable(k.step_bytes(brep.compound(brep.compose({"Block":block},instances).values())))
        m=shopprints.survey(data)
        products=[r["product"] for r in m["bodies"]]
        self.assertEqual(len(set(products)),2)
        req=dict(revision="T",schema=1,units="mm",drawing="A-4",title="Pair",
                 exchange=dict(sha256=m["sha256"],revision="T",step="shared.step"),
                 parts=dict(Block=dict(revision="T")),
                 instances=[dict(id=f"item{i}",part="Block",products=[x]) for i,x in enumerate(products)],
                 requirements=[dict(id="L",kind="span",axis="X",nominal_mm=32,tolerance_mm=[-.1,.1])])
        result=shopprints.build(req,sources={"exchange":data})
        self.assertEqual(result["status"],"SCREENED")
        self.assertEqual(result["bom"][0]["quantity"],2)

    def test_occluded_item(self):
        req=read("assembly")
        req["parts"]["Guide"]["solid"]=dict(schema=1,result="stock",features=[
            dict(id="stock",op="box",size=[112,54,40])])
        # Deliberate overlapping volumes to exercise concealment. No interference assertion.
        req["section"]["at_mm"]=5
        req["requirements"][-1]["nominal_mm"]=40
        for i in (1,2):
            req["instances"][i]["xyz_mm"][2]=3
        result=shopprints.build(req,out=self.root/"concealed")
        self.assertEqual(result["projection"]["isolated_items"][0]["part"],"Pin")
        self.assertTrue((self.root/"concealed"/"details-01.svg").exists())

    def test_defective_intent(self):
        negative=shopprints.build(read("conflict"))
        self.assertEqual(negative["status"],"FAIL")
        self.assertEqual({r[0] for r in negative["issues"]},{"OVERDIMENSION","NOMINAL_MISMATCH"})
        req=read("guide")
        req["features"]["Bottom"]["point_mm"]=[20,27,0]
        req["features"]["ReliefR"]["point_mm"][2]=17
        missing=shopprints.build(req)
        self.assertEqual(missing["status"],"FAIL")
        self.assertEqual(len([r for r in missing["issues"] if r[0]=="REFERENCE"]),2)
        self.assertIn("UNBOUND_DIMENSION",{r[0] for r in missing["issues"]})
        self.assertEqual(shopprints.build(dict(self.guide,requirements=[]))["status"],"UNVERIFIED")

    def test_balloons_and_actual_bom(self):
        req=read("assembly")
        out=self.root/"installed"
        result=shopprints.build(req,out=out)
        self.assertEqual(result["status"],"SCREENED")
        self.assertEqual([m["quantity"] for m in result["bom"]],[1,2])
        root=fromstring((out/"sheet.svg").read_bytes())
        keyed={e.get("data-key"):e for e in root}
        self.assertEqual(keyed["balloon.2"].get("data-ref"),"Pin")
        keyed["bom.2"].text="2  Pin  1"
        self.assertIn(["BOM_MISMATCH","bom.2"],shopprints.audit(req,tostring(root))["issues"])

    def test_moved_and_conflicting_labels(self):
        root=fromstring((self.sheet/"sheet.svg").read_bytes())
        labels={e.get("data-key"):e for e in root}
        root.set("data-revision","OLD")
        root.remove(labels["dim.H"])
        root.append(deepcopy(labels["dim.D2"]))
        labels["dim.D1"].text="D1  10"
        labels["dim.D1"].set("data-ref","elsewhere")
        for k in ("x","y"):
            labels["dim.W"].set(k,labels["dim.L"].get(k))
        labels["note.1"].set("x","65")
        labels["note.1"].set("y","101")
        extra=SubElement(root,"{http://www.w3.org/2000/svg}text",x="20",y="20",
                         **{"font-size":"3","data-key":"dim.fake"})
        extra.text="extra"
        leads=[e for e in root if e.get("data-role")=="leader"]
        leads[0].set("points","20,20 120,120")
        leads[1].set("points","20,120 120,20")
        failed=shopprints.audit(self.guide,tostring(root),out=self.root/"regenerated")
        self.assertTrue({"TEXT_OVERLAP","TEXT_OBSTRUCTION","LEADER_CROSSING","DUPLICATE","WRONG_REFERENCE",
                         "MISSING","EXTRA","CONFLICT","LABEL_MOVED","STALE","SVG_CONTENT_CHANGED"}
                        <= {row[0] for row in failed["issues"]})
        self.assertEqual(failed["status"],"FAIL")
        self.assertEqual(failed["rebuilt_status"],"SCREENED")
        self.assertEqual(failed["manifest_sha256"],self.result["manifest_sha256"])

    def test_bad_step(self):
        with self.assertRaises(ValueError):
            shopprints.survey(b"unrelated bytes")
        with self.assertRaises(ValueError):
            shopprints.survey(b"ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;")

    def test_direction_conflict_and_limits(self):
        req=read("guide")
        req["controls"][1].update(kind="parallelism",datums=["A"])
        result=shopprints.build(req)
        self.assertIn(["CONTROL_DIRECTION","GuideL"],result["issues"])
        self.assertEqual(result["dimensions"][3]["limits_mm"],[12,12.018])

    def test_geometry_only_mutation(self):
        blob=(self.sheet/"sheet.svg").read_bytes()
        self.assertEqual(shopprints.audit(self.guide,blob)["issues"],[])
        root=fromstring(blob)
        next(e for e in root if e.get("data-layer")=="VISIBLE").set("stroke","white")
        self.assertIn(["SVG_CONTENT_CHANGED"],shopprints.audit(self.guide,tostring(root))["issues"])

    def test_exchange_layers(self):
        lines=(self.sheet/"sheet.dxf").read_text("ascii").splitlines()
        self.assertEqual(lines[-2:],["0","EOF"])
        pairs=list(zip(lines[::2],lines[1::2],strict=True))
        self.assertIn(("9","$INSUNITS"),pairs)
        self.assertTrue({"VISIBLE","HIDDEN","DIM","HATCH","TEXT"} <= {s for code,s in pairs if code=="8"})
        self.assertEqual(pairs.count(("0","LWPOLYLINE")),self.result["paper"]["paths"])
        self.assertEqual(pairs.count(("0","TEXT")),self.result["paper"]["texts"])

    def test_pinned_replay(self):
        out=self.root/"check"
        pin=shopprints.build(self.guide,out=out)["manifest_sha256"]
        with self.assertRaises(ValueError):
            shopprints.verify(out,expect_sha256="0"*64)
        for p in ("added.txt","sheet.svg","sheet.dxf","bom.csv","result.json","manifest.json","input.json"):
            f=out/p
            before=f.read_bytes() if f.exists() else None
            f.write_bytes(b"[]")
            with self.assertRaises(ValueError):
                shopprints.verify(out,expect_sha256=pin)
            if before is None:
                f.unlink()
            else:
                f.write_bytes(before)
        (out/"sheet.svg").unlink()
        with self.assertRaises(ValueError):
            shopprints.verify(out,expect_sha256=pin)

