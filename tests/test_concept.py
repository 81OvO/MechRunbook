"""Analytic checks, adverse offers and model/CLI boundaries for concept generation."""
from copy import deepcopy
import json
import math
from pathlib import Path
import subprocess
import sys
import unittest

from mechrunbook.concept import explore


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT/"examples"/"concept"


def example(mode="course"):
    return json.loads((EXAMPLES/f"{mode}.json").read_bytes())


def offers():
    # Synthetic records exercising comparison logic only.
    spec = example("engineering")
    rows = explore(spec)["candidates"]
    spec["market"]["quotes"] = [
        dict(specification_sha256=rows[i]["specification_sha256"], supplier="Test fixture",
             source=f"Mock record {i} including availability", issued="2026-01-01",
             expires="2026-01-15", available=True, total_minor=amount, evidence="document")
        for i, amount in ((1, 500), (6, 600), (10, 700), (0, 1))]
    return spec


class Concepts(unittest.TestCase):
    def test_enumeration_and_worst_values(self):
        spec = example()
        result = explore(spec)
        self.assertEqual(spec, example())
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["screening_status"], "PASS")
        self.assertFalse(result["engineering_release"])
        rows = result["candidates"]
        self.assertEqual(len(rows), 12)
        self.assertEqual(len({r["specification_sha256"] for r in rows}), 12)
        self.assertEqual([f["feasible"] for f in result["families"]], [1, 2])
        for row in rows:
            p = row["parameters"]
            if "arm" in p:
                gain, width = p["arm"]/p["tip"], p["arm"]+p["tip"]+10
            else:
                gain, width = p["slave"]**2/p["master"]**2, p["master"]+p["slave"]+20
            self.assertAlmostEqual(row["worst"]["force"], 100*gain)
            self.assertEqual(row["controlling"]["force"], "lower")
            self.assertEqual(row["worst"]["width"], width)
            self.assertEqual(row["feasible"], 2.5 <= gain <= 3.5 and width <= 105)
            for effort, case in zip((100, 120), row["cases"], strict=True):
                values = case["values"]
                self.assertAlmostEqual(values["force"]*values["travel"], 10*effort)
                self.assertAlmostEqual(case["checks"][2]["margin"], 540-effort*(gain+1))
        self.assertEqual(rows[0]["margins"][2], dict(case="upper", requirement=2, margin=-60, passed=False))
        self.assertEqual(rows[1]["margins"][0]["margin"], 50)
        self.assertAlmostEqual(rows[1]["margins"][1]["margin"], 5/6)

    def test_modes_and_pareto_witnesses(self):
        course, engineering = explore(example()), explore(example("engineering"))
        self.assertEqual(course["reference"], "rocker.0002")
        self.assertEqual(course["selected"], course["reference"])
        self.assertEqual(engineering["reference"], "fluid.0007")
        self.assertIsNone(engineering["selected"])
        self.assertEqual(engineering["commercial"]["missing"], engineering["model_order"])
        for result in (course, engineering):
            self.assertEqual(set(result["frontier"]), {"rocker.0002", "fluid.0007"})
            self.assertEqual(result["candidates"][10]["dominated_by"], "fluid.0007")
        self.assertEqual(course["families"][1]["delta_worst"], dict(force=24, width=-42))
        self.assertEqual(course["families"][1]["delta_complexity"], 4)

    def test_one_at_a_time_neighbors_include_failures(self):
        result = explore(example())
        self.assertEqual(len(result["sensitivity"]), 3)
        up, short, long = result["sensitivity"]
        self.assertEqual((up["parameter"], up["step"]), ("arm", 20))
        self.assertEqual(up["delta_margins"][2], -120)
        self.assertEqual((short["step"], long["step"]), (-5, 5))
        self.assertEqual(long["delta_worst"]["force"], -60)
        self.assertTrue(all(not n["feasible"] for n in result["sensitivity"]))

    def test_equal_vectors_survive_and_objective_order_matters(self):
        spec = example("engineering")
        clone = deepcopy(spec["families"][1])
        clone["id"] = "alternate"
        spec["families"].append(clone)
        self.assertIn("alternate.0013", explore(spec)["frontier"])
        spec["objectives"][1]["goal"] = "max"
        self.assertEqual(explore(spec)["reference"], "alternate.0013")
        spec["objectives"].reverse()
        self.assertEqual(explore(spec)["reference"], "rocker.0002")

    def test_inclusive_boundary_and_no_solution(self):
        spec = example()
        spec["requirements"][0]["limit"] = 300
        self.assertEqual(explore(spec)["selected"], "rocker.0002")
        spec["requirements"][0]["limit"] = math.nextafter(300, math.inf)
        self.assertEqual(explore(spec)["selected"], "fluid.0007")
        spec["requirements"][0]["limit"] = 400
        result = explore(spec)
        self.assertEqual(result["status"], "FAIL")
        self.assertIsNone(result["selected"])
        self.assertEqual(result["model_order"], [])
        self.assertEqual(result["frontier"], [])
        self.assertEqual(result["sensitivity"], [])
        self.assertEqual(len(result["candidates"]), 12)

    def test_equation_errors_do_not_stop_other_cases(self):
        for expr in ("1/(effort-120)", "sqrt(100-effort)", "exp(effort*10)",
                     "log(100-effort)", "-1", "1e-100**8"):
            spec = example()
            spec["families"][0]["equations"][-1]["expr"] = expr
            with self.subTest(expr=expr):
                result = explore(spec)
                row = result["candidates"][1]
                self.assertFalse(row["feasible"])
                self.assertEqual(row["cases"][1]["invalid_equation"], "complexity")
                self.assertIsNone(row["complexity"])
                self.assertEqual(result["selected"], "fluid.0007")

    def test_trig_and_text_boundaries(self):
        spec = example()
        spec["basis"] = "评价载荷等价性，另查有限元/试验与单元"
        spec["constants"]["theta"] = dict(value=0, unit="rad", source="neutral mechanism position")
        rule = spec["families"][0]["equations"][0]
        rule["expr"] = "arm/tip*cos(theta)+abs(-sin(pi*0))+max(0,min(atan2(0,1),3))"
        self.assertEqual(explore(spec)["selected"], "rocker.0002")
        rule["expr"] = "arm*tip**-1 + ceil(log(exp(0))) + floor(hypot(.3, .4))"
        self.assertEqual(explore(spec)["selected"], "rocker.0002")

    def test_unsafe_or_unbounded_expressions(self):
        for expr in ("__import__(x)", "arm.real", "arm[1]", "0 # ignored", "arm//tip",
                     "arm**tip", "arm**9", "arm**-9", "arm if tip else 2", "1,2", "lambda x:x",
                     "missing", "True", "force", "abs(1,2)", "1e999", "1e-999", "1.0000000000000001",
                     "1+2j", "0x12", "1+"*110+"3", " "*513, "()"):
            spec = example()
            spec["families"][0]["equations"][0]["expr"] = expr
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                explore(spec)

    def test_bad_contract_and_grid(self):
        for path, value in (
            (("schema",), True), (("mode",), "unknown"), (("basis",), ""),
            (("constants", "input_travel", "source"), " "),
            (("cases", 1, "id"), "LOWER"), (("cases", 0, "values", "effort", "unit"), "kN"),
            (("requirements", 2, "kind"), "function"), (("requirements", 1, "unit"), "m"),
            (("requirements", 2, "limit"), True), (("requirements", 3, "limit"), math.nan),
            (("objectives", 1, "goal"), "optimize"), (("objectives", 0, "unit"), "kN"),
            (("families", 1, "principle"), "BALANCE OF MOMENTS"), (("families", 0, "id"), "FLUID"),
            (("families", 0, "parameters", "arm", "values"), [30, 30]),
            (("families", 0, "parameters", "arm", "values"), [30, math.inf]),
            (("families", 0, "equations", 5, "unit"), "mm"),
            (("families", 0, "equations", 1, "id"), "arm"),
        ):
            spec = example()
            node = spec
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                explore(spec)

    def test_domain_bounds_and_unused_axis(self):
        for arm, tip in (([10], [12]), (list(range(200)), list(range(21)))):
            spec = example()
            params = spec["families"][0]["parameters"]
            params["arm"]["values"], params["tip"]["values"] = arm, tip
            with self.assertRaises(ValueError):
                explore(spec)
        spec = example()
        params = spec["families"][0]["parameters"]
        params["other"] = params["arm"]
        with self.assertRaises(ValueError):
            explore(spec)

    def test_labels_alone_are_not_a_second_model(self):
        spec = example()
        clone = deepcopy(spec["families"][0])
        clone.update(id="other", principle="Another name")
        clone["equations"][-1]["expr"] = "5"
        spec["families"][1] = clone
        with self.assertRaises(ValueError):
            explore(spec)
        spec = example()
        rocker = spec["families"][0]["equations"]
        rocker[0]["expr"], rocker[4]["expr"], rocker[5]["expr"] = "3", "80", "arm/tip"
        with self.assertRaises(ValueError):
            explore(spec)

    def test_strict_course_separation(self):
        spec = example()
        result = explore(spec)
        self.assertEqual(result, explore(dict(spec, prices=object())))
        self.assertNotIn("commercial", result)
        with self.assertRaises(ValueError):
            explore(dict(spec, market=offers()["market"]))
        for word in ("pricing", "uSd", "cost_per_kg", "￥", "CNY/件", "3元", "含税报价", "预算", "ｐｒｉｃｅ"):
            with self.subTest(word=word), self.assertRaises(ValueError):
                explore(dict(spec, basis=word))
        spec["families"][0]["equations"][0]["id"] = "price"
        with self.assertRaises(ValueError):
            explore(spec)


