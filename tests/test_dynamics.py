"""Independent force, timing, geometry, clearance and workflow checks."""
from math import atan2, cos, dist, hypot, pi, radians, sin, sqrt
from pathlib import Path
import json
import subprocess
import sys
import unittest

from mechrunbook.dynamics import fivebar
from mechrunbook.dynamics.probe import solve
from mechrunbook.synthesis import fivebar as synthesize


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/dynamics/fivebar.json"


def example():
    return json.loads(EXAMPLE.read_bytes())


def cli(*args, code=0, data=b""):
    p = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "dynamics", *args],
                       input=data, cwd=ROOT, capture_output=True)
    if p.returncode != code or p.stderr:
        raise AssertionError((p.returncode,p.stdout[:500],p.stderr))
    return json.loads(p.stdout)


def horizontal():
    s = example()
    s["synthesis"].update(points_mm=[[50,75],[65,75]],durations_s=[1],steps=2)
    s["impact"] = None
    s["clearance"].update(tip_mm=.1,rod_mm=.05)
    s["clearance"]["obstacles"][0].update(radius_mm=.1,center_mm=[53.6,75])
    return s


class Motion(unittest.TestCase):
    def test_replay_and_extrema(self):
        s = example()
        r = fivebar(s)
        self.assertEqual(s,example())
        self.assertEqual(r["synthesis"],synthesize(s["synthesis"]))
        self.assertEqual((r["status"],r["screening_status"]),("UNVERIFIED","PASS"))
        self.assertFalse(r["engineering_release"])
        times = [f["t_s"] for f in r["frames"]]
        self.assertEqual(times,sorted(set(times)))
        for j,d in enumerate(s["synthesis"]["durations_s"]):
            frames = [f for f in r["frames"] if f["segment"] == j]
            x,y = s["synthesis"]["points_mm"][j:j+2]
            length = dist(x,y)/1000
            self.assertAlmostEqual(max(hypot(*f["acceleration_m_s2"]) for f in frames),
                                   length*10/(sqrt(3)*d**2))
            self.assertAlmostEqual(max(hypot(*f["velocity_m_s"]) for f in frames),1.875*length/d)
            self.assertEqual(frames[-1]["velocity_m_s"],[0,0])
            self.assertEqual(frames[-1]["alpha_rad_s2"],[0,0])

    def test_rate_and_acceleration_by_central_differences(self):
        s = example()
        s["synthesis"]["steps"] = 256
        r = fivebar(s)
        frames = {f["u"]:f for f in r["frames"] if f["segment"] == 0}
        for i in (0,1):
            def angles(f):
                x,y = f["point_mm"]
                a,b = f["elbows_mm"][i]
                return radians(f["q_deg"][i]),atan2(y-b,x-a)
            h = 1.2/256
            for k in (40,86,129,196):
                series = [angles(frames[n/256]) for n in range(k-2,k+3)]
                f = frames[k/256]
                for values,prefix in zip(zip(*series),("","rod_")):
                    a,b,c,d,e = values
                    velocity = (a-8*b+8*d-e)/(12*h)
                    acceleration = (-a+16*b-30*c+16*d-e)/(12*h**2)
                    self.assertAlmostEqual(f[prefix+"omega_rad_s"][i],velocity,places=6)
                    self.assertAlmostEqual(f[prefix+"alpha_rad_s2"][i],acceleration,places=5)

    def test_instantaneous_power_includes_both_rod_inertias(self):
        s = example()
        r = fivebar(s)
        for f in r["frames"]:
            a,v = f["acceleration_m_s2"],f["velocity_m_s"]
            applied = [x+y for x,y in zip(f["impact_N"],s["external_N"])]
            required = sum((s["tip_kg"]*x-z)*y for x,y,z in zip(a,v,applied))
            for i in (0,1):
                q = radians(f["q_deg"][i])
                w,alpha = f["omega_rad_s"][i],f["alpha_rad_s2"][i]
                required += s["crank_kg"]*.032**2/3*w*alpha
                ve = [-.032*w*sin(q),.032*w*cos(q)]
                ae = [-.032*(w**2*cos(q)+alpha*sin(q)),.032*(alpha*cos(q)-w**2*sin(q))]
                required += s["rod_kg"]*sum((x+y)*(z+t)/4 for x,y,z,t in zip(a,ae,v,ve))
                required += s["rod_kg"]*.08**2/12*f["rod_omega_rad_s"][i]*f["rod_alpha_rad_s2"][i]
                expected = -f["crank_Nm"][i]/(3*.92)-3*alpha*s["rotor_kg_m2"][i]
                self.assertAlmostEqual(f["motor_Nm"][i],expected,places=11)
                self.assertLessEqual(abs(expected),r["drives"][i]["upper_Nm"])
            actual = sum(w*t for w,t in zip(f["omega_rad_s"],f["crank_Nm"]))
            self.assertAlmostEqual(actual,required,places=11)

    def test_short_impact_between_input_samples(self):
        s = example()
        s["synthesis"]["steps"] = 2
        r = fivebar(s)
        p = r["impact"]
        self.assertAlmostEqual(p["impulse_Ns"],.01875)
        self.assertAlmostEqual(p["peak_N"],pi*.01875/.02)
        self.assertEqual(p["peak_s"],1.837)
        frame = next(f for f in r["frames"] if f["t_s"] == p["peak_s"])
        self.assertEqual(frame["impact_N"],[.6*p["peak_N"],.8*p["peak_N"]])
        self.assertEqual(max(hypot(*f["impact_N"]) for f in r["frames"]),p["peak_N"])
        self.assertEqual(r["probe_sample_s"],p["peak_s"])
        force = r["probe"]["force_N"]
        self.assertGreaterEqual(force,max(hypot(*f["probe_N"]) for f in r["frames"]))
        self.assertEqual(r["probe"],solve(s["probe"],force))
        s["synthesis"]["steps"] = 256
        self.assertGreaterEqual(force,fivebar(s)["probe_sample_N"])

    def test_no_forcing_and_static_dwell(self):
        s = example()
        s.update(crank_kg=0,rod_kg=0,tip_kg=0,rotor_kg_m2=[0,0],external_N=[0,0],impact=None)
        r = fivebar(s)
        self.assertEqual(r["probe"]["force_N"],0)
        self.assertEqual([d["upper_Nm"] for d in r["drives"]],[0,0])
        s = example()
        s["synthesis"]["points_mm"].insert(0,[50,75])
        s["synthesis"]["durations_s"].insert(0,2)
        r = fivebar(s)
        f = next(x for x in r["frames"] if x["t_s"]==1.837)
        self.assertEqual(f["motor_rpm"],[0,0])
        self.assertGreater(hypot(*f["crank_Nm"]),0)
        self.assertAlmostEqual(r["probe"]["force_N"],hypot(*f["probe_N"]))

    def test_opposing_motor_terms_require_signed_witness(self):
        s = example()
        s["impact"].update(mass_kg=1.05,start_s=.8)
        s["rotor_kg_m2"][0] = .1
        result = fivebar(s)
        drive = result["drives"][0]
        self.assertEqual(drive["status"],"UNVERIFIED")
        self.assertLess(drive["signed_peak_abs_Nm"],drive["limit_Nm"])
        self.assertGreater(drive["peak_Nm"],drive["limit_Nm"])
        self.assertNotEqual(drive["peak_s"],drive["signed_peak_s"])
        self.assertEqual(drive["signed_peak_abs_Nm"],max(abs(f["motor_Nm"][0]) for f in result["frames"]))

    def test_envelope_and_out_of_domain(self):
        s = example()
        s["impact"]["mass_kg"] = 1.25
        r = fivebar(s)
        self.assertEqual(set(r["failed"]),{"drive_0","probe"})
        self.assertEqual(r["unresolved"],["drive_1"])
        self.assertEqual(r["status"],"FAIL")
        s["impact"].update(mass_kg=10,duration_s=.000001)
        r = fivebar(s)
        self.assertGreater(r["probe"]["force_N"],1e6)
        self.assertEqual(r["probe"]["status"],"UNVERIFIED")
        self.assertIn("drive_1",r["failed"])


