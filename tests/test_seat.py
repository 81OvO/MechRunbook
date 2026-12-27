"""Assembly mass, physical bore queries, engineering changes, and blocked transfer."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import pi
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import api, seat
from mechrunbook.seat.sheets import drawings

HERE = Path(__file__).resolve().parents[1]/"examples"/"seat"


class Seat(unittest.TestCase):
    def setUp(self):
        self.a,self.line,self.s = (json.loads((HERE/(f+".json")).read_bytes()) for f in ("plate","line","settings"))

    def test_masses(self):
        self.assertIn("seat",api.tools()["tools"])
        data = seat.layout(self.a)
        self.assertEqual(data["screening_status"],"PASS")
        self.assertFalse(data["engineering_release"])
        self.assertEqual(data["bolt_xy_mm"],[[-65,-23],[-65,23],[65,-23],[65,23]])
        self.assertEqual(data["engagement_mm"],[11.15,11.85])
        plate = 148*76*20-pi*(8**2*20+4*(3.3**2*13.5+5.5**2*6.5))
        self.assertAlmostEqual(data["parts"]["Bridge"]["subtotal_kg"],plate*7850e-9)
        self.assertAlmostEqual(data["reserve_mm"],5.7)
        self.assertEqual(sum(x["qty"] for x in data["parts"].values()),10)

    def test_top_stop(self):
        self.a["model"]["stroke_mm"]=23
        self.assertIn("TRAVEL",seat.layout(self.a)["issues"])

    def test_tool(self):
        self.a["tool_od_mm"]=22
        self.assertIn("TOOL",seat.layout(self.a)["issues"])

    def test_reach(self):
        for t,issue in ((24,"THREAD_SHORT"),(15,"THREAD_END")):
            self.a["model"]["gauge_mm"]=t
            self.assertIn(issue,seat.layout(self.a)["issues"])

    def test_rejected_patterns(self):
        for k,v in (("schema",True),("bolt_y_mm",38),("bolt_y_mm",-1),("home_mm",400),("unexpected",9)):
            x=deepcopy(self.a)
            x["model"][k]=v
            with self.assertRaises(ValueError):
                seat.layout(x)

    def test_ledger(self):
        record,views=drawings(self.a)
        self.assertEqual(seat.audit(self.a,record)["status"],"SCREENED")
        self.assertIn(b'data-ref="Bridge.spot"',views["plate.svg"])
        self.assertIn(b'data-ref="M6.shank"',views["assembly.svg"])
        ann=record["annotations"]
        ann.pop(1)
        ann.append(ann[0].copy())
        ann[3].update(text="M8",feature="other")
        record["source_sha256"]="0"*64
        issues=seat.audit(self.a,record)["issues"]
        self.assertEqual({v[0] for v in issues},{"STALE","MISSING","DUPLICATE","CONFLICT","WRONG_REFERENCE"})

    def test_real_change(self):
        record,_=drawings(self.a)
        self.a["model"]["gauge_mm"]=21
        self.assertIn(["CONFLICT","thickness"],seat.audit(self.a,record)["issues"])
        self.assertIn(["CONFLICT","bom2"],seat.audit(self.a,record)["issues"])

    def test_extension_and_leader(self):
        paper=dict(boxes_mm={"tol":[14,3,17,6]},leaders_mm={"5":[0,1,28,1]},
                   protected_mm={"extension":[17.1,0,17.1,12]},gap_mm=.7)
        self.assertEqual([row[0] for row in seat.inspect(paper)["issues"]],
                         ["TEXT_CLEARANCE","LEADER_CROSSING"])
        paper["protected_mm"]["extension"]=[18,1,18,10]
        self.assertEqual(seat.inspect(paper)["status"],"SCREENED")
        paper["protected_mm"]["extension"]=[18,1,18,1]
        with self.assertRaises(ValueError):
            seat.inspect(paper)

    def test_load(self):
        row=seat.link(self.a,self.line,self.s)
        self.assertEqual(row["screening_status"],"PASS")
        model=row["connection"]
        self.assertEqual(model["load"]["down_N"],1200)
        self.assertEqual([v["xy_mm"] for v in model["bolts"]],seat.layout(self.a)["bolt_xy_mm"])
        self.assertGreater(seat.link(self.a,self.line,self.s,condition="trip")["connection"]["load"]["down_N"],1200)

    def test_undersized_brake(self):
        self.line["motors"]["z"]["brake_Nm"]=2
        row=seat.link(self.a,self.line,self.s)
        self.assertEqual(row["screening_status"],"FAIL")
        self.assertIn("drive_capacity",row["blocked"])
        self.assertIsNone(row["connection"])

    def test_upper_and_motor(self):
        for center,size,part in (([0,0,161],[10,10,5],"cap"),([25,0,133],[1,1,1],"sleeve")):
            q=deepcopy(self.line)
            q["station"]["geometry"]["obstacles"].append(dict(id="pin",center_mm=center,size_mm=size))
            row=seat.link(self.a,q,self.s)
            self.assertIsNone(row["connection"])
            self.assertTrue(any(part in i["pair"] for i in row["added_issues"]))
        self.line["motors"]["z"]["mass_kg"]=.001
        self.assertIn("MISSING_RAM_MASS",seat.link(self.a,self.line,self.s)["blocked"])

    def test_empty_travel(self):
        self.a["model"].update(ring_height_mm=18,home_mm=85,stroke_mm=40,ram_height_mm=58,sleeve_length_mm=52)
        q=seat.layout(self.a)
        self.assertIn("EMPTY_TRAVEL",q["issues"])
        self.assertAlmostEqual(q["margins_mm"]["EMPTY_TRAVEL"],-7.2)
        g=self.line["station"]
        g.update(source_sha256=q["input_sha256"])
        g["geometry"].update(ring_mm=[32,54,18],home_mm=85,stroke_mm=40,guide_mm=[18,24,91],ram_mm=[44,58])
        self.assertIsNone(seat.link(self.a,self.line,self.s)["connection"])

    def test_line_mismatch(self):
        for key,val in (("source_sha256","0"*64),("revision","Wrong")):
            line=deepcopy(self.line)
            line["station"][key]=val
            with self.assertRaises(ValueError):
                seat.link(self.a,line,self.s)
        self.line["station"]["geometry"]["guide_mm"][2]+=1
        with self.assertRaises(ValueError):
            seat.link(self.a,self.line,self.s)

    @unittest.skipUnless(find_spec("OCP"),"OCP required for STEP")
    def test_export(self):
        with TemporaryDirectory() as folder:
            dst=Path(folder)/"model"
            r=seat.build(self.a,out=dst)
            pin=sha256((dst/"manifest.json").read_bytes()).hexdigest()
            self.assertEqual(seat.verify(dst,expect_sha256=pin),dict(r,verified=True))
            self.assertEqual(len(r["geometry"]["parts"]["Bridge"]["bores_mm"]),9)
            self.assertEqual(r["geometry"]["home_pairs"],45)
            self.assertFalse(r["geometry"]["interference_mm3"])
            with self.assertRaises(ValueError):
                seat.verify(dst,expect_sha256="0"*64)
            (dst/"plate.svg").write_bytes(b"edited")
            with self.assertRaises(ValueError):
                seat.verify(dst,expect_sha256=pin)
