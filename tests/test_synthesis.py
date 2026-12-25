"""Path, closed chain and independent gear checks through the API and CLI."""
import json
from math import atan2, degrees, dist, hypot, sqrt
from pathlib import Path
import subprocess
import sys
import unittest

from mechrunbook.synthesis import fivebar

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/synthesis/fivebar.json"


def example():
    return json.loads(EXAMPLE.read_bytes())


def single():
    s = example()
    s["geometry"] = dict(base_mm=[100], crank_mm=[32], rod_mm=[80], elbows=[[1,-1]])
    s["gears"].update(pinion=[20], wheel=[60], module_mm=[.8])
    return s


def first(s):
    return fivebar(s)["candidates"][0]


def cli(*args, code=0, data=b""):
    p = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "synthesis", *args],
                       input=data, cwd=ROOT, capture_output=True)
    if p.returncode != code or p.stderr:
        raise AssertionError((p.returncode, p.stdout[:500], p.stderr))
    return json.loads(p.stdout)


def independent(p, origin, radius, length, sign):
    # Intersect circles at the crank pivot and at the requested tip.
    x,y = p[0]-origin, p[1]
    d = hypot(x,y)
    projection = (d*d+radius*radius-length*length)/(2*d)
    normal = sign*sqrt(radius**2-projection**2)
    return [origin+(projection*x-normal*y)/d, (projection*y+normal*x)/d]