class Commercial(unittest.TestCase):
    def test_hard_gates_first_and_complete_scope(self):
        result = explore(offers())
        market = result["commercial"]
        self.assertTrue(market["complete"])
        self.assertEqual(market["audit"][-1]["reasons"], ["failed_gates"])
        self.assertNotIn("rocker.0001", market["eligible_offers"])
        self.assertEqual(result["selected"], "rocker.0002")
        self.assertEqual(market["versus_reference"]["delta_minor"], -100)
        self.assertEqual(market["versus_reference"]["delta_worst"], dict(force=-24, width=42))
        self.assertEqual(market["frontier"], ["rocker.0002", "fluid.0007"])
        self.assertFalse(market["evidence_authenticated"])
        self.assertFalse(market["procurement_release"])
        self.assertFalse(result["engineering_release"])
        self.assertEqual(result["status"], "UNVERIFIED")

    def test_changed_specs_void_binding(self):
        for edit in ("basis", "currency", "limit", "structure", "source"):
            spec = offers()
            if edit in ("basis", "currency"):
                spec["market"][edit] = "USD"
            elif edit == "limit":
                spec["requirements"][0]["limit"] -= 1
            else:
                spec["families"][1][edit] += " revised"
            with self.subTest(edit=edit):
                result = explore(spec)
                self.assertIsNone(result["selected"])
                self.assertTrue(all(item["reasons"] == ["specification_mismatch"]
                                    for item in result["commercial"]["audit"]))

    def test_uncovered_claims_are_never_ranked(self):
        for change, reason in ((dict(issued="2026-01-16", expires="2026-03-31"), "outside_validity"),
                               (dict(expires="2026-01-14"), "outside_validity"),
                               (dict(evidence="assumption"), "undocumented"),
                               (dict(available=False), "supply_unconfirmed"),
                               (dict(specification_sha256="0"*64), "specification_mismatch")):
            spec = offers()
            spec["market"]["quotes"][0].update(change)
            with self.subTest(change=change):
                result = explore(spec)
                market = result["commercial"]
                self.assertEqual(market["audit"][0]["reasons"], [reason])
                self.assertFalse(market["complete"])
                self.assertEqual(market["order"], [])
                self.assertEqual(market["missing"], ["rocker.0002"])
                self.assertIsNone(result["selected"])

    def test_missing_and_competing_offers(self):
        spec = offers()
        quotes = spec["market"]["quotes"]
        removed = quotes.pop(2)
        self.assertIsNone(explore(spec)["selected"])
        quotes.append(removed)
        quotes.append(dict(quotes[1], total_minor=500))
        result = explore(spec)
        self.assertEqual(result["selected"], "fluid.0007")
        self.assertEqual(result["commercial"]["eligible_offers"]["fluid.0007"]["offer_index"], 4)
        quotes[3]["total_minor"] = 100
        result = explore(spec)
        self.assertEqual(result["selected"], "fluid.0011")
        self.assertIn("fluid.0011", result["commercial"]["frontier"])
        self.assertNotIn("fluid.0011", result["frontier"])

    def test_inconsistent_quote_details(self):
        for change in (dict(issued="2026-01-16"), dict(expires="2026-02-30"), dict(total_minor=0),
                       dict(total_minor=0.1), dict(total_minor=True), dict(available=1), dict(supplier=" "),
                       dict(source=""), dict(evidence="verified"), dict(specification_sha256="wrong")):
            spec = offers()
            spec["market"]["quotes"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                explore(spec)

    def test_no_survivors_no_commercial_selection(self):
        spec = offers()
        spec["requirements"][0]["limit"] = 500
        result = explore(spec)
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["commercial"]["complete"])
        self.assertIsNone(result["selected"])


