"""Independent checks for the rotating span and post screening operation."""
import json
from math import pi, sqrt
from pathlib import Path
import subprocess
import sys
import unittest

from mechrunbook.verification import span


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/verification/span.json"


def sample():
    return json.loads(DATA.read_bytes())


class Span(unittest.TestCase):
    def test_equilibrium_and_transfer(self):
        result = span(sample())
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["screening_status"], "PASS")
        self.assertEqual(result["controlling"], dict(case="center", check="deflection"))
        self.assertEqual(len(result["assumptions"]), 5)
        c = result["cases"][0]
        self.assertEqual(c["reactions_N"], {"left":420, "right":180})
        self.assertEqual(c["peak_moment_Nmm"], 180*280)
        for side, value in c["reactions_N"].items():
            self.assertEqual(c["posts"][side]["compression_N"], value)
        self.assertAlmostEqual(c["posts"]["left"]["critical_N"], pi**3*200000*16**4/64/480**2)
        self.assertAlmostEqual(c["shear_MPa"], 4*420/(3*pi*12**2))
        self.assertAlmostEqual(c["bending_MPa"], 420*120*12/c["inertia_mm4"])
        self.assertAlmostEqual(c["checks"]["shaft_yield_bound"]["demand"]**2,
                               c["bending_MPa"]**2 + 3*c["shear_MPa"]**2)
        self.assertAlmostEqual(c["checks"]["shaft_shear"]["allowable"], 160/sqrt(3))

    def test_peak_from_piecewise_cubic_and_mirror(self):
        spec = sample()
        center = span(spec)["cases"][1]
        ei = 205000*pi*24**4/64
        self.assertAlmostEqual(center["deflection_mm"], 650*400**3/(48*ei))
        self.assertEqual(center["peak_x_mm"], 200)
        for a in (1, 20, 120, 190, 220, 350, 399):
            spec["cases"][0]["x_mm"] = a
            c = span(spec)["cases"][0]
            def y(x):
                t, b = (x,400-a) if x <= a else (400-x,a)
                return 600*b*t*(400**2-b**2-t**2)/(6*400*ei)
            x = c["peak_x_mm"]
            self.assertAlmostEqual(y(x),c["deflection_mm"])
            self.assertGreater(y(x),max(y(x-.01),y(x+.01),y(a)))
            spec["cases"][0]["x_mm"] = 400-a
            mirror = span(spec)["cases"][0]
            self.assertAlmostEqual(x+mirror["peak_x_mm"],400)
            self.assertAlmostEqual(c["deflection_mm"],mirror["deflection_mm"])

    def test_decimal_boundaries(self):
        spec = sample()
        spec["cases"][0]["x_mm"] = .000001
        spec["cases"][1].update(x_mm=399.999999, force_N=600)
        left, right = span(spec)["cases"]
        self.assertEqual(left["reactions_N"]["right"], right["reactions_N"]["left"])
        self.assertEqual(left["deflection_mm"], right["deflection_mm"])
        for a in (.0000011, 399.9999989):
            spec["cases"][1]["x_mm"] = a
            span(spec)
        for a in (.0000009, 399.9999991):
            spec["cases"][1]["x_mm"] = a
            with self.assertRaises(ValueError):
                span(spec)
        spec["cases"] = spec["cases"][:1]
        spec["shaft"].update(span_mm=100.6, d_mm=10.06)
        self.assertNotIn("span_to_diameter_below_10", span(spec)["cases"][0]["domain_issues"])
        spec["shaft"]["span_mm"] = 100.599999
        self.assertIn("span_to_diameter_below_10", span(spec)["cases"][0]["domain_issues"])

    def test_documented_scope_and_independence(self):
        spec = sample()
        for row in [spec["limits"],spec["shaft"]["material"],spec["posts"]["material"],*spec["cases"]]:
            row["basis"] = "documented"
        result = span(spec)
        self.assertEqual(result["status"], "PASS")
        self.assertFalse(result["engineering_release"])
        spec["cases"][0]["cycles"] += 1
        self.assertNotEqual(result["inputs"], spec)

    def test_inapplicable_and_limit_precedence(self):
        spec = sample()
        spec["posts"]["left"]["length_mm"] = 100
        spec["cases"][0]["cycles"] = 10000001
        r = span(spec)
        self.assertEqual(r["screening_status"], "UNVERIFIED")
        c = r["cases"][0]
        self.assertIsNone(c["posts"]["left"]["critical_N"])
        for key in ("left_buckling","reversed_bending"):
            self.assertIsNone(c["checks"][key]["margin"])
        spec["limits"]["deflection_mm"] = .15
        self.assertEqual(span(spec)["status"], "FAIL")
        spec["shaft"]["d_mm"] = 45
        self.assertIn("span_to_diameter_below_10", span(spec)["cases"][0]["domain_issues"])
        spec["shaft"]["d_mm"] = 6
        self.assertIn("deflection_exceeds_1_percent_span", span(spec)["cases"][0]["domain_issues"])

    def test_separate_failure_modes(self):
        for check, path, field, value in (
                ("shaft_yield_bound", ("shaft","material"), "yield_MPa", 140),
                ("left_compression", ("posts","left"), "d_mm", 1),
                ("right_buckling", ("posts","right"), "K", 8),
                ("reversed_bending", ("shaft","material"), "reversed_bending_MPa", 45),
                ("deflection", ("limits",), "deflection_mm", .1)):
            spec = sample()
            item = spec
            for key in path:
                item = item[key]
            item[field] = value
            if check == "shaft_yield_bound":
                spec["limits"]["yield_factor"] = 5
            result = span(spec)
            self.assertEqual(result["status"],"FAIL",check)
            self.assertLess(result["cases"][0]["checks"][check]["margin"],0,check)

    def test_bad_inputs(self):
        for key, value in (("force_N",float("inf")),("force_N",float("nan")),("force_N",-1),
                           ("x_mm",400),("x_mm",0),("cycles",True),("id","Center"),
                           ("source"," "),("basis","measured"),("new_parameter",10)):
            spec = sample()
            spec["cases"][0][key] = value
            with self.assertRaises(ValueError):
                span(spec)
        spec = sample()
        del spec["shaft"]["material"]["source"]
        with self.assertRaises(ValueError):
            span(spec)
        spec = sample()
        spec["posts"]["material"]["id"] = "demo-shaft"
        with self.assertRaises(ValueError):
            span(spec)

    def test_cli_both_entrypoints(self):
        for entry in (["mechrunbook","verification"],["mechrunbook.verification"]):
            for raw, code in ((DATA.read_bytes(),3),(b'{"x":1,"x":2}',2),
                              (DATA.read_bytes().replace(b'"force_N": 600',b'"force_N": 1500'),1)):
                p = subprocess.run([sys.executable,"-B","-m",*entry,"span","-"],
                                   cwd=ROOT,input=raw,capture_output=True)
                self.assertEqual(p.returncode,code,p.stderr)
                r = json.loads(p.stdout)
                if code==3:
                    self.assertEqual(r["cases"],span(sample())["cases"])
