"""Recompute design decisions and ensure only verified sections reach manufacture."""
from copy import deepcopy
import json
from math import hypot, pi, sqrt
from pathlib import Path
import unittest
from unittest.mock import patch

from mechrunbook import fea, manufacture
from mechrunbook.agent import plan, solve

EXAMPLES = Path(__file__).resolve().parents[1]/"examples/agent"


def example(name):
    return json.loads((EXAMPLES/(name+".json")).read_bytes())


class AgentEngine(unittest.TestCase):
    def test_clause_input_repeats_the_same_design(self):
        self.assertEqual(plan(example("brief")),plan(example("repair")))

    def test_direct_success_different_objectives(self):
        eng,course = (solve(example(k)) for k in ("engineering","course"))
        for r in (eng,course):
            self.assertEqual((r["status"],r["stop"],r["attempt_count"]), ("PASS","VERIFIED",1))
            self.assertEqual(r["attempts"][0]["id"],r["recommended"])
            self.assertEqual(r["manufacturing"]["length_mm"],300)
            self.assertEqual(r["total"],5)
            self.assertFalse(r["engineering_release"])
            self.assertEqual([t["status"] for t in r["tasks"]],["PASS","PASS","PASS","SKIPPED","PASS"])
            small = next(x for x in r["candidates"] if x["id"]=="B18x12")
            self.assertEqual(small["reasons"],["max_deflection_mm"])
        self.assertEqual(eng["recommended"],"B20x12")
        self.assertEqual(course["recommended"],"B24x12")
        ec = {c["id"]:c for c in eng["candidates"]}
        self.assertEqual(ec["B20x12"]["cost"],dict(source="DEMO-STEEL-A", stock_fen=1179, cut_fen=100,
                                                   trim_fen=50,finish_fen=80,total_fen=1409))
        self.assertEqual(ec["B24x12"]["cost"]["total_fen"],1528)
        self.assertEqual(ec["B24x12"]["operations"],2)
        self.assertEqual(ec["B20x12"]["operations"],3)
        self.assertTrue(all(c["checks"]==ec[c["id"]]["checks"] for c in course["candidates"]))

    def test_price_independence_and_engineering_switch(self):
        course = example("course")
        baseline = plan(course)
        for data in ({},None,example("engineering")["prices"],object(),{"ignored":float("inf")}):
            self.assertEqual(plan(dict(course,prices=data)),baseline)
        for marker in ('"prices"', '"cost"', '_fen', 'DEMO-STEEL-A'):
            self.assertNotIn(marker,json.dumps(baseline))
        other = example("engineering")
        other["prices"]["trim_fen"] = 900
        self.assertEqual(solve(other)["recommended"],"B24x12")
        for key in other["prices"]:
            bad = deepcopy(other)
            del bad["prices"][key]
            answer = solve(bad)
            self.assertEqual(answer["stop"],"MISSING")
            self.assertEqual(answer["missing"],["prices."+key])
            self.assertFalse(answer["candidates"])
        del other["prices"]
        self.assertEqual(solve(other)["missing"],["prices"])

    def test_actual_feedback_and_no_requirements_changed(self):
        brief = example("repair")
        snapshot = deepcopy(brief)
        with patch.object(fea,"solve",wraps=fea.solve) as verify, patch.object(manufacture,"build",wraps=manufacture.build) as draw:
            canonical,answer,studies,drawing = plan(brief)
        self.assertEqual(verify.call_count,2)
        draw.assert_called_once_with(drawing)
        self.assertEqual(canonical,snapshot)
        self.assertEqual(brief,snapshot)
        self.assertEqual(answer["stop"],"VERIFIED")
        self.assertEqual([s["status"] for s in answer["tasks"]],["PASS"]*5)
        self.assertEqual(answer["loads"]["force_x_N"],100)
        self.assertAlmostEqual(answer["loads"]["force_y_N"],-98.0665)
        first,second = answer["attempts"]
        self.assertEqual(first["id"],"B20x12")
        self.assertEqual(first["reasons"],["max_deflection_mm","max_stress_MPa"])
        self.assertEqual(first["excluded"],["B22x12"])
        self.assertEqual(first["next"],second["id"])
        self.assertEqual(second["id"],"B24x12")
        self.assertTrue(second["passed"])
        self.assertEqual(answer["recommended"],second["id"])
        self.assertEqual(drawing["width_mm"],24)
        self.assertEqual(drawing["thickness_mm"],12)
        self.assertEqual(drawing["upper_mm"],0.2)
        self.assertEqual(manufacture.build(drawing)["length_max_mm"],300.2)
        for item in first["feedback"]:
            self.assertEqual([c["key"] for c in item["checks"]],first["reasons"])
            self.assertEqual(item["rejected"],any(not c["passed"] for c in item["checks"]))
        for step,(request,study) in zip(answer["attempts"],studies,strict=True):
            self.assertEqual(step["input"],request)
            self.assertEqual(step["summary"],study["summary"])
            self.assertEqual(request["length_mm"],300.2)
            self.assertEqual(request["compression_N"],1000)
            self.assertEqual(request["tip_force_N"]["x"],100)
            self.assertEqual(request["elements"],32)
            self.assertEqual(study["coarse_elements"],16)
            self.assertEqual(study,fea.solve(request))
            self.assertEqual({check["key"]:check["limit"] for check in step["checks"]},brief["limits"])

    def test_analytic_recalculation_from_si_properties(self):
        for step in solve(example("repair"))["attempts"]:
            req = step["input"]
            b,h,L = [req[k]*1e-3 for k in ("width_x_mm","height_y_mm","length_mm")]
            ix,iy = b*h**3/12,h*b**3/12
            fx,fy,e = 100,98.0665,210e9
            expected = dict(max_mass_kg=7800*b*h*L,
                            max_stress_MPa=(fy*h/ix+fx*b/iy)*L*.5e-6,
                            max_deflection_mm=hypot(fx/iy,fy/ix)*L**3*1e3/(3*e),
                            min_frequency_Hz=(1.875104068711961/L)**2*sqrt(e*min(ix,iy)/(7800*b*h))/(2*pi),
                            min_buckling_factor=pi*pi*e*min(ix,iy)/(4*L*L*1000))
            for check in step["checks"]:
                t = expected[check["key"]]
                self.assertAlmostEqual(t,check["analytical"])
                self.assertAlmostEqual(check["fea"]/t,1,places=6)
                worse = max if check["op"]=="<=" else min
                expected_value = check["analytical"] if check["key"] == "max_mass_kg" else worse(check["fea"],check["analytical"])
                self.assertEqual(check["actual"],expected_value)

    def test_exact_decimal_mass_at_and_below_maximum(self):
        for width,upper,kg in [(25,.2,.702468), (22,.1,.61796592)]:
            spec = example("engineering")
            spec["stock"] = [dict(width_mm=width, thickness_mm=12, blank_width_mm=width)]
            spec["finish"]["upper_mm"] = upper
            spec["limits"]["max_mass_kg"] = kg
            result = solve(spec)
            self.assertEqual(result["status"], "PASS")
            mass = next(c for c in result["attempts"][0]["checks"] if c["key"] == "max_mass_kg")
            self.assertEqual((mass["basis"],mass["actual"],mass["passed"]),("decimal_volume",kg,True))
            spec["limits"]["max_mass_kg"] -= 1e-10
            self.assertEqual(solve(spec)["stop"],"EXHAUSTED")
            study = fea.solve(result["attempts"][0]["input"])
            study["summary"]["mass_kg"] *= 1.01
            with patch.object(fea,"solve",return_value=study), self.assertRaises(ArithmeticError):
                solve(spec)

    def test_budget_exhaustion_and_missing_are_distinct(self):
        for name,why,n in (("missing","MISSING",0),("budget","BUDGET",1),("impossible","EXHAUSTED",1)):
            with patch.object(manufacture,"build",side_effect=AssertionError("no drawing on failure")):
                spec,r,studies,drawing = plan(example(name))
            self.assertEqual((r["status"],r["stop"],len(studies)),("FAIL",why,n))
            self.assertIsNone(r["recommended"])
            self.assertIsNone(r["manufacturing"])
            self.assertIsNone(drawing)
            self.assertEqual(r["tasks"][-1]["status"],"SKIPPED")
            self.assertEqual(bool(r["remaining"]),why=="BUDGET")
            if name=="missing":
                self.assertEqual(r["missing"],["task.payload_kg"])
            if name=="budget":
                self.assertIsNone(r["attempts"][0]["next"])
                self.assertEqual(solve(dict(spec,max_attempts=2))["stop"],"VERIFIED")
        brief = example("engineering")
        brief["limits"]["max_mass_kg"] = .01
        r = solve(brief)
        self.assertEqual(r["stop"],"EXHAUSTED")
        self.assertEqual(r["attempt_count"],0)
        self.assertTrue(all("max_mass_kg" in x["reasons"] for x in r["candidates"]))

    def test_length_extreme_alone_can_trigger_correction(self):
        brief = example("engineering")
        brief["task"]["side_N"] = 0
        brief["limits"]["max_mass_kg"] = .5617
        answer = solve(brief)
        self.assertEqual(answer["stop"],"EXHAUSTED")
        self.assertEqual(answer["attempts"][0]["reasons"],["max_mass_kg"])
        brief["finish"]["upper_mm"] = 0
        self.assertEqual(solve(brief)["recommended"],"B20x12")

    def test_feedback_uses_only_failed_metrics_and_new_geometry(self):
        brief = example("repair")
        brief["limits"]["max_stress_MPa"] = 110
        answer = solve(brief)
        self.assertEqual(answer["attempt_count"],2)
        self.assertEqual(answer["attempts"][0]["reasons"],["max_deflection_mm"])
        self.assertEqual(answer["attempts"][0]["excluded"],[])
        self.assertEqual(answer["recommended"],"B22x12")
        brief["stock"].reverse()
        self.assertEqual(solve(brief),answer)

    def test_reject_solver_failures_and_unverifiable_drawing(self):
        brief = example("engineering")
        with patch.object(fea,"solve",return_value={"status":"FAIL"}), self.assertRaises(ArithmeticError):
            solve(brief)
        with patch.object(manufacture,"build",return_value={"status":"ERROR"}), self.assertRaises(ArithmeticError):
            solve(brief)
        bad = plan(brief)[2][0][1]
        bad["summary"]["deflection_mm"] = float("nan")
        with patch.object(fea,"solve",return_value=bad), self.assertRaises(ArithmeticError):
            solve(brief)

    def test_solver_warnings_block_drawings(self):
        brief = example("engineering")
        brief["task"]["compression_N"] = 100000
        brief["limits"]["min_buckling_factor"] = .01
        answer = solve(brief)
        self.assertEqual(answer["stop"],"EXHAUSTED")
        self.assertGreater(len(answer["attempts"]),0)
        self.assertTrue(all("warning.compression_reaches_buckling" in a["reasons"] for a in answer["attempts"]))
        self.assertIsNone(answer["manufacturing"])

    def test_closed_schema_boundaries(self):
        brief = example("engineering")
        for change in (dict(mode="demo"),dict(schema=True),dict(max_attempts=True),dict(max_attempts=0),
                       dict(max_attempts=33),dict(stock=[]),dict(stock=brief["stock"]*2),
                       dict(drawing="../"),dict(revision="1\n"),dict(agent="external"),dict(prices=None)):
            with self.subTest(change=change),self.assertRaises(ValueError):
                solve(dict(brief,**change))
        for obj,key,x in (("finish","ra_um",0),("finish","lower_mm",.1),("finish","upper_mm",.00001),
                          ("task","payload_kg",float("inf")),("task","side_N",1e-10),("task","span_mm",240),
                          ("task","compression_N",-1),("limits","min_frequency_Hz",float("nan")),
                          ("prices","source","<script>"),("prices","trim_fen",0),("prices","stock_fen_per_kg",1.2)):
            bad = deepcopy(brief)
            bad[obj][key] = x
            with self.subTest(key=key),self.assertRaises(ValueError):
                solve(bad)
        for change in (dict(blank_width_mm=1),dict(width_mm=15,thickness_mm=16),dict(width_mm=1.5)):
            bad = deepcopy(brief)
            bad["stock"][0].update(change)
            with self.assertRaises(ValueError):
                solve(bad)


if __name__ == "__main__":
    unittest.main()