class Continuous(unittest.TestCase):
    def test_hidden_interval(self):
        s = horizontal()
        r = fivebar(s)
        self.assertTrue(all(dist(f["point_mm"],[53.6,75]) > .2 for f in r["frames"]))
        tip = r["clearance"]["pairs"][0]
        self.assertEqual(tip["status"],"FAIL")
        self.assertAlmostEqual(tip["gap_mm"],-.2)
        interval = tip["contacts"][0]
        for t,x in [(interval["start_s"],53.4),(tip["t_s"],53.6),(interval["end_s"],53.8)]:
            self.assertAlmostEqual(50+15*t**3*(10-15*t+6*t*t),x,places=10)
        self.assertTrue(any(p["status"]=="FAIL" and p["body"].startswith("rod")
                            for p in r["clearance"]["pairs"]))

    def test_tangent_and_epsilon_clear(self):
        s = horizontal()
        center = s["clearance"]["obstacles"][0]["center_mm"]
        center[1] = 75.2
        r = fivebar(s)
        pair = r["clearance"]["pairs"][0]
        self.assertEqual((pair["status"],pair["gap_mm"]),("FAIL",0))
        self.assertTrue(pair["contacts"][0]["tangent"])
        self.assertEqual(pair["contacts"][0]["start_s"],pair["contacts"][0]["end_s"])
        center[1] = 75.200000001
        r = fivebar(s)
        self.assertEqual(r["screening_status"],"PASS")
        self.assertGreater(r["clearance"]["pairs"][0]["gap_mm"],0)

    def test_segment_end_and_dwell(self):
        s = horizontal()
        s["synthesis"].update(points_mm=[[50,75],[65,75],[65,75]],durations_s=[1,2])
        obs = s["clearance"]["obstacles"][0]
        obs["center_mm"] = [65.2,75]
        tip = fivebar(s)["clearance"]["pairs"][0]
        self.assertEqual(len(tip["contacts"]),2)
        self.assertEqual(tip["contacts"][1],dict(segment=1,start_s=1,end_s=3,tangent=True))
        obs["center_mm"] = [65.3,75]
        self.assertEqual(fivebar(s)["clearance"]["pairs"][0]["status"],"PASS")

    def test_unresolved_is_not_clear(self):
        s = example()
        s["clearance"].update(depth=0)
        s["clearance"]["obstacles"][0]["center_mm"] = [40,50]
        r = fivebar(s)
        self.assertEqual(r["screening_status"],"UNVERIFIED")
        p = next(p for p in r["clearance"]["pairs"] if p["body"]=="rod_0")
        self.assertTrue(p["unresolved"])
        self.assertGreater(p["gap_mm"],0)
        s["clearance"]["depth"] = 14
        r = fivebar(s)
        self.assertEqual(r["screening_status"],"PASS")
        self.assertTrue(all(p["lower_mm"]>0 for p in r["clearance"]["pairs"]))

    def test_all_pairs_even_after_failure(self):
        s = example()
        s["clearance"]["obstacles"].append(dict(id="pin",center_mm=[0,0],radius_mm=.1))
        r = fivebar(s)
        self.assertEqual(len(r["clearance"]["pairs"]),10)
        p = next(p for p in r["clearance"]["pairs"] if p["body"]=="crank_0" and p["obstacle"]=="pin")
        self.assertEqual(p["status"],"FAIL")
        self.assertEqual(r["failed"],["clearance"])


