"""Ink corridors for dimension strokes, cutting-plane marks and leader feathers."""
from importlib.util import find_spec
import json
from math import dist
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree.ElementTree import fromstring, tostring

from mechrunbook import shopprints
from mechrunbook.shopprints.audit import examine, interferes
from mechrunbook.shopprints.ink import CLEAR_MM, clear, gap, obstruction
from mechrunbook.shopprints.paper import LAYERS, Paper, arrow, segments


def page():
    return Paper(dict(drawing="S",revision="P",title="Clearance"),"test")


def leader(sheet,tip,tail,head=True):
    sheet.path("LEADER",[tip,tail],"rail","leader")
    if head:
        sheet.path("LEADER",arrow(tip,tail),"rail")


class InkClearance(unittest.TestCase):
    def test_finite_endpoints_and_crossings(self):
        self.assertAlmostEqual(gap(((0,0),(2,0)),((3,1),(3,2))),2**.5)
        self.assertEqual(gap(((0,0),(2,0)),((1,-1),(1,1))),0)
        self.assertEqual(gap(((0,0),(2,0)),((1,0),(3,0))),0)
        self.assertEqual(gap(((0,0),(0,0)),((4,3),(4,3))),5)

    def test_width_changes_verdict_with_identical_stroke_centres(self):
        sheet=page()
        leader(sheet,(30,20),(45,20),head=False)
        sheet.path("DIM",[(28,20.3),(48,20.3)],"size")
        self.assertEqual(examine(sheet.svg())["issues"],[])
        root=fromstring(sheet.svg())
        dim=next(el for el in root if el.get("data-layer")=="DIM")
        dim.set("stroke-width",".43")
        self.assertIn(["LEADER_INK_CLEARANCE","rail","shaft","DIM","size",-.04],
                      examine(tostring(root,encoding="utf-8"))["issues"])

    def test_gap_is_measured_after_subtracting_two_half_widths(self):
        pen=LAYERS["LEADER"][0]
        dim=LAYERS["DIM"][0]
        def hit(d):
            guides=[("DIM","test",((5,d),(9,d)),dim)]
            return obstruction(((0,0),(10,0)),pen,guides)
        self.assertIsNone(hit((pen+dim)/2+CLEAR_MM))
        self.assertAlmostEqual(hit((pen+dim)/2+CLEAR_MM-.01)[-1],CLEAR_MM-.01)
        self.assertAlmostEqual(hit(.1)[-1],-.14)

    def test_overprinted_wing_escapes_centreline_check(self):
        # One wing lies on an extension line. Neither the rod nor the other
        # wing runs along it. Repeat for both orientations and a finite start.
        for sign in (-1,1):
            for offset in (0,1):
                sheet=page()
                tip,tail=(40,40),(40+sign*1.6,50)
                guide=((40,40+offset),(40,48))
                self.assertFalse(interferes((tip,tail),guide))
                leader(sheet,tip,tail)
                sheet.path("DIM",guide,"X")
                self.assertFalse(clear((tip,tail),arrow(tip,tail),.25,sheet.guides))
                issues=examine(sheet.svg())["issues"]
                marks=[i for i in issues if i[0]=="LEADER_INK_CLEARANCE" and i[2].startswith("wing")]
                self.assertEqual(len(marks),1)
                self.assertEqual(marks[0][3:5],["DIM","X"])
                self.assertLess(marks[0][5],-.239)

    def test_oblique_joint_is_allowed_at_a_shared_tip(self):
        sheet=page()
        leader(sheet,(40,40),(49,48))
        sheet.path("DIM",[(40,40),(40,60)],"Y")
        self.assertEqual(examine(sheet.svg())["issues"],[])

    def test_cut_is_a_reserved_envelope_not_a_dash_phase_claim(self):
        sheet=page()
        leader(sheet,(40,40),(41.6,50))
        sheet.path("CUT",[(40,30),(40,55)])
        signals=examine(sheet.svg())["issues"]
        self.assertTrue(any(i[:2]==["LEADER_CUT_ENVELOPE","rail"] and i[2].startswith("wing") for i in signals))
        self.assertFalse(any(i[0]=="LEADER_INK_CLEARANCE" for i in signals))
        sheet.path("MARK",[(40,39),(40,45)],"arrow")
        signals=examine(sheet.svg())["issues"]
        self.assertTrue(any(i[0]=="LEADER_INK_CLEARANCE" and i[3]=="MARK" for i in signals))

    @unittest.skipUnless(find_spec("OCP"),"optional geometry bindings")
    def test_rebuilt_slot_legs_clear_actual_printed_dimensions(self):
        source=Path(__file__).resolve().parents[1]/"examples/shopprints/slot.json"
        req=json.loads(source.read_bytes())
        with TemporaryDirectory() as temp:
            out=Path(temp)/"plate"
            self.assertEqual(shopprints.build(req,out=out)["status"],"SCREENED")
            svg=(out/"sheet.svg").read_bytes()
        root=fromstring(svg)
        def points(el):
            return [tuple(map(float,p.split(","))) for p in el.get("points").split()]
        # Independent sample check along each rendered shaft and both legs.
        # Use the SVG's own stroke-width attributes and millimetre coordinates.
        guards=[(s,float(el.get("stroke-width"))) for el in root
                if el.get("data-layer") in ("DIM","CUT","MARK") for s in segments(points(el))]
        count=0
        for item in root:
            if item.get("data-layer")!="LEADER":
                continue
            pts=points(item)
            pairs=[pts] if item.get("data-role")=="leader" else [(pts[1],v) for v in pts[::2]]
            for p,q in pairs:
                count+=1
                for idx in range(21):
                    t=(1+(dist(p,q)-1)*idx/20)/dist(p,q)
                    x,y=[a+t*(b-a) for a,b in zip(p,q)]
                    for ((a,b),(c,d)),pen in guards:
                        u,v=c-a,d-b
                        f=max(0,min(1,((x-a)*u+(y-b)*v)/(u*u+v*v)))
                        net=dist((x,y),(a+f*u,b+f*v))-(pen+float(item.get("stroke-width")))/2
                        self.assertGreaterEqual(net,.05)
        self.assertEqual(count,3*len(req["features"]))
        # Force a drawn dimension under a single wing and verify the public audit.
        wing=next(el for el in root if el.get("data-layer")=="LEADER" and len(points(el))==3)
        dim=next(el for el in root if el.get("data-layer")=="DIM")
        dim.set("points"," ".join(wing.get("points").split()[:2]))
        bad=shopprints.audit(req,tostring(root,encoding="utf-8"))
        self.assertEqual(bad["status"],"FAIL")
        self.assertTrue(any(i[0]=="LEADER_INK_CLEARANCE" and i[2].startswith("wing") for i in bad["issues"]))

