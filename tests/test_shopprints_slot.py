"""Through slot topology, measured dimensions and actual visibility of SVG leaders."""
from copy import deepcopy
from importlib.util import find_spec
import json
from math import dist, pi
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree.ElementTree import fromstring, tostring

from mechrunbook import shopprints
from mechrunbook.shopprints import intent


def read(name="slot"):
    source=Path(__file__).resolve().parents[1]/"examples"/"shopprints"/(name+".json")
    return json.loads(source.read_bytes())


def points(line):
    return [tuple(map(float,item.split(","))) for item in line.get("points").split()]


def solid_spec(req):
    return req["parts"]["Plate"]["solid"]


def survey_spec(spec):
    from mechrunbook import solid
    from mechrunbook.solid import kernel
    return shopprints.survey(kernel.step_bytes(solid.shape(spec)))


class SlotSchema(unittest.TestCase):
    def test_new_examples(self):
        for name in ("slot","two-holes"):
            intent.validate(read(name))

    def test_reference_radius_cannot_drive(self):
        for patch in ({"reference":False},{"tolerance_mm":[-.1,.1]},{"reference":1}):
            req=read()
            req["requirements"][5].update(patch)
            with self.assertRaises(ValueError):
                intent.validate(req)

    def test_direction_or_wrong_feature(self):
        for i,patch in ((3,{"feature":"Base"}),(6,{"axis":"Z","between":["Base","Way"]})):
            req=read()
            req["requirements"][i].update(patch)
            with self.assertRaises(ValueError):
                intent.validate(req)
        req=read()
        req["controls"][0]["feature"]="Way"
        with self.assertRaises(ValueError):
            intent.validate(req)


