"""Tapered probe FE assembly, independent references, limits and rejection cases."""

import json
import math
import unittest
from unittest.mock import patch

from mechrunbook.dynamics import probe


SPEC = dict(length_mm=90, root_d_mm=10, tip_d_mm=6, E_MPa=70000, limit_MPa=80, limit_mm=.25)


class TaperedCantilever(unittest.TestCase):
    def test_unit_element_and_clamp(self):
        band = probe._assemble(1, 1)
        matrix = [[band[max(i, j)][abs(i-j)] for j in range(4)] for i in range(4)]
        expected = [[12, 6, -12, 6], [6, 4, -6, 2], [-12, -6, 12, -6], [6, 2, -6, 4]]
        for row, ref in zip(matrix, expected, strict=True):
            for value, exact in zip(row, ref, strict=True):
                self.assertAlmostEqual(value, exact, places=12)
        u = probe._displacements(band, 1)
        self.assertEqual(u[:2], [0, 0])
        self.assertAlmostEqual(u[2], 1/3)
        self.assertAlmostEqual(u[3], 1/2)
        self.assertAlmostEqual(probe._assemble(2, 1)[2][0], 24)
        self.assertLess(probe._assemble(2, .5)[2][0], 24)

    def test_equilibrium_and_mesh_refinement(self):
        result = probe.solve(SPEC, 10)
        self.assertEqual(result["status"], "PASS")
        self.assertTrue(result["converged"])
        self.assertFalse(result["engineering_release"])
        rows = result["meshes"]
        self.assertEqual([m["elements"] for m in rows], [8, 16, 32, 64])
        for m in rows:
            self.assertEqual(m["free_dofs"], 2*m["elements"])
            self.assertAlmostEqual(m["reaction_N"], -10, delta=1e-6)
            self.assertAlmostEqual(m["reaction_Nmm"], -900, delta=1e-4)
            self.assertLess(m["relative_residual"], 1e-7)
        for a, b in zip(rows, rows[1:]):
            self.assertLess(b["deflection_error"], a["deflection_error"])
            self.assertLess(b["stress_error"], a["stress_error"])
        for field in ("deflection_mm", "stress_MPa", "peak_x_mm", "reaction_N", "reaction_Nmm"):
            self.assertEqual(result[field], rows[-1][field])
        self.assertAlmostEqual(result["peak_x_mm"], 22.5)
        self.assertAlmostEqual(result["stress_MPa"], 32*10*67.5/(math.pi*9**3), delta=.0002)

    def test_direct_curvature_integral_and_section_scan(self):
        # A different taper puts the true maximum between FE nodes.
        spec = dict(SPEC, tip_d_mm=4.3, length_mm=113)
        force = 3.17
        result = probe.solve(spec, force)
        self.assertEqual(result["status"], "PASS")
        count = 8000
        h = 113/count
        curvatures, stresses = [], []
        for i in range(count+1):
            diameter = 10 - 5.7*i/count
            moment = force*(113-i*h)
            curvatures.append(moment/(70000*math.pi*diameter**4/64))
            stresses.append(moment*32/(math.pi*diameter**3))

        def integral(values):
            weights = [1] + [4 if i % 2 else 2 for i in range(1, count)] + [1]
            return h*math.fsum(w*v for w,v in zip(weights, values, strict=True))/3

        tip = integral([(113-i*h)*v for i,v in enumerate(curvatures)])
        self.assertAlmostEqual(result["reference"]["deflection_mm"]/tip, 1, delta=1e-11)
        self.assertAlmostEqual(result["deflection_mm"]/tip, 1, delta=1e-5)
        self.assertAlmostEqual(result["meshes"][-1]["tip_rotation_rad"]/integral(curvatures), 1, delta=1e-5)
        self.assertAlmostEqual(result["reference"]["stress_MPa"]/max(stresses), 1, delta=1e-7)
        self.assertAlmostEqual(result["stress_MPa"]/max(stresses), 1, delta=1e-3)
        self.assertLess(abs(result["peak_x_mm"] - stresses.index(max(stresses))*h), 113/64)

    def test_stationary_point_within_element(self):
        # A constructed Hermite field has curvature 1+2r and diameter 1-r/2.
        peak, station = probe._peak([0, 0, 5/6, 2], 1, .5)
        self.assertAlmostEqual(station, .75)
        self.assertAlmostEqual(peak, 1.5625)

    def test_uniform_and_shallow_taper(self):
        uniform = probe.solve(dict(SPEC, tip_d_mm=10), 7)
        for m in uniform["meshes"]:
            self.assertEqual(m["peak_x_mm"], 0)
            self.assertAlmostEqual(m["deflection_mm"], 7*90**3/(3*70000*math.pi*10**4/64), delta=1e-9)
            self.assertAlmostEqual(m["stress_MPa"], 32*7*90/(math.pi*1000), delta=1e-7)
        shallow = probe.solve(dict(SPEC, tip_d_mm=9), 7)
        self.assertEqual(shallow["reference"]["peak_x_mm"], 0)
        self.assertAlmostEqual(shallow["stress_MPa"], uniform["stress_MPa"], delta=.001)
        self.assertGreater(shallow["deflection_mm"], uniform["deflection_mm"])

    def test_zero_load_and_scaling(self):
        result = probe.solve(SPEC, 0)
        self.assertEqual(result["status"], "PASS")
        self.assertIsNone(result["peak_x_mm"])
        for key in ("deflection_mm", "stress_MPa", "reaction_N", "reaction_Nmm"):
            self.assertEqual(result[key], 0)
        baseline = probe.solve(SPEC, 5)
        changed = probe.solve(dict(SPEC, E_MPa=140000), 10)
        self.assertAlmostEqual(changed["stress_MPa"], 2*baseline["stress_MPa"])
        self.assertAlmostEqual(changed["deflection_mm"], baseline["deflection_mm"])
        self.assertEqual(probe.solve(SPEC, 1e6)["status"], "FAIL")

    def test_screening_and_known_violations(self):
        self.assertEqual(probe.solve(SPEC, 22)["failed"], ["deflection_mm"])
        constrained = probe.solve(dict(SPEC, limit_MPa=9), 10)
        self.assertEqual(constrained["failed"], ["stress_MPa"])
        self.assertEqual(constrained["status"], "FAIL")
        both = probe.solve(SPEC, 100)
        self.assertEqual(set(both["failed"]), {"deflection_mm", "stress_MPa"})
        short = probe.solve(dict(SPEC, length_mm=20), 10)
        self.assertEqual(short["status"], "UNVERIFIED")
        self.assertIn("short_beam", short["unresolved"])
        large = probe.solve(dict(SPEC, limit_mm=100, limit_MPa=10000), 500)
        self.assertEqual(large["status"], "UNVERIFIED")
        self.assertIn("large_displacement", large["unresolved"])

    def test_near_limit_and_rounded_to_zero(self):
        # At the exact model limit the discretized field is still slightly higher.
        limit = probe.solve(SPEC, 10)["reference"]["stress_MPa"]
        near = probe.solve(dict(SPEC, limit_MPa=limit), 10)
        self.assertEqual(near["failed"], [])
        self.assertTrue(near["converged"])
        self.assertEqual(near["status"], "UNVERIFIED")
        self.assertIn("mesh_limit_disagreement", near["unresolved"])
        tiny = probe.solve(SPEC, math.ulp(0.0))
        self.assertIn("response_underflow", tiny["unresolved"])
        self.assertEqual(tiny["status"], "UNVERIFIED")

    def test_mesh_mismatch_or_bad_pivot_cannot_pass(self):
        steep = dict(SPEC, tip_d_mm=.5)
        pending = probe.solve(steep, .01)
        self.assertEqual(pending["status"], "UNVERIFIED")
        self.assertFalse(pending["converged"])
        self.assertIn("mesh_verification", pending["unresolved"])
        self.assertEqual(probe.solve(steep, 100)["status"], "FAIL")
        with self.assertRaises(ArithmeticError):
            probe._displacements([[0.0]*4 for _ in range(4)], 1)
        with patch.object(probe, "_displacements", side_effect=ArithmeticError("pivot")):
            failed = probe.solve(SPEC, 10)
            self.assertEqual(failed["status"], "UNVERIFIED")
            self.assertIsNone(failed["deflection_mm"])
            self.assertIn("stiffness_solve", failed["unresolved"])
            self.assertEqual(probe.solve(SPEC, 22)["status"], "FAIL")

    def test_domain_and_json_contract(self):
        for x in (None, "", [], {}, dict(SPEC, extra=1), dict(SPEC, length_mm=.9),
                  dict(SPEC, root_d_mm=501), dict(SPEC, tip_d_mm=10.1), dict(SPEC, tip_d_mm=.05),
                  dict(SPEC, E_MPa=0), dict(SPEC, limit_MPa=-1), dict(SPEC, limit_mm=0)):
            with self.subTest(case=x), self.assertRaises(ValueError):
                probe.solve(x, 0)
        for bad in (True, None, "7", math.inf, -math.inf, math.nan, -1, 1e6+1, 10**500):
            with self.subTest(force=bad), self.assertRaises(ValueError):
                probe.solve(SPEC, bad)
        for name in SPEC:
            for bad in (False, True, math.inf, math.nan, "2"):
                with self.subTest(name=name, bad=bad), self.assertRaises(ValueError):
                    probe.solve({**SPEC, name: bad}, 1)
        spec = dict(SPEC)
        r = probe.solve(spec, 5)
        self.assertEqual(json.loads(json.dumps(r, allow_nan=False)), r)
        r["inputs"]["length_mm"] = 1
        self.assertEqual(spec, SPEC)


if __name__ == "__main__":
    unittest.main()
