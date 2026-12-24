"""Beam element, units, mode shapes, invariants and domain checks."""
from copy import deepcopy
import json
from math import cos, cosh, pi, sin, sinh, sqrt
from pathlib import Path
import unittest
from unittest.mock import patch

from mechrunbook.fea import solve
from mechrunbook.fea.element import _assemble


def example():
    return json.loads((Path(__file__).resolve().parents[1]/"examples/fea/cantilever.json").read_bytes())


class BeamStudy(unittest.TestCase):
    def setUp(self):
        self.spec = example()

    def test_element_and_assembly(self):
        # A single clamped unit element leaves exactly the free-end 2x2 block.
        k, m, g = _assemble(1)
        self.assertEqual(k, [[12, -6], [-6, 4]])
        self.assertAlmostEqual(m[0][0], 156/420)
        self.assertAlmostEqual(m[0][1], -22/420)
        self.assertAlmostEqual(g[1][1], 4/30)
        for matrix in _assemble(8):
            self.assertEqual(len(matrix), 16)
            self.assertEqual(matrix, list(map(list, zip(*matrix))))
            self.assertGreater(matrix[2][2], 0)
            self.assertNotEqual(matrix[0][2], 0)
            self.assertEqual(matrix[0][4], 0)

    def test_nodal_solution(self):
        r = solve(self.spec)
        self.assertEqual(r["status"], "SOLVED")
        self.assertEqual(r["warnings"], [])
        self.assertEqual(r["summary"]["mass_kg"], 0.468)
        self.assertAlmostEqual(r["section"]["Ix_mm4"], 5000/3)
        self.assertAlmostEqual(r["section"]["Iy_mm4"], 20000/3)
        self.assertAlmostEqual(r["summary"]["stiffness_y_N_mm"], 350/9)
        self.assertEqual(len(r["nodes"]), 17)
        for i, row in enumerate(r["nodes"]):
            s = i/16
            self.assertEqual(row["ux_mm"], 0)
            self.assertAlmostEqual(row["uy_mm"], -18/7*s**2*(3-s)/2, places=8)
            self.assertAlmostEqual(row["duy_dz"], -18/7/300*(3*s-1.5*s**2), places=9)
            self.assertAlmostEqual(row["sigma_mp_MPa"], 90*(1-s), places=7)
            self.assertAlmostEqual(row["sigma_pm_MPa"], -90*(1-s), places=7)

    def test_joint_transverse_load(self):
        self.spec["tip_force_N"] = {"y": -100, "x": 40}
        r = solve(self.spec)
        self.assertAlmostEqual(r["summary"]["tip_x_mm"], 9/35)
        self.assertAlmostEqual(r["summary"]["deflection_mm"], sqrt(1.01)*18/7)
        for suffix, expected in (("pp", 72), ("mp", 108), ("pm", -108), ("mm", -72)):
            self.assertAlmostEqual(r["nodes"][0][f"sigma_{suffix}_MPa"], expected)
        self.assertAlmostEqual(r["summary"]["max_abs_stress_MPa"], 108)

    def test_frequency_shape_and_polarity(self):
        for row in solve(self.spec)["modal"]:
            beta = (1.8751040687, 4.6940911330, 7.8547574382)[row["order"]-1]
            depth = 0.01 if row["axis"] == "y" else 0.02
            freq = beta**2/(2*pi*0.3**2)*depth*sqrt(210e9/(12*7800))
            self.assertAlmostEqual(row["frequency_Hz"]/freq, 1, delta=5e-5)
            a = (cosh(beta)+cos(beta))/(sinh(beta)+sin(beta))
            shape = [cosh(s)-cos(s)-a*(sinh(s)-sin(s)) for s in (i*beta/16 for i in range(17))]
            self.assertEqual(row["shape"][0], 0)
            self.assertEqual(row["shape"][-1], 1)
            for v, ref in zip(row["shape"], shape, strict=True):
                self.assertAlmostEqual(v, ref/shape[-1], delta=1e-5)

    def test_buckling_shape_factor(self):
        for row in solve(self.spec)["buckling"]:
            angle = pi*(row["order"]-0.5)
            expected = 210000*(5000/3 if row["axis"] == "y" else 20000/3)*(angle/300)**2
            self.assertAlmostEqual(row["critical_load_N"]/expected, 1, delta=1e-4)
            self.assertEqual(row["factor"], row["critical_load_N"]/1000)
            shape = [1-cos(angle*i/16) for i in range(17)]
            for v, ref in zip(row["shape"], shape, strict=True):
                self.assertAlmostEqual(v, ref/max(shape), places=8)

    def test_eigenvalue_order_and_ties(self):
        for width, first in ((5, "x"), (10, "x"), (20, "y")):
            r = solve(dict(self.spec, width_x_mm=width))
            for name, key in (("modal", "frequency_Hz"), ("buckling", "critical_load_N")):
                ordered = r[name]
                self.assertEqual(len(ordered), 6)
                self.assertEqual(ordered[0]["axis"], first)
                self.assertEqual(ordered, sorted(ordered, key=lambda row: (row[key], row["axis"])))
                if width == 10:
                    self.assertEqual(ordered[0][key], ordered[1][key])
                    self.assertEqual(ordered[1]["axis"], "y")

    def test_scaling(self):
        r = solve(self.spec)["summary"]
        doubled = solve(dict(self.spec, length_mm=600))["summary"]
        for name, ratio in (("mass_kg", 2), ("deflection_mm", 8), ("max_abs_stress_MPa", 2),
                            ("stiffness_x_N_mm", 1/8), ("frequency_Hz", 1/4), ("critical_load_N", 1/4)):
            self.assertAlmostEqual(doubled[name]/r[name], ratio)
        self.spec["material"]["density_kg_m3"] *= 4
        dense = solve(self.spec)["summary"]
        self.assertEqual(dense["mass_kg"], r["mass_kg"]*4)
        self.assertEqual(dense["frequency_Hz"], r["frequency_Hz"]/2)
        self.assertEqual(dense["critical_load_N"], r["critical_load_N"])

    def test_separate_cases(self):
        a = solve(self.spec)
        b = solve(dict(self.spec, compression_N=12000))
        self.assertEqual(b["nodes"], a["nodes"])
        self.assertEqual(b["modal"], a["modal"])
        self.assertEqual(b["summary"]["critical_load_N"], a["summary"]["critical_load_N"])
        self.assertAlmostEqual(b["summary"]["buckling_factor"], a["summary"]["buckling_factor"]/12)
        self.assertEqual(b["warnings"], ["compression_reaches_buckling"])
        self.assertEqual(b["status"], "SOLVED")
        c = solve(dict(self.spec, tip_force_N={"x": -200, "y": 0}))
        self.assertEqual(c["buckling"], a["buckling"])
        self.assertEqual(c["modal"], a["modal"])

    def test_call_isolation(self):
        snapshot = deepcopy(self.spec)
        result = solve(self.spec)
        result["modal"][0]["shape"][0] = 10
        self.assertEqual(result["modal"][1]["shape"][0], 0)
        self.assertEqual(solve(self.spec)["modal"][0]["shape"][0], 0)
        self.assertEqual(snapshot, self.spec)

    def test_mesh_checks(self):
        for n in (8, 10, 16, 30, 48, 64):
            r = solve(dict(self.spec, elements=n))
            self.assertEqual((n//2, n), (r["coarse_elements"], r["elements"]))
            self.assertEqual(r["status"], "SOLVED")
            self.assertLess(r["max_relative_residual"], 1e-7)
            self.assertEqual(len(r["convergence"]), 15)
            for row in r["convergence"]:
                self.assertTrue(row["passed"])
                if "3_" in row["metric"]:
                    self.assertLess(abs(row["fine"]-row["reference"]), abs(row["coarse"]-row["reference"]))

    def test_failed_check_is_retained(self):
        with patch("mechrunbook.fea.engine._analytical",
                   return_value={"critical_x1_N": 1, "critical_y1_N": 1}):
            result = solve(self.spec)
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["convergence"][0]["passed"])

    def test_scope_flags(self):
        self.spec.update(length_mm=100, tip_force_N={"x": 0, "y": -1e5})
        r = solve(self.spec)
        self.assertEqual(set(r["warnings"]), {"large_deflection", "short_beam", "high_nominal_strain"})

    def test_closed_input(self):
        for bad in (None, [], {}, dict(self.spec, extra=True), dict(self.spec, schema=True),
                    dict(self.spec, boundary="pinned"), dict(self.spec, model="plate"),
                    dict(self.spec, tip_force_N={"x": 0, "y": 0}), dict(self.spec, material=[])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                solve(bad)
        for key, values in (("elements", [7, 66, 11, 16.0, True]), ("compression_N", [0, -1, False, 1e13]),
                            ("width_x_mm", [1e-8, -1, "20", None, float("nan")]),
                            ("height_y_mm", [1e7, 0, True]), ("length_mm", [0, float("inf")])):
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    solve(dict(self.spec, **{key: value}))
        for key, value in (("x", 1e-11), ("z", 0), ("y", True), ("x", float("-inf"))):
            with self.assertRaises(ValueError):
                solve(dict(self.spec, tip_force_N=dict(self.spec["tip_force_N"], **{key:value})))
        for key, value in (("nu", 0.5), ("nu", -1), ("E_MPa", False), ("density_kg_m3", 0)):
            with self.assertRaises(ValueError):
                solve(dict(self.spec, material=dict(self.spec["material"], **{key:value})))


if __name__ == "__main__":
    unittest.main()