@unittest.skipUnless(find_spec("OCP"),"optional geometry bindings")
class SlotGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory()
        cls.folder=Path(cls.tmp.name)/"plate"
        cls.result=shopprints.build(read(),out=cls.folder)
        cls.step=(cls.folder/"part-001.step").read_bytes()
        cls.svg=(cls.folder/"sheet.svg").read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_measured_profile_section_and_limits(self):
        r=self.result
        self.assertEqual(r["status"],"SCREENED")
        self.assertFalse(r["manufacturing_release"])
        self.assertEqual(r["coverage"]["unreferenced_slots"],[])
        row=r["features"]["Way"]
        self.assertEqual(row["axis"],"Z")
        self.assertEqual(row["long_axis"],"X")
        self.assertEqual(row["width_axis"],"Y")
        self.assertEqual(row["end_centers_mm"],[[41,31,7],[81,31,7]])
        self.assertEqual(row["end_radii_mm"],[7,7])
        self.assertEqual(row["length_limits_mm"],[34,88])
        self.assertEqual(row["side_levels_mm"],[24,38])
        self.assertEqual(row["pitch_mm"],40)
        self.assertEqual(row["depth_mm"],14)
        self.assertEqual(len(row["side_faces"]),2)
        area=124*68-40*14-pi*7**2
        self.assertAlmostEqual(r["projection"]["section"]["area_mm2"],area)
        self.assertAlmostEqual(r["parts"]["Plate"]["volume_mm3"],area*14)
        sizes={d["id"]:d for d in r["dimensions"]}
        self.assertEqual(sizes["L"]["measured_mm"],[54])
        self.assertEqual(sizes["W"]["measured_mm"],[14])
        self.assertEqual(sizes["R"]["measured_mm"],[7,7])
        self.assertEqual(sizes["R"]["derived_from"],"W")
        self.assertEqual(sizes["R"]["limits_mm"],[7,7.03])
        self.assertEqual(sizes["CX"]["measured_mm"],[61])
        self.assertEqual(sizes["CY"]["measured_mm"],[31])
        self.assertTrue(shopprints.verify(self.folder,expect_sha256=r["manifest_sha256"])["verified"])

    def test_svg_from_geometry(self):
        r=self.result
        root=fromstring(self.svg)
        texts={t.get("data-key"):t.text for t in root if t.get("data-key")}
        self.assertIn("(2×R7)",texts["dim.R"])
        self.assertIn("WIDTH / 2",texts["spec.5"])
        for name,size in (("slot_length.X.Way",54),("slot_width.Y.Way",14),
                          ("distance.X.Left/Way",61),("distance.Y.Front/Way",31)):
            line=next(t for t in root if t.get("data-ref")==name and t.get("data-layer")=="DIM")
            self.assertAlmostEqual(dist(*points(line)),size*r["projection"]["ratio"],places=3)
        witness=r["projection"]["leaders"]["Way"]["selected"]
        leader=next(t for t in root if t.get("data-role")=="leader" and t.get("data-ref")=="Way")
        self.assertLess(dist(points(leader)[0],witness["paper_mm"]),.0001)
        x,y,z=witness["first_hit_mm"]
        self.assertAlmostEqual(z,14)
        self.assertTrue(x<41 or x>81)
        self.assertAlmostEqual(min(dist((x,y),(a,31)) for a in (41,81)),7)
        self.assertIn(witness["face_index"],r["features"]["Way"]["end_faces"])
        self.assertLessEqual(witness["visible_edge_gap_paper_mm"],.035)
        self.assertEqual(self.result["paper"]["issues"],[])

    def test_changed_leader_and_missing_slot_dimension(self):
        root=fromstring(self.svg)
        item=next(t for t in root if t.get("data-role")=="leader" and t.get("data-ref")=="Way")
        item.set("points","250,305 278,306")
        root.remove(next(t for t in root if t.get("data-key")=="dim.L"))
        checked=shopprints.audit(read(),tostring(root,encoding="utf-8"))
        self.assertIn(["LEADER_CHANGED","Way"],checked["issues"])
        self.assertIn(["MISSING","dim.L"],checked["issues"])
        self.assertEqual(checked["status"],"FAIL")

    def test_external_step_remeasured_with_wrong_pitch_and_radius(self):
        data=shopprints.survey(self.step)
        self.assertEqual(len(data["slots"]),1)
        req=read()
        req["parts"]["Plate"]=dict(step="stock.step",revision="A",sha256=data["sha256"],material="C45")
        for tag,error in (("L",40),("R",6.8),("CX",59),("W",13.6)):
            next(d for d in req["requirements"] if d["id"]==tag)["nominal_mm"]=error
        report=shopprints.build(req,sources={"Plate":self.step})
        self.assertEqual(report["status"],"FAIL")
        self.assertEqual({r[1] for r in report["issues"] if r[0]=="NOMINAL_MISMATCH"},{"L","R","CX","W"})
        self.assertNotIn(["RADIUS_WIDTH_CONFLICT","Way"],report["issues"])
        self.assertEqual(report["features"]["Way"]["length_mm"],54)
        req["requirements"][5]["nominal_mm"]=6.7
        changed=shopprints.build(req,sources={"Plate":self.step})
        self.assertIn(["RADIUS_WIDTH_CONFLICT","Way"],changed["issues"])

    def test_missing_and_reference_only(self):
        req=read()
        req["requirements"].pop(5)
        with TemporaryDirectory() as temp:
            out=Path(temp)/"drawing"
            self.assertEqual(shopprints.build(req,out=out)["status"],"SCREENED")
            self.assertIn("R7 REF",(out/"sheet.svg").read_text(encoding="utf8"))
        req["requirements"].pop()
        req["requirements"].pop(3)
        r=shopprints.build(req)
        self.assertEqual(r["status"],"UNVERIFIED")
        self.assertIn(["MISSING_SLOT_SIZE","Way","slot_length"],r["pending"])
        self.assertIn(["MISSING_SLOT_POSITION","Way","Y"],r["pending"])

    def test_avoid_dimensioning_the_same_two_walls_twice(self):
        req=read()
        req["features"]["Lower"]=dict(kind="plane",axis="Y",point_mm=[60,24,7])
        req["features"]["Upper"]=dict(kind="plane",axis="Y",point_mm=[60,38,7])
        req["requirements"].append(dict(id="Gap",kind="distance",axis="Y",between=["Lower","Upper"],
                                         nominal_mm=14,tolerance_mm=[0,.06]))
        r=shopprints.build(req)
        self.assertEqual(r["status"],"FAIL")
        self.assertIn(["OVERDIMENSION","Gap"],r["issues"])

    def test_two_holes_not_one_slot(self):
        req=read("two-holes")
        survey=survey_spec(solid_spec(req))
        self.assertEqual(survey["slots"],[])
        self.assertEqual(sum(s.get("full",False) for s in survey["surfaces"]),2)
        r=shopprints.build(req)
        self.assertEqual(r["status"],"FAIL")
        self.assertNotIn("Way",r["features"])
        self.assertIn("REFERENCE",{i[0] for i in r["issues"]})

    def test_reject_open_blind_rectangular_or_interrupted_cut(self):
        for case in ("open","blind","rectangular","interrupted"):
            with self.subTest(case=case):
                req=read()
                spec=solid_spec(req)
                tool=spec["features"][1]
                if case=="open":
                    tool["origin"][0]=-50
                    req["features"]["Way"]["point_mm"][0]=11
                elif case=="blind":
                    tool["origin"][2]=6
                elif case=="rectangular":
                    tool["profile"]=[[34,24],[88,24],[88,38],[34,38]]
                else:
                    # Both rims still look correct but a cross bore interrupts the rails.
                    spec["features"]+=[
                        dict(id="Drill",op="cylinder",axis=[0,1,0],origin=[61,-1,7],height=70,radius=3),
                        dict(id="Cross",op="cut",tool="Drill",base="Slot")]
                    spec["result"]="Cross"
                self.assertEqual(survey_spec(spec)["slots"],[])
                r=shopprints.build(req)
                self.assertIn("REFERENCE",{i[0] for i in r["issues"]})

    def test_rotated_stock_and_conservative_oblique_exclusion(self):
        for axis,expected in (([1,0,0],"YX"),([0,1,0],"XZ"),([0,0,1],"ZY"),([0,0,1],None)):
            spec=solid_spec(read())
            spec["features"].append(dict(op="transform",id="Tilt",base="Slot",axis=axis,
                                         angle=90 if expected else 30,shift=[3,5,-12]))
            spec["result"]="Tilt"
            slots=survey_spec(spec)["slots"]
            if expected is None:
                self.assertEqual(slots,[])
            else:
                self.assertEqual(len(slots),1)
                self.assertEqual(slots[0]["axis"]+slots[0]["long_axis"],expected)
                self.assertAlmostEqual(slots[0]["length_mm"],54)
                self.assertAlmostEqual(slots[0]["width_mm"],14)

    def test_leader_follows_front_and_right_and_top_rotations(self):
        for axis,turn,axes,near,view in (
                ([1,0,0],lambda x,y,z:[x,-z,y],"XZY",-14,"XZ"),
                ([0,1,0],lambda x,y,z:[z,y,-x],"ZYX",14,"YZ"),
                ([0,0,1],lambda x,y,z:[-y,x,z],"YXZ",14,"XY")):
            req=read()
            spec=solid_spec(req)
            spec["features"].append(dict(op="transform",id="Turn",base="Slot",axis=axis,angle=90))
            spec["result"]="Turn"
            mapping=dict(zip("XYZ",axes))
            for feature in req["features"].values():
                feature["axis"]=mapping[feature["axis"]]
                feature["point_mm"]=turn(*feature["point_mm"])
            for dim in req["requirements"]:
                if "axis" in dim:
                    dim["axis"]=mapping[dim["axis"]]
            req["section"].update(axis=axes[2],at_mm=near/2)
            r=shopprints.build(req)
            self.assertEqual(r["status"],"SCREENED")
            selection=r["projection"]["leaders"]["Way"]["selected"]
            self.assertEqual(selection["view"],view)
            self.assertAlmostEqual(selection["first_hit_mm"]["XYZ".index(axes[2])],near)
            self.assertEqual(r["dimensions"][3]["axis"],axes[0])
            self.assertEqual(r["dimensions"][4]["axis"],axes[1])

    def test_legacy_rail_probe_points_only_to_visible_rim(self):
        req=read()
        req["features"].pop("Way")
        req["features"].update(Lower=dict(kind="plane",axis="Y",point_mm=[58,24,7]),
                               Upper=dict(kind="plane",axis="Y",point_mm=[64,38,7]))
        req["requirements"]=req["requirements"][:3]+[dict(id="Gap",kind="distance",axis="Y",
                              between=["Lower","Upper"],nominal_mm=14,tolerance_mm=[0,.06])]
        result=shopprints.build(req)
        self.assertEqual(result["status"],"SCREENED")
        self.assertEqual(result["coverage"]["unreferenced_slots"],[[61,31,7]])
        for feature,x,y in (("Lower",58,24),("Upper",64,38)):
            mark=result["projection"]["leaders"][feature]
            self.assertEqual(mark["views"]["YZ"]["visible"],0)
            self.assertEqual(mark["selected"]["view"],"XY")
            self.assertLess(dist(mark["selected"]["first_hit_mm"],[x,y,14]),1e-6)

    def test_closed_cavity_gets_no_hidden_leader(self):
        req=read()
        solid_spec(req)["features"][1]=dict(id="Tool",op="cylinder",origin=[61,31,2],radius=7,height=10)
        req["features"]={"Void":dict(kind="cylinder",axis="Z",point_mm=[61,31,7],side="internal")}
        req["controls"]=[]
        req["requirements"]=req["requirements"][:3]+[dict(id="D",kind="diameter",
                                 nominal_mm=14,feature="Void",tolerance_mm=[0,.06])]
        r=shopprints.build(req)
        self.assertEqual(r["status"],"UNVERIFIED")
        self.assertIn(["NO_VISIBLE_CONTOUR","Void"],r["pending"])
        self.assertIsNone(r["projection"]["leaders"]["Void"]["selected"])
        self.assertEqual(r["paper"]["leader_segments"],0)

    def test_half_width_to_own_rail_cannot_locate_a_translating_slot(self):
        for shift in (0,9):
            req=read()
            solid_spec(req)["features"][1]["origin"][1]=shift
            req["features"]["Way"]["point_mm"][1]+=shift
            req["features"]["Way"]["datum"]="E"
            req["features"]["Lower"]=dict(kind="plane",axis="Y",point_mm=[61,24+shift,7],datum="D")
            req["requirements"][-1].update(between=["Lower","Way"],nominal_mm=7)
            r=shopprints.build(req)
            self.assertEqual(r["dimensions"][-1]["measured_mm"],[7])
            self.assertEqual(r["features"]["Way"]["center_mm"][1],31+shift)
            self.assertIn(["UNANCHORED_SLOT_POSITION","Way","Y"],r["pending"])
            self.assertEqual(r["status"],"UNVERIFIED")

    def test_two_slots_require_distinct_probes_and_an_origin(self):
        req=read()
        spec=solid_spec(req)
        spec["features"]+=[dict(deepcopy(spec["features"][1]),id="Second",origin=[0,24,-1]),
                           dict(id="Pair",op="cut",base="Slot",tool="Second")]
        spec["result"]="Pair"
        self.assertEqual([s["center_mm"] for s in survey_spec(spec)["slots"]],[[61,31,7],[61,55,7]])
        req["features"]["Way2"]=dict(kind="slot",axis="Z",point_mm=[61,55,7])
        req["requirements"][-1].update(between=["Way","Way2"],nominal_mm=24)
        report=shopprints.build(req)
        self.assertIn(["UNANCHORED_SLOT_POSITION","Way","Y"],report["pending"])
        self.assertEqual(report["features"]["Way2"]["center_mm"],[61,55,7])
        req["features"]["Way2"]["point_mm"]=[61,31,7]
        self.assertIn(["DUPLICATE_FACE","Way2"],shopprints.build(req)["issues"])

