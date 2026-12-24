"""Closed-form witnesses, adversarial inputs and a clean interpreter run."""
from copy import deepcopy
from fractions import Fraction
import json
from math import log10, pi, sqrt
from pathlib import Path
from random import Random
import subprocess
import sys
import unittest

from mechrunbook.verification import solve, sweep
from mechrunbook.verification.shaft import _life


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/"examples"/"verification"


def sample(name):
    return json.loads((DATA/(name+".json")).read_bytes())


def cli(*args, data=None, code=0):
    run = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook.verification", *args],
                         input=data, capture_output=True, cwd=ROOT, timeout=30)
    if run.returncode != code or run.stderr:
        raise AssertionError((run.returncode, run.stdout[:500], run.stderr[:500]))
    return json.loads(run.stdout)


class Motion(unittest.TestCase):
    def test_endpoints_clear_contact_between_samples(self):
        case = sample("crossing")
        result = sweep(case)
        witness, = result["pairs"]
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(witness["exact_time_ms"], "400/3")
        self.assertEqual(witness["exact_distance_sq_mm2"], "0")
        self.assertEqual(witness["gap_mm"], -2)
        self.assertEqual(witness["kind"], "OVERLAP")

    def test_exact_decimal_decision(self):
        case = sample("crossing")
        for y, kind in ((2.25, "CLEAR"), (2.2499999999999996, "SHORTFALL"),
                        (2, "TOUCH"), (1.9999999999999998, "OVERLAP")):
            with self.subTest(y=y):
                case["disks"][1]["xy_mm"] = [[1,y]]*2
                pair, = sweep(case)["pairs"]
                self.assertEqual(pair["kind"], kind)
                self.assertEqual(pair["passed"], kind == "CLEAR")
        case["clearance_mm"] = 0
        case["disks"][1]["xy_mm"] = [[1,2]]*2
        self.assertEqual(sweep(case)["status"], "FAIL")

    def test_relative_rest_and_endpoint_ties(self):
        case = sample("crossing")
        case["time_ms"] = [2, 35, 43, 222]
        case["disks"][0]["xy_mm"] = [[0,1],[1,2],[2,3],[3,4]]
        case["disks"][1]["xy_mm"] = [[0,7],[1,6],[2,7],[3,10]]
        pair, = sweep(case)["pairs"]
        self.assertEqual((pair["exact_time_ms"], pair["segment"], pair["gap_mm"]), ("35",0,2))
        case["disks"][1]["xy_mm"] = [[0,5],[1,6],[2,7],[3,8]]
        self.assertEqual(sweep(case)["pairs"][0]["exact_time_ms"], "2")

    def test_line_area_reference_for_random_moving_pairs(self):
        # Compare a projection solution against the triangle area identity.
        rng = Random(7419)
        case = sample("crossing")
        for _ in range(120):
            for disk in case["disks"]:
                disk["xy_mm"] = [[rng.randint(-50,50),rng.randint(-50,50)] for i in range(2)]
            ((x,y),(z,w)), ((a,b),(c,d)) = [disk["xy_mm"] for disk in case["disks"]]
            x,y,z,w = x-a, y-b, z-c, w-d
            e,f,h = x*x+y*y, z*z+w*w, (x-z)**2+(y-w)**2
            if not h or max(e,f) >= min(e,f)+h:
                distance_sq = min(e, f)
            else:
                distance_sq = Fraction((x*w-y*z)**2, h)
            self.assertEqual(Fraction(sweep(case)["pairs"][0]["exact_distance_sq_mm2"]), distance_sq)

    def test_obstacle_to_obstacle_is_not_omitted(self):
        case = sample("course")
        twin = deepcopy(case["motion"]["obstacles"][0])
        twin.update(id="second", radius_mm=1)
        case["motion"]["obstacles"].append(twin)
        got = solve(case)
        self.assertIsNone(got["recommended"])
        for row in got["candidates"]:
            self.assertIn("motion", row["failed"])
            self.assertEqual(len(row["motion"]["pairs"]), 3)
            self.assertEqual(row["motion"]["pairs"][-1]["kind"], "OVERLAP")

    def test_invalid_paths_fail_closed(self):
        for changes in (dict(time_ms=[0,0]), dict(time_ms=[2,1]), dict(time_ms=[0,1,2]),
                        dict(model="splines"), dict(schema=True), dict(clearance_mm=-1),
                        dict(disks=[]), dict(disks=sample("crossing")["disks"]*2)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                sweep(dict(sample("crossing"), **changes))


class Selection(unittest.TestCase):
    def test_results_and_repeatability(self):
        case = sample("engineering")
        original = deepcopy(case)
        got = solve(case)
        self.assertEqual(case, original)
        self.assertEqual(got, solve(case))
        self.assertEqual(got["recommended"], "R20")
        self.assertEqual([r["passed"] for r in got["candidates"]], [False, True, True, False])
        self.assertEqual(got["candidates"][1]["cost"],
                         dict(source=case["prices"]["source"], total_fen=1230))
        case["prices"]["unit_fen"]["R24"] = 100
        self.assertEqual(solve(case)["recommended"], "R24")
        self.assertEqual(got["candidates"][-1]["failed"], ["motion"])
        self.assertFalse(got["engineering_release"])

    def test_course_function_first_then_simplicity(self):
        case = sample("course")
        expected = solve(case)
        self.assertEqual(expected["recommended"], "R24")
        self.assertEqual(expected["rank"], ["operations", "d_mm", "id"])
        self.assertEqual([r["passed"] for r in expected["candidates"]], [False,True,True,False])
        self.assertEqual(solve(dict(case, prices=object())), expected)
        for key in ("cost", "fen", "price", "quote"):
            self.assertNotIn(key, json.dumps(expected))
        case["candidates"].reverse()
        self.assertEqual(solve(case)["recommended"], "R24")
        case["candidates"][1]["operations"] = 3
        self.assertEqual(solve(case)["recommended"], "R20")

    def test_no_solution(self):
        got = solve(sample("impossible"))
        self.assertEqual(got["status"], "FAIL")
        self.assertIsNone(got["recommended"])
        self.assertTrue(all("max_bend_mm" in r["failed"] for r in got["candidates"]))

    def test_reject_incomplete_quote_or_unsupported_data(self):
        case = sample("engineering")
        for path, val in [(("prices",),None), (("prices","source"),""),
                          (("prices","unit_fen","R16"),0), (("prices","unit_fen","R20"),True),
                          (("prices","unit_fen","extra"),1), (("material","sn"),[[10,5],[20,6]]),
                          (("material","sn"),[[10,50],[10,5]]), (("material","sn"),[[10,600],[5,1]]),
                          (("material","nu"),.5), (("material","ultimate_MPa"),150),
                          (("blocks",0,"a","tension_N"),-2), (("blocks",0,"a","Fy_N"),10),
                          (("blocks",0,"cycles"),1.5), (("blocks",0,"b","T_Nmm"),float("inf")),
                          (("process","source")," "), (("limits","max_damage"),1.1),
                          (("model",),"threaded"), (("candidates",1,"id"),"R16"),
                          (("motion","obstacles",0,"id"),"shaft"), (("blocks",),[])]:
            with self.subTest(path=path,val=val), self.assertRaises(ValueError):
                trial = deepcopy(case)
                obj = trial
                for k in path[:-1]:
                    obj = obj[k]
                obj[path[-1]] = val
                solve(trial)
        del case["prices"]["unit_fen"]["R26"]
        with self.assertRaises(ValueError):
            solve(case)

    def test_manufacturing_closed_bands(self):
        case = sample("course")
        case["limits"].update(min_d_mm=19.95, max_d_mm=20.05)
        case["process"].update(min_half_band_mm=.05, min_ra_um=1.6, max_blank_mm=20.05,
                               max_length_mm=130)
        c = case["candidates"][1]
        c["blank_mm"] = 20.05
        self.assertEqual(solve(case)["recommended"], "R20")
        for key,value,failed in (("half_band_mm",.049,"half_band_mm"),("blank_mm",20.04,"blank_mm"),
                                 ("blank_mm",20.06,"blank_mm"),("ra_um",.79,"ra_um"),
                                 ("d_mm",20.0001,"max_d_mm"),("d_mm",19.9999,"min_d_mm")):
            trial = deepcopy(case)
            trial["candidates"][1][key] = value
            self.assertIn(failed,solve(trial)["candidates"][1]["failed"])

    def test_unseen_geometry_and_catalog(self):
        case = sample("course")
        case.update(length_mm=240, candidates=[dict(id="custom", d_mm=35.12, half_band_mm=.02,
                                                   ra_um=1, blank_mm=36, operations=4)])
        case["limits"]["max_d_mm"] = 36
        case["process"]["max_blank_mm"] = 38
        case["motion"]["obstacles"][0]["xy_mm"] = [[-20,50]]*4
        self.assertEqual(solve(case)["recommended"], "custom")


class Strength(unittest.TestCase):
    def test_section_reference_and_damage(self):
        result = solve(sample("engineering"))["candidates"][1]
        block = result["blocks"][0]
        end = block["ends"][1]
        r = 19.95/2
        area, i = pi*r**2, pi*r**4/4
        sigma = 1000/area + 50000*r/i
        tau = 65000*r/(2*i)
        self.assertAlmostEqual(end["vm_MPa"], sqrt(sigma*sigma+3*tau*tau), 11)
        self.assertAlmostEqual(end["bend_mm"], 50000*150**2/(2*210000*i), 12)
        self.assertAlmostEqual(end["twist_deg"], 65000*150*1.3/(210000*i)*180/pi, 12)
        # The amplitude envelope uses half the changes before taking magnitudes.
        corrected = sqrt((400/area+50000*r/i)**2 + 3*tau*tau)/(1-1/area)
        self.assertAlmostEqual(block["goodman_MPa"], corrected, 11)
        reference = 10**(5 + log10(160/corrected)/log10(160/95))
        self.assertAlmostEqual(block["life_cycles"]/reference, 1, 12)
        expected = 120000/reference + 240000/10000000
        self.assertAlmostEqual(result["damage"], expected, 13)
        self.assertAlmostEqual(result["spectra_to_unit_damage"], 1/expected, 11)

    def test_reversed_torque_and_static_only(self):
        spec = sample("course")
        a = dict(tension_N=0, Mx_Nmm=0, My_Nmm=0, T_Nmm=50000)
        spec["blocks"] = [dict(cycles=125000,a=a,b=dict(a,T_Nmm=-50000))]
        row = solve(spec)["candidates"][1]
        block, = row["blocks"]
        self.assertEqual(block["mean_MPa"], 0)
        self.assertAlmostEqual(block["amplitude_MPa"], sqrt(3)*16*50000/(pi*19.95**3), 11)
        self.assertEqual(block["basis"], "LAST_POINT_BOUND")
        spec["blocks"][0]["b"] = a
        row = solve(spec)["candidates"][1]
        self.assertEqual(row["damage"],0)
        self.assertIsNone(row["spectra_to_unit_damage"])
        self.assertEqual(row["blocks"][0]["basis"], "STATIC_ONLY")

    def test_sum_before_reject_and_equal_damage_limit(self):
        spec = sample("course")
        a = dict(tension_N=0,Mx_Nmm=0,My_Nmm=0,T_Nmm=10000)
        spec["blocks"] = [dict(cycles=2500000,a=a,b=dict(a,T_Nmm=-10000))]*2
        self.assertEqual(solve(spec)["recommended"],"R16")
        spec["blocks"][1] = dict(spec["blocks"][1],cycles=2500001)
        self.assertEqual(solve(spec)["status"], "FAIL")

    def test_curve_endpoints_and_half_log(self):
        curve = [[100,400],[10000,100]]
        for point, expect in ((401,(None,"ABOVE_CURVE")), (400,(100,"ANCHOR")),
                              (100,(10000,"ANCHOR")), (1,(10000,"LAST_POINT_BOUND"))):
            self.assertEqual(_life(point,curve),expect)
        self.assertAlmostEqual(_life(200,curve)[0], 1000, 9)

    def test_goodman_denominator_and_outside_curve(self):
        spec = sample("course")
        a = dict(tension_N=1000000,Mx_Nmm=0,My_Nmm=0,T_Nmm=0)
        spec["blocks"] = [dict(cycles=1,a=a,b=dict(a,T_Nmm=1))]
        for axial, basis in ((1000000,"GOODMAN_DOMAIN"), (0,"ABOVE_CURVE")):
            spec["blocks"][0].update(a=dict(a,tension_N=axial,T_Nmm=-2e6), b=dict(a,tension_N=axial,T_Nmm=2e6))
            row = solve(spec)["candidates"][1]
            self.assertEqual(row["blocks"][0]["basis"], basis)
            self.assertIsNone(row["damage"])
            self.assertIsNone(row["spectra_to_unit_damage"])
            self.assertTrue({"yield","fatigue"}.issubset(row["failed"]))


class VerificationCLI(unittest.TestCase):
    def test_entrypoints_and_exit_codes(self):
        tools = cli("tools")
        for name,code in (("engineering",0),("course",0),("impossible",1),("crossing",1)):
            op = "sweep" if name=="crossing" else "run"
            result = cli(op, tools["examples"][name],code=code)
            obj = (sweep if op=="sweep" else solve)(sample(name))
            self.assertEqual({k:result[k] for k in obj}, obj)
            self.assertEqual(result["native_status"], "NOT_RUN")
            self.assertFalse(result["engineering_release"])

    def test_cli_ignores_course_quotes_before_conversion(self):
        base = (DATA/"course.json").read_bytes()
        noisy = base.replace(b"{", b'{"prices":{"source":"private","x":1e999},', 1)
        self.assertEqual(cli("run","-",data=base), cli("run","-",data=noisy))

    def test_cli_errors_are_explicit(self):
        data = (DATA/"crossing.json").read_bytes()
        for bad in (b'{"schema":1,"schema":2}', b"[]", data.replace(b"0.25", b"0.25000000000000000001"),
                    data.replace(b"0.25", b"NaN"), data.replace(b"0.25", b"1e-999")):
            self.assertEqual(cli("sweep","-",data=bad,code=2)["status"], "ERROR")
