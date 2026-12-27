"""Unit, equilibrium, physical STEP, regression and failure tests for the reducer."""
import csv
from hashlib import sha256
from importlib.util import find_spec
import json
from math import cos, pi, radians, sin, tan
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import api, gearbox

EXAMPLES = Path(__file__).resolve().parents[1]/"examples"/"gearbox"


def sample(name="reducer"):
    return json.loads((EXAMPLES/(name+".json")).read_bytes())


class Layout(unittest.TestCase):
    def test_skeleton(self):
        self.assertIn("gearbox",api.tools()["tools"])
        p = gearbox.layout(sample())
        self.assertEqual(p["status"],"SOLVED")
        self.assertEqual(p["geometry_status"],"NOT_RUN")
        self.assertFalse(p["engineering_release"])
        self.assertEqual(p["axis_x_mm"],[0,105,235])
        self.assertEqual(p["ratio"],9)
        self.assertEqual(p["shaft_rpm"],[1440,-480,160])
        self.assertAlmostEqual(p["shaft_torque_nm"][0],3e3/(48*pi))
        self.assertAlmostEqual(p["shaft_torque_nm"][2],9*.97**2*3e3/(48*pi))
        self.assertEqual(len(p["bearing_seats"]),6)
        self.assertEqual(len(p["mounting_holes"]),4)
        self.assertEqual(p["dimensions"]["float_gap_mm"],.3)
        self.assertEqual(p["dimensions"]["journal_mm"],[18,24,32])
        for j,row in enumerate(p["stages"]):
            self.assertAlmostEqual(sum(row["pitch_diameter_mm"]),2*p["centres_mm"][j])
            self.assertAlmostEqual(40*row["normal_module_mm"]/cos(radians(row["helix_deg"])),
                                   p["centres_mm"][j])
            self.assertEqual(row["hands"],["right","left"] if not j else ["left","right"])

    def test_no_state_leaks(self):
        request = sample()
        p = gearbox.layout(request)
        p["mounting_holes"][0]["axis"][0] = 80
        p["parts"]["case_lower"]["spec"]["cuts"][1]["axis"][0] = -90
        p["teeth"][0][0] = 31
        self.assertEqual(request,sample())
        r = gearbox.layout(request)
        self.assertEqual(r["mounting_holes"][0]["axis"],[0,1,0])
        self.assertEqual(r["parts"]["case_lower"]["spec"]["cuts"][1]["axis"],[0,0,1])

    def test_pitch_force_and_support(self):
        p = gearbox.layout(sample())
        mesh = p["analysis"]["meshes"][0]
        f = 3e3/(48*pi*.02625)
        fx,fy,fz = mesh["pinion_force_n"]
        self.assertAlmostEqual(fy,-f)
        self.assertAlmostEqual(fx,-f*tan(radians(20))/cos(radians(15)))
        self.assertAlmostEqual(fz,f*tan(radians(15)))
        self.assertEqual(mesh["wheel_force_n"],[-fx,-fy,-fz])
        self.assertAlmostEqual(mesh["pitch_speed_m_s"]*f,3000)
        h = p["analysis"]["reactions"][0]
        self.assertAlmostEqual(h["left_n"][2],-fz)
        self.assertAlmostEqual(h["right_n"][0],(26.25*fz-32.5*fx)/104)
        for support in p["analysis"]["reactions"]:
            self.assertEqual(support["right_n"][2],0)
            for value in support["residual_n"]+support["residual_nmm"]:
                self.assertAlmostEqual(value,0,places=7)

    def test_load_revision(self):
        p = gearbox.layout(dict(sample(),power_kw=7.5))
        self.assertEqual(p["status"],"FAIL")
        self.assertIn("TOOTH_BENDING_2",p["issues"])
        self.assertNotEqual(p["dimensions"]["journal_mm"],[18,24,32])
        q = gearbox.layout(dict(sample(),power_kw=7.5,teeth=[[22,66],[22,66]],
                                centres_mm=[130,165],mount="flange"))
        self.assertEqual(q["status"],"SOLVED")
        self.assertEqual(q["ratio"],p["ratio"])
        self.assertEqual(q["mounting_holes"][0]["axis"],[0,0,-1])
        self.assertLess(q["analysis"]["meshes"][1]["root_proxy_mpa"],100)

    def test_cross_stage_and_shim(self):
        p = gearbox.layout(dict(sample(),centres_mm=[154,102]))
        self.assertIn("CROSS_STAGE_CLEARANCE",p["issues"])
        for value,fail in ((.15,True),(.399999999999,True),(.4,False),(.9,False),(.900000000001,True)):
            q = gearbox.layout(dict(sample(),float_shim_mm=value))
            self.assertEqual("FLOAT_TRAVEL" in q["issues"],fail)

    def test_boundaries(self):
        for change in (dict(schema=True), dict(teeth=[[20,20],[20,30]]),
                       dict(power_kw=float("inf")), dict(input_rpm=False), dict(extra=1),
                       dict(helix_deg=[0,15]),dict(teeth=[[20.,60],[20,60]]),
                       dict(centres_mm=[100]),dict(mount="vertical"),dict(revision="../A"),
                       dict(efficiency=[1.01,.98]),dict(face_width_mm=[15,30]),
                       dict(detail="alias"),dict(teeth=[[18,95],[20,60]],centres_mm=[70,130])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                gearbox.layout(dict(sample(),**change))

    def test_lossless(self):
        p = gearbox.layout(dict(sample(),efficiency=[1,1]))
        self.assertEqual(p["loss_kw"],0)
        self.assertAlmostEqual(p["shaft_torque_nm"][1],-3*p["shaft_torque_nm"][0])
        self.assertAlmostEqual(p["analysis"]["reactions"][1]["external_and_drag_nm"],0)


@unittest.skipUnless(find_spec("OCP"),"OCP 8 required to test exchanged assemblies")
class Exchange(unittest.TestCase):
    def test_step_replay(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)/"R1"
            q = sample()
            r = gearbox.build(q,out=root)
            pin = sha256((root/"manifest.json").read_bytes()).hexdigest()
            self.assertEqual(pin,r["manifest_sha256"])
            self.assertEqual(gearbox.verify(root,expect_sha256=pin),dict(r,verified=True))
            a = json.loads((root/"assembly.json").read_bytes())
            self.assertEqual(a["input_sha256"],api.digest(q))
            self.assertEqual(r["geometry"]["measured"]["split_seats"][0]["seat_mm"],[0,0,42,0,14])
            self.assertEqual(len(r["geometry"]["measured"]["axial_section_samples"]),87)
            self.assertFalse(r["geometry"]["interference_mm3"])
            with (root/"bom.csv").open(encoding="ascii",newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual([i["id"] for i in a["instances"]],[v["id"] for v in rows])
            n = len(rows)
            self.assertEqual(r["geometry"]["home_pairs"],n*(n-1)//2)
            with self.assertRaises(ValueError):
                gearbox.build(q,out=root)
            with self.assertRaises(ValueError):
                gearbox.verify(root,expect_sha256="0"*64)
            (root/"extra").write_bytes(b"X")
            with self.assertRaises(ValueError):
                gearbox.verify(root,expect_sha256=pin)
            (root/"extra").unlink()
            (root/"assembly.step").write_bytes(b"stale STEP")
            with self.assertRaises(ValueError):
                gearbox.verify(root,expect_sha256=pin)

    def test_short_shim_interference(self):
        r = gearbox.build(sample("short-shim"))
        self.assertEqual(r["status"],"FAIL")
        self.assertIn("STATIC_INTERFERENCE",r["issues"])
        bad = r["geometry"]["interference_mm3"]
        self.assertEqual(len(bad),3)
        for i,d in enumerate((42,48,56)):
            expected = pi/4*((d-.6)**2-(d-6)**2)*.15
            self.assertAlmostEqual(bad[f"bearing_{i}R/cap_{i}R"],expected,places=6)

    def test_teeth_in_imported_flange(self):
        from OCP.BRepClass3d import BRepClass3d_SolidClassifier
        from OCP.TopAbs import TopAbs_IN, TopAbs_OUT
        from mechrunbook.solid.bundle import _kernel
        k = _kernel()
        with TemporaryDirectory() as temp:
            root = Path(temp)/"R2"
            r = gearbox.build(sample("flange"),out=root)
            g = r["geometry"]
            self.assertEqual(r["status"],"SOLVED")
            self.assertGreater(g["solids"],g["instances"])
            self.assertEqual(len(g["mesh_pairs"]),2)
            self.assertTrue(all(row["method"]=="solid_common" for row in g["mesh_pairs"].values()))
            reader = k.STEPControl_Reader()
            self.assertEqual(reader.ReadStream("assembly.step",k.BytesIO((root/"assembly.step").read_bytes())),
                             k.IFSelect_RetDone)
            self.assertEqual(reader.TransferRoots(),1)
            transfer = reader.WS().TransferReader()
            gears = {}
            for obj in k.subshapes(reader.OneShape(),k.TopAbs_SOLID):
                link = transfer.EntityFromShapeResult(obj,1)
                tag = link.RelatedProductDefinition().Formation().OfProduct().Name().ToCString()
                if tag.startswith("gear_"):
                    gears[tag] = BRepClass3d_SolidClassifier(obj)
            self.assertEqual(len(gears),4)
            for i,s in enumerate(r["stages"]):
                for j,letter in enumerate("pw"):
                    name = "gear_"+str(i+1)+letter
                    radius = s["pitch_diameter_mm"][j]/2
                    x = r["axis_x_mm"][i+j]
                    # Move 30% of one tooth pitch axially. Look for material
                    # on the corresponding hand and air at its mirror.
                    delta = .6*pi/s["teeth"][j]
                    z = s["mid_z_mm"] + radius*delta/tan(radians(s["helix_deg"]))
                    self.assertLess(z,s["start_z_mm"]+s["width_mm"])
                    phase = 0 if j == 0 else pi-pi/s["teeth"][j]
                    sign = 1 if i == j else -1
                    for turn,state in ((sign,TopAbs_IN),(-sign,TopAbs_OUT)):
                        theta = phase+turn*delta
                        gears[name].Perform(k.gp_Pnt(x+radius*cos(theta),radius*sin(theta),z),1e-7)
                        self.assertEqual(gears[name].State(),state,name)