class Protocol(unittest.TestCase):
    def test_assumptions_and_parent_stop(self):
        s = example()
        s["basis"] = "documented"
        self.assertEqual(fivebar(s)["status"],"UNVERIFIED")
        s["synthesis"]["basis"] = "documented"
        self.assertEqual(fivebar(s)["status"],"PASS")
        s["mode"] = s["synthesis"]["mode"] = "engineering"
        self.assertEqual(fivebar(s)["status"],"UNVERIFIED")
        s["synthesis"]["geometry"]["rod_mm"] = [10]
        r = fivebar(s)
        self.assertEqual((r["status"],r["stop"]),("FAIL","synthesis"))
        self.assertNotIn("frames",r)

    def test_invalid_inputs(self):
        for section,key,value in [("impact","duration_s",0),("impact","direction",[0,0]),
                                  ("impact","start_s",3.6),("impact","restitution",1.01),
                                  ("synthesis","mode","other"),("clearance","depth",True),
                                  ("clearance","obstacles",[]),("probe","tip_d_mm",99),
                                  (None,"rotor_kg_m2",[0,-1]),(None,"tip_kg",float("nan"))]:
            s = example()
            (s[section] if section else s)[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                fivebar(s)
        s = example()
        s["synthesis"]["geometry"]["crank_mm"].append(24)
        with self.assertRaises(ValueError):
            fivebar(s)

    def test_cli_prices_and_exits(self):
        tools = cli("tools")
        r = cli("fivebar",tools["examples"]["fivebar"],code=3)
        expected = fivebar(example())
        self.assertEqual(r["native_status"],"NOT_RUN")
        self.assertEqual({k:r[k] for k in expected},expected)
        noisy = EXAMPLE.read_bytes().replace(b'"mode": "course"',b'"mode": "course", "prices":{"secret":1e999}')
        self.assertEqual(cli("fivebar","-",code=3,data=noisy),r)
        s = example()
        s["basis"] = s["synthesis"]["basis"] = "documented"
        self.assertEqual(cli("fivebar","-",data=json.dumps(s).encode())["status"],"PASS")
        s["probe"]["limit_mm"] = .01
        self.assertEqual(cli("fivebar","-",code=1,data=json.dumps(s).encode())["failed"],["probe"])
        s["probe"]["limit_mm"] = -1
        self.assertEqual(cli("fivebar","-",code=2,data=json.dumps(s).encode())["tool"],"dynamics fivebar")