class PathChecks(unittest.TestCase):
    def test_path_closure_and_timing(self):
        s = example()
        result = fivebar(s)
        self.assertEqual(s, example())
        self.assertEqual((result["dof"],result["driven_dof"]), (2,2))
        self.assertEqual(result["technical_matches"], ["G001","G002","G006","G005"])
        self.assertEqual(result["selected"], "G001")
        for row in result["candidates"]:
            if row["status"] != "PASS":
                self.assertIn("unreachable",row["failed"])
                continue
            g = row["geometry"]
            frames = row["frames"]
            self.assertEqual(len(frames), 49)
            self.assertGreaterEqual(row["min_sine_bound"],s["min_sine"])
            for n,f in enumerate(frames):
                j = min(2,n//16)
                u = n/16-j
                a,b = s["points_mm"][j:j+2]
                t = sum(s["durations_s"][:j])+u*s["durations_s"][j]
                self.assertAlmostEqual(f["t_s"], t)
                p = [x+(y-x)*(6*u**5-15*u**4+10*u**3) for x,y in zip(a,b)]
                self.assertLess(dist(f["point_mm"],p),1e-10)
                self.assertLess(dist(f["forward_mm"],p),1e-10)
                self.assertLess(f["residual_mm"],1e-10)
                if n%16 == 0:
                    self.assertEqual(f["q_rpm"],[0,0])
                for i,o in enumerate([0,g["base_mm"]]):
                    c = independent(p,o,g["crank_mm"],g["rod_mm"],g["elbows"][i])
                    self.assertLess(dist(f["elbows_mm"][i],c),1e-10)
                    ratio = row["drives"][i]["ratio"]
                    change = f["q_deg"][i]-frames[0]["q_deg"][i]
                    self.assertAlmostEqual(f["motor_deg"][i],-ratio*change)
                    self.assertAlmostEqual(f["motor_rpm"][i],-ratio*f["q_rpm"][i])
                c,d = f["elbows_mm"]
                cross = (d[0]-c[0])*(p[1]-c[1])-(d[1]-c[1])*(p[0]-c[0])
                self.assertGreater(cross*row["assembly"],0)

    def test_rate_and_envelopes_between_sparse_frames(self):
        s = single()
        s["steps"] = 2
        row = first(s)
        bound = row["bounds"]
        self.assertEqual(bound["intervals"],192)
        for j,duration in enumerate(s["durations_s"]):
            a,b = s["points_mm"][j:j+2]
            for i,(origin,side) in enumerate([(0,1),(100,-1)]):
                def angle(u):
                    p = [x+(y-x)*(6*u**5-15*u**4+10*u**3) for x,y in zip(a,b)]
                    x,y = independent(p,origin,32,80,side)
                    return degrees(atan2(y,x-origin))
                for k in range(1,400):
                    u,h = k/400,1e-5
                    rpm = (angle(u+h)-angle(u-h))/(2*h*duration*6)
                    if k == 200:
                        self.assertAlmostEqual(rpm,row["frames"][2*j+1]["q_rpm"][i],places=6)
                    self.assertLessEqual(abs(rpm),bound["q_peak_rpm"][i])
                    self.assertLessEqual(bound["q_min_deg"][i],angle(u))
                    self.assertLessEqual(angle(u),bound["q_max_deg"][i])

    def test_dwell(self):
        s = single()
        s["points_mm"].insert(0,s["points_mm"][0])
        s["durations_s"].insert(0,.5)
        frames = first(s)["frames"]
        self.assertEqual(frames[16]["t_s"],.5)
        for f in frames[:17]:
            self.assertEqual(f["motor_rpm"],[0,0])
            self.assertEqual(f["motor_deg"],[0,0])

    def test_branch_cut_and_reversal(self):
        s = single()
        s["geometry"].update(base_mm=[50], crank_mm=[90], rod_mm=[60], elbows=[[1,1],[-1,-1]])
        s.update(points_mm=[[-45,20],[-45,-20],[-45,20]],durations_s=[5,5],steps=12)
        for axis in s["axes"]:
            axis.update(motor_travel_deg=180)
        for row in fivebar(s)["candidates"]:
            self.assertEqual(row["status"],"PASS")
            self.assertLess(row["bounds"]["q_travel_deg"][0],50)
            frames = row["frames"]
            for f,g in zip(frames,reversed(frames)):
                self.assertLess(dist(f["q_deg"],g["q_deg"]),1e-9)
            self.assertGreater(frames[12]["q_deg"][0],frames[0]["q_deg"][0]+45)

    def test_inner_disk_and_tangent_between_samples(self):
        s = single()
        s["geometry"].update(base_mm=[50],crank_mm=[90],rod_mm=[60])
        for x,reason in [(-29,"unreachable"),(-30,"serial_singularity"),(-31,"serial_margin")]:
            s.update(points_mm=[[x,35],[x,-75]],durations_s=[5],steps=2)
            row = first(s)
            self.assertEqual(row["failed"],[reason])
            self.assertAlmostEqual(row["location"]["fraction"],35/110)
            self.assertEqual(row["location"]["axis"],0)

    def test_outer_tangent_and_parallel_dead_point(self):
        s = single()
        s.update(points_mm=[[0,112],[50,75]],durations_s=[1])
        self.assertEqual(first(s)["failed"],["serial_singularity"])
        s["geometry"]["crank_mm"] = [50]
        s["points_mm"] = [[50,40],[50,41]]
        self.assertEqual(first(s)["failed"],["parallel_singularity"])
        s["geometry"]["elbows"] = [[-1,1]]
        self.assertEqual(first(s)["status"],"PASS")

    def test_assembly_change_and_margin(self):
        s = single()
        s["geometry"].update(base_mm=[40],crank_mm=[50],rod_mm=[60],elbows=[[-1,1]])
        s.update(points_mm=[[20,10],[20,20]],durations_s=[5],steps=2,min_sine=.001)
        self.assertEqual(first(s)["failed"],["assembly_change"])
        s = single()
        s["geometry"]["elbows"] = [[-1,1]]
        s["min_sine"] = .5
        self.assertEqual(first(s)["failed"],["parallel_margin"])


class GearChecks(unittest.TestCase):
    def test_joint_selection(self):
        r = fivebar(example())
        a,b = r["candidates"][0],r["candidates"][4]
        self.assertEqual(a["feasible_pairs"],6)
        self.assertEqual([d["ratio"] for d in a["drives"]],[3,3])
        self.assertEqual([d["center_mm"] for d in a["drives"]],[32,32])
        self.assertEqual([d["available_Nm"] for d in a["drives"]],[2.208,1.656])
        self.assertEqual([d["ratio"] for d in b["drives"]],[2.5,3])
        self.assertEqual([d["center_mm"] for d in b["drives"]],[28,32])
        self.assertIn("undercut",a["options"][0][0]["failed"])
        self.assertIn("required_Nm",a["options"][1][4]["failed"])
        self.assertIn("center_mm",a["options"][0][-1]["failed"])

    def test_decimal_boundaries(self):
        s = single()
        s["axes"][0].update(center_mm=[32,32],required_Nm=2.208)
        self.assertEqual(first(s)["status"],"PASS")
        s["axes"][0]["required_Nm"] = 2.208000000001
        self.assertEqual(first(s)["options"][0][0]["failed"],["required_Nm"])
        self.assertEqual(fivebar(s)["status"],"FAIL")

    def test_motor_stops_and_rate(self):
        s = single()
        s["axes"][1].update(motor_rpm=1,motor_travel_deg=10)
        row = first(s)
        self.assertEqual(row["failed"],["axis_1"])
        self.assertEqual(set(row["options"][1][0]["failed"]),{"motor_travel_deg","motor_rpm"})
        self.assertNotIn("drives",row)

    def test_between_sample_and_bound(self):
        s = single()
        s.update(steps=2,basis="documented")
        drive = first(s)["drives"][0]
        limit = (drive["motor_rpm"]+drive["sample_motor_rpm"])/2
        s["axes"][0]["motor_rpm"] = limit
        r = fivebar(s)
        self.assertEqual(r["screening_status"],"UNVERIFIED")
        self.assertEqual(r["candidates"][0]["unresolved"],["drive_limits"])
        self.assertIsNone(r["selected"])

    def test_two_axes_cannot_occupy_same_space(self):
        s = single()
        s["gears"]["module_mm"] = [2]
        for axis in s["axes"]:
            axis["center_mm"] = [80,80]
        row = first(s)
        self.assertEqual(row["failed"],["wheel_clearance"])
        self.assertEqual(row["wheel_conflicts"],1)


class Protocol(unittest.TestCase):
    def test_modes_and_provenance(self):
        s = single()
        self.assertEqual(fivebar(s)["status"],"UNVERIFIED")
        s["basis"] = "documented"
        r = fivebar(s)
        self.assertEqual(r["status"],"PASS")
        self.assertEqual(r,fivebar(dict(s,prices=object())))
        s["mode"] = "engineering"
        result = fivebar(s)
        self.assertEqual(result["status"],"UNVERIFIED")
        self.assertEqual(result["screening_status"],"PASS")
        self.assertFalse(result["engineering_release"])
        with self.assertRaises(ValueError):
            fivebar(dict(s,prices={}))

    def test_invalid_domains(self):
        for change in [dict(schema=True), dict(source=" "), dict(mode="unknown"),dict(points_mm=[[1,2]]),
                       dict(steps=2.0), dict(min_sine=0),dict(durations_s=[1,2]),
                       dict(durations_s=[1,2,float("inf")]),dict(min_sine=float("nan")),
                       dict(model="other"),dict(extra=3)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                fivebar(dict(single(),**change))
        for section,key,value in [("gears","pinion",[18,18]),("gears","wheel",[32.0]),
                                  ("geometry","elbows",[[1,True]]),("geometry","crank_mm",[0]),
                                  ("geometry","base_mm",list(range(1,130))),("gears","efficiency",1.1)]:
            s = single()
            s[section][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                fivebar(s)
        s = single()
        s["axes"][0]["center_mm"] = [31,30]
        with self.assertRaises(ValueError):
            fivebar(s)
        s = example()
        s["geometry"]["base_mm"] = list(range(1,17))
        s["steps"] = 256
        with self.assertRaises(ValueError):
            fivebar(s)

    def test_cli(self):
        tools = cli("tools")
        r = cli("fivebar",tools["examples"]["fivebar"],code=3)
        self.assertEqual(r["native_status"],"NOT_RUN")
        expected = fivebar(example())
        self.assertEqual({k:r[k] for k in expected},expected)
        noisy = EXAMPLE.read_bytes().replace(b"{",b'{"prices":{"secret":1e999},',1)
        self.assertEqual(cli("fivebar","-",data=noisy,code=3),r)
        s = single()
        s.update(basis="documented")
        self.assertEqual(cli("fivebar","-",data=json.dumps(s).encode())["status"],"PASS")
        s["axes"][0]["motor_rpm"] = .1
        self.assertEqual(cli("fivebar","-",data=json.dumps(s).encode(),code=1)["status"],"FAIL")
        for data in [b"[]", b'{"schema":1,"schema":1}', EXAMPLE.read_bytes().replace(b"0.92",b"0.920000000000000001")]:
            result = cli("fivebar","-",data=data,code=2)
            self.assertEqual((result["tool"],result["status"]),("synthesis fivebar","ERROR"))
