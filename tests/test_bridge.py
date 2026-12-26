"""Independent geometry, provenance, load-transfer and negative tests."""
from copy import deepcopy
from math import pi
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from xml.etree import ElementTree

from mechrunbook import bridge, pressline
from mechrunbook.bridge.observations import drag, reconcile, drawing, callouts

CASES = Path(__file__).resolve().parents[1]/"examples/bridge"


def load(key):
    return json.loads((CASES/(key+".json")).read_bytes())


class TestBridge(unittest.TestCase):
    def test_stock(self):
        result = bridge.design(load("fixture"))
        self.assertEqual(sum(x["qty"] for x in result["parts"].values()),6)
        self.assertAlmostEqual(result["delta_plate_kg"],(148*76-64*pi)*6*7.85e-6)
        self.assertAlmostEqual(result["parts"]["Guide"]["volume_mm3"],
            148*76*10+36*24*104+pi*(27**2-22.1**2)*44)
        self.assertEqual(result["home_mm"],97)

    def test_travel(self):
        rows = bridge.design(load("fixture"))["cases"]
        self.assertAlmostEqual(rows["initial"]["reserve_mm"],-6.3)
        self.assertAlmostEqual(rows["edited"]["reserve_mm"],-.3)
        self.assertAlmostEqual(rows["proposed"]["reserve_mm"],4.7)
        self.assertEqual(rows["proposed"]["empty_overlap_mm"],15)
        self.assertEqual(bridge.design(load("short"))["status"],"FAIL")

    def test_clearance(self):
        for field, value, reason in (("radial_runout_mm",.08,"RADIAL_CLEARANCE"),
                                     ("flatness_mm",.3,"FORM_BUDGET"),
                                     ("proposed_travel_mm",34,"GUIDANCE")):
            a = load("fixture")
            a["checks"][field]=value
            self.assertIn(reason,bridge.design(a)["cases"]["proposed"]["issues"])

    def test_bad_model(self):
        for key,value in (("revision","<svg>"),("length_mm",True),("gauge_mm",10),
                          ("sleeve_length_mm",5),("post_depth_mm",78),("hole_mm",float("nan")),
                          ("foo",1),("stroke_mm",40)):
            a=load("fixture")
            a["model"][key]=value
            with self.assertRaises(ValueError):
                bridge.design(a)

    def test_rebuild(self):
        with TemporaryDirectory() as root:
            p=Path(root)/"new"
            result=bridge.build(load("fixture"),out=p)
            pin=result["manifest_sha256"]
            self.assertTrue(bridge.verify(p,expect_sha256=pin)["verified"])
            ElementTree.parse(p/"section.svg")
            with self.assertRaises(ValueError):
                bridge.verify(p,expect_sha256="f"*64)
            with self.assertRaises(ValueError):
                bridge.build(load("short"),out=p)
            for name in ("section.svg","bom.csv","result.json","bridge.json","manifest.json"):
                original=(p/name).read_bytes()
                (p/name).write_bytes(original+b" ")
                with self.assertRaises(ValueError):
                    bridge.verify(p,expect_sha256=pin)
                (p/name).write_bytes(original)

    def test_nominal_and_trip(self):
        a, line, config = map(load,["fixture","station","settings"])
        for condition, expected in [("nominal",1100),("trip",line["requirements"]["trip_N"]+
                line["faults"]["delay_s"]*max(line["faults"]["trip_rise_N_s"],line["plan"]["load_N_s"]))]:
            t=bridge.transfer(a,line,config,condition=condition)
            self.assertEqual(t["station_sha256"],pressline.run(line)["input_sha256"])
            self.assertEqual(t["solid"]["load"]["down_N"],expected)
            self.assertEqual(t["solid"]["load"]["center_of_pressure_mm"],[3,-2])
            self.assertAlmostEqual(t["contact_area_mm2"],pi*(27**2-16**2))
            self.assertFalse(t["engineering_release"])
            self.assertEqual(t["status"],"UNVERIFIED")

    def test_inconsistent_inputs(self):
        for part,key,value in [(None,"source_sha256","f"*64),("geometry","bridge_mm",[148,76,15]),
                               ("geometry","bore_mm",18),("capacity","density_kg_m3",7700),
                               (None,"revision","B"),("geometry","guide_mm",None)]:
            line=load("station")
            (line[part] if part else line)[key]=value
            with self.assertRaises(ValueError):
                bridge.transfer(load("fixture"),line,load("settings"))

    def test_blocked_output(self):
        line=load("station")
        line["plan"]["permits"]["seated"]=False
        t=bridge.transfer(load("fixture"),line,load("settings"))
        self.assertIsNone(t["solid"])
        self.assertEqual(t["status"],"FAIL")

    def test_missing_or_bad_records(self):
        self.assertTrue(reconcile(load("fixture"),[]))
        with self.assertRaises(ValueError):
            bridge.inspect(load("fixture"),CASES/"settings.json",expect_sha256="0"*64)

    def test_missing_or_unsupported_contact(self):
        a, line, config = map(load,["fixture","station","settings"])
        line["parts"][0]["hold_N"]=None
        t=bridge.transfer(a,line,config)
        self.assertEqual(t["screening_status"],"UNVERIFIED")
        self.assertIsNone(t["solid"])
        line["requirements"]["offset_mm"]=[15,0]
        t=bridge.transfer(a,line,config)
        self.assertEqual(t["status"],"FAIL")
        self.assertIsNone(t["solid"])
        config["joint"]["kind"]="unknown"
        with self.assertRaises(ValueError):
            bridge.transfer(a,line,config)

    def test_specifications(self):
        row=dict(gtols=[dict(format=1,symbols=["<IGTOL-PARA>"],values=["0.04","","A","",""])],
                 finishes=[dict(maximum="Ra 1.6")],notes=["平面度 0.03 mm"])
        checks=load("fixture")["checks"]
        self.assertTrue(callouts(row,checks))
        for k in ("roughness_um","flatness_mm","parallelism_mm"):
            self.assertFalse(callouts(row,dict(checks,**{k:checks[k]*2})))

    def test_drag(self):
        def pose(z):
            return [1,0,0,0,1,0,0,0,1,0,0,z*.001,1,0,0,0]
        rows=[]
        for i,cmd in enumerate([97-2*k for k in range(13)]+[72.8,72,70,73,73]):
            z=max(73,cmd)
            rows.append(dict(step="initial" if i==0 else "held" if i<16 else "released" if i==16 else "rebuilt",
                             command_mm=cmd, pose=pose(z), ground=pose(0),gap_mm=z-73,upper_gap_mm=97-z,
                             ram_fixed=False,bed_fixed=True,reply=i<13))
        data=dict(source="drag_api",begun=True,ended=True,sign=-1,samples=rows)
        self.assertTrue(drag(data,97,24))
        for k,v in [("command_mm",73),("ram_fixed",True),("gap_mm",-1),("pose",pose(72))]:
            d=deepcopy(data)
            d["samples"][14][k]=v
            self.assertFalse(drag(d,97,24))

    def test_drawing(self):
        p=dict(length=148,width=76,hole=16)
        row=dict(file="Bridge.SLDDRW",path="A/Bridge.SLDDRW",
                 views=[dict(model="A/Bridge.SLDPRT",stale=False,scale=1) for _ in range(3)],
                 dimensions=[dict(mm=x,lower_mm=-tol,upper_mm=tol,overridden=False,dangling=False)
                             for x,tol in [(148,0),(76,0),(16,0),(16,.05)]])
        self.assertTrue(drawing(row,p,16,.05))
        self.assertFalse(drawing(row,p,10,.05))
        row["dimensions"][-1]["overridden"]=True
        self.assertFalse(drawing(row,p,16,.05))