class Protocol(unittest.TestCase):
    def invoke(self, *args, data=b"", code=0):
        p = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "concept", *args],
                           cwd=ROOT, input=data, capture_output=True, timeout=30)
        self.assertEqual(p.returncode, code, p.stdout[:200])
        self.assertEqual(p.stderr, b"")
        return json.loads(p.stdout)

    def test_discovery_examples_and_stdin(self):
        info = self.invoke("tools")
        self.assertTrue((ROOT/info["guide"]).is_file())
        for mode, path in info["examples"].items():
            value = self.invoke("explore", path, code=3)
            expected = explore(example(mode))
            self.assertEqual({k:value[k] for k in expected}, expected)
            self.assertEqual(value["native_status"], "NOT_RUN")
            if mode == "course":
                noisy = (ROOT/path).read_bytes().replace(b"{", b'{"prices":{"secret":1e999},', 1)
                self.assertEqual(value, self.invoke("explore", "-", data=noisy, code=3))

    def test_cli_errors_and_failure(self):
        spec = example()
        spec["requirements"][0]["limit"] = 500
        body = json.dumps(spec).encode()
        self.assertEqual(self.invoke("explore", "-", data=body, code=1)["status"], "FAIL")
        for data in (b"[]", b'{"x":1,"x":2}', body.replace(b"500", b"500.000000000000001")):
            result = self.invoke("explore", "-", data=data, code=2)
            self.assertEqual((result["tool"], result["status"]), ("concept explore", "ERROR"))
