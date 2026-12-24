"""Mechanics, feasible Pareto sets and deterministic, mode-specific decisions."""
from copy import deepcopy
import json
from math import inf, nextafter, pi, sqrt
from pathlib import Path
import unittest

from mechrunbook.optimize import solve
from mechrunbook.optimize.engine import _cost, _frontier


def example(mode):
    path = Path(__file__).resolve().parents[1]/"examples"/"optimize"/(mode+".json")
    return json.loads(path.read_bytes())


class Optimize(unittest.TestCase):
    def setUp(self):
        self.engineering = example("engineering")
        self.course = example("course")

    def test_same_function_different_decision(self):
        eng, course = solve(self.engineering), solve(self.course)
        for result in (eng, course):
            self.assertEqual(result["status"], "PASS")
            self.assertEqual((result["total"], result["feasible_count"]), (288, 140))
            self.assertEqual(result["recommended"], result["pareto"][0])
            self.assertEqual(result["recommended"], result["candidates"][0]["id"])
            self.assertEqual(result["recheck"]["id"], result["recommended"])
            self.assertTrue(result["recheck"]["passed"])
            self.assertLess(result["recheck"]["max_relative_error"], 1e-7)
        self.assertEqual((eng["recommended"], eng["pareto_count"]), ("T-14x22x1", 19))
        self.assertEqual((course["recommended"], course["pareto_count"]), ("S-12x16", 25))
        solid, tube = course["candidates"][0], eng["candidates"][0]
        self.assertGreater(solid["metrics"]["mass_kg"], tube["metrics"]["mass_kg"])
        self.assertLess(solid["complexity"]["operations"], tube["complexity"]["operations"])
        self.assertTrue(all("cost" not in row for row in course["candidates"]))
        self.assertEqual({r["id"]:r["checks"] for r in eng["candidates"]},
                         {r["id"]:r["checks"] for r in course["candidates"]})

    def test_ignore_entire_price_block(self):
        expected = solve(self.course)
        for value in (None, 0, object(), [1,2], "bad", self.engineering["prices"], {"tube":float("nan")}):
            self.assertEqual(solve(dict(self.course, prices=value)), expected)

    def test_price_breakdown_and_switch(self):
        winner = solve(self.engineering)["candidates"][0]
        self.assertEqual(winner["cost"], dict(stock_fen=446, cut_fen=100, deburr_fen=40, total_fen=586))
        self.engineering["prices"]["tube"]["stock_fen_per_kg"] *= 4
        self.assertEqual(solve(self.engineering)["recommended"], "S-12x16")
        rate = self.engineering["prices"]["solid"]
        self.assertEqual(_cost(rate, 200000, 0)["stock_fen"], 1)
        self.assertEqual(_cost(rate, 199999, 0)["stock_fen"], 0)

    def test_reject_missing_or_invalid_engineering_rates(self):
        for section in ("solid", "tube"):
            for key in self.engineering["prices"][section]:
                bad = deepcopy(self.engineering)
                del bad["prices"][section][key]
                with self.assertRaises(ValueError):
                    solve(bad)
                for value in (True, 0, -1, 1.1, 10**7+1, None, "10"):
                    bad["prices"][section][key] = value
                    with self.assertRaises(ValueError):
                        solve(bad)
        for key in self.engineering["prices"]:
            bad = deepcopy(self.engineering)
            del bad["prices"][key]
            with self.assertRaises(ValueError):
                solve(bad)
        for text in ("", "one two", "foo\n", "<script>", "a"*65, None, 8):
            self.engineering["prices"]["source"] = text
            with self.assertRaises(ValueError):
                solve(self.engineering)
        del self.engineering["prices"]
        with self.assertRaises(ValueError):
            solve(self.engineering)

    def test_grid_completeness_and_order_independence(self):
        snapshot = deepcopy(self.engineering)
        expected = solve(self.engineering)
        self.assertEqual(snapshot, self.engineering)
        rows = sorted(expected["candidates"], key=lambda r:r["iteration"])
        self.assertEqual([r["iteration"] for r in rows], list(range(1,289)))
        self.assertEqual(len({r["id"] for r in rows}), 288)
        self.assertEqual([r["id"] for r in rows[:4]], ["S-10x10","T-10x10x1","T-10x10x2","T-10x10x3"])
        for values in self.engineering["grid"].values():
            values.reverse()
        self.assertEqual(solve(self.engineering), expected)

    def test_strength_motion_and_stability(self):
        rows = solve(self.course)["candidates"]
        for row in rows:
            b, h, t = (row[k]*1e-3 for k in ("width_x_mm","height_y_mm","wall_mm"))
            bi, hi = (b-2*t, h-2*t) if t else (0,0)
            area = b*h-bi*hi
            ix,iy = (b*h**3-bi*hi**3)/12, (h*b**3-hi*bi**3)/12
            weak = min(ix,iy)
            x = row["metrics"]
            self.assertAlmostEqual(x["mass_kg"], area*0.3*7800)
            self.assertAlmostEqual(x["weight_N"], area*0.3*7800*9.80665)
            self.assertAlmostEqual(x["stress_MPa"], 100*0.3*h/(2*ix*1e6))
            self.assertAlmostEqual(x["deflection_mm"], 100*0.3**3*1e3/(3*210e9*ix))
            self.assertAlmostEqual(x["stiffness_N_mm"]*x["deflection_mm"], 100)
            self.assertAlmostEqual(x["frequency_Hz"], (1.875104068711961/0.3)**2*sqrt(210e9*weak/(7800*area))/(2*pi))
            self.assertAlmostEqual(x["critical_load_N"], pi*pi*210e9*weak/0.6**2)
            self.assertAlmostEqual(x["buckling_factor"], x["critical_load_N"]/1000)
            self.assertEqual(row["weak_axis"], "xy" if b==h else "x" if b<h else "y")
            self.assertEqual(len(row["checks"]), 6)
            self.assertEqual(row["reasons"], [c["key"] for c in row["checks"] if c["margin"]<0])
            self.assertEqual(row["feasible"], not row["reasons"])

    def test_each_limit_is_inclusive(self):
        for check in solve(self.course)["candidates"][0]["checks"]:
            key, value = check["key"], check["actual"]
            self.course["limits"][key] = value
            winner = solve(self.course)["candidates"][0]
            self.assertTrue(winner["feasible"])
            self.assertEqual(winner["id"], "S-12x16")
            self.course["limits"][key] = nextafter(value, -inf if check["op"]=="<=" else inf)
            rejected = next(r for r in solve(self.course)["candidates"] if r["id"]=="S-12x16")
            self.assertIn(key, rejected["reasons"])
            self.course = example("course")

    def test_feasible_pareto_exactly(self):
        for spec in (self.engineering, self.course):
            result = solve(spec)
            def objectives(row):
                first = row["cost"]["total_fen"] if spec["mode"]=="engineering" else row["complexity"]["operations"]
                return first, row["metrics"]["mass_kg"], -row["metrics"]["stiffness_N_mm"]
            def dominates(a,b):
                return a!=b and all(x<=y for x,y in zip(a,b))
            rows = [r for r in result["candidates"] if r["feasible"]]
            expected = [r["id"] for r in rows if not any(dominates(objectives(s),objectives(r)) for s in rows)]
            self.assertEqual(result["pareto"], expected)
            self.assertEqual([r["id"] for r in result["candidates"] if r["pareto"]], expected)

    def test_equal_objectives_and_tie_breaks(self):
        r = solve(self.engineering)
        first, second = r["candidates"][:2]
        self.assertEqual(first["cost"],second["cost"])
        self.assertEqual(first["metrics"]["mass_kg"],second["metrics"]["mass_kg"])
        self.assertGreater(first["metrics"]["stiffness_N_mm"], second["metrics"]["stiffness_N_mm"])
        self.assertFalse(second["pareto"])
        first["pareto"] = False
        another = dict(first, id="same-objectives")
        self.assertEqual(list(_frontier([first,another])), [first["id"],another["id"]])

    def test_course_can_require_tubing(self):
        self.course["limits"]["max_mass_kg"] = 0.2
        result = solve(self.course)
        self.assertTrue(result["recommended"].startswith("T-"))
        self.assertTrue(all(r["section"]=="tube" for r in result["candidates"] if r["feasible"]))

    def test_infeasible_with_reasons(self):
        for spec in (self.engineering,self.course):
            spec["limits"]["max_deflection_mm"] = 1e-6
            result = solve(spec)
            self.assertEqual(result["status"], "FAIL")
            self.assertEqual(result["feasible_count"], 0)
            self.assertIsNone(result["recommended"])
            self.assertIsNone(result["recheck"])
            self.assertEqual(result["pareto"], [])
            self.assertTrue(all("max_deflection_mm" in r["reasons"] for r in result["candidates"]))

    def test_closed_schema_and_ranges(self):
        for obj in (None, [], {"schema":1}, dict(self.course, schema=True), dict(self.course, mode="demo"),
                    dict(self.course, price=1), dict(self.course, force_y_N=0), dict(self.course, force_y_N=None),
                    dict(self.course, compression_N=0), dict(self.course, length_mm=250),
                    dict(self.course, length_mm=300.0), dict(self.course, length_mm=True)):
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                solve(obj)
        for section, key, value in (("grid","walls_mm",[5]), ("grid","widths_mm",[12,12]),
                                     ("grid","heights_mm",[16,1.5]), ("grid","walls_mm",[]),
                                     ("grid","widths_mm",[True]), ("limits","max_mass_kg",float("nan")),
                                     ("limits","min_frequency_Hz",0), ("material","E_MPa",float("inf")),
                                     ("material","density_kg_m3","7800"),("material","extra",1)):
            bad=deepcopy(self.course)
            bad[section][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                solve(bad)
        huge = dict(widths_mm=list(range(20,52)), heights_mm=list(range(20,52)), walls_mm=[1,2,3,4])
        with self.assertRaisesRegex(ValueError, "4096"):
            solve(dict(self.course, grid=huge, length_mm=750))


if __name__ == "__main__":
    unittest.main()
