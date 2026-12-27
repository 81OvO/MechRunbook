from copy import deepcopy
from dataclasses import replace
import json
from math import cos, hypot, pi, radians, sin
from pathlib import Path
import unittest
from unittest.mock import patch

from mechrunbook import api
from mechrunbook.adapters import Trace, compare_trace
from mechrunbook.mechanisms import DEFAULTS
from mechrunbook.model import Analysis, Criterion, Mechanism, Metric

ROOT = Path(__file__).resolve().parents[1]


def example(name):
    return json.loads((ROOT / "examples" / (name + ".json")).read_text(encoding="utf-8"))


class CompositionTests(unittest.TestCase):
    def setUp(self):
        self.request = example("solve")
        self.solved = api.solve(self.request)
        self.limits = example("limits")

    def test_discovery(self):
        desc = api.tools()
        self.assertEqual(set(desc["tools"]), {"tools", "solve", "check", "report", "run", "compare", "sw", "adams", "fem3d", "contact", "rotary", "sheets", "process", "supply", "cell", "bridge", "pressline", "bolster", "featuretree", "sketchsolve", "shapeops", "driveparts", "gearbox", "fabrication", "remodel", "assemblies", "shopprints", "modelcheck", "seat", "transferline", "connection", "sizing", "fea", "manufacture", "agent", "verification", "knowledge", "assembly", "design", "solid", "drawing", "machine", "optimize", "synthesis", "dynamics", "delivery", "concept", "diagnose", "system", "turning", "catalog", "impact", "cycle", "exam", "blind", "reopen", "articulation", "sweep", "structural", "spatial", "multibody"})
        sc = desc["mechanisms"]["slider_crank"]
        self.assertEqual(sc["defaults"], {"bias": [0.0, "mm"]})
        self.assertEqual(sc["criteria"]["max_abs_error"]["parameter"], "tolerance")

    def test_no_implicit_limits(self):
        self.assertEqual(self.solved.document["status"], "SOLVED")
        self.assertNotIn("checks", self.solved.document["cases"][0])
        self.assertNotIn("tolerance", self.solved.document["cases"][0]["normalized"])
        self.assertEqual(self.request, example("solve"))
        with self.assertRaises(ValueError):
            api.solve(example("batch"))

    def test_reuse_with_different_limits_and_subset(self):
        previous = deepcopy(self.solved)
        def no_solve(*args):
            self.fail("check called a mechanism solver")
        registry = {k: replace(p, evaluate=no_solve) for k, p in DEFAULTS.items()}
        ok = api.check(self.solved, self.limits, registry=registry)
        fail = api.check(self.solved, example("narrow"), registry=registry)
        self.assertEqual(ok.document["status"], "PASS")
        self.assertEqual(fail.document["status"], "FAIL")
        self.assertEqual(list(fail.curves), ["rocker"])
        self.assertEqual([c["status"] for c in fail.document["cases"][0]["checks"]],
                         ["FAIL", "FAIL"])
        self.assertEqual(self.solved, previous)
        self.assertEqual(self.limits, example("limits"))

    def test_report_without_solve_or_check(self):
        checked = api.check(self.solved, self.limits)
        with patch.object(api, "solve", side_effect=AssertionError), \
                patch.object(api, "check", side_effect=AssertionError):
            self.assertIn("全部工况通过", api.report(checked))
        with self.assertRaises(ValueError):
            api.report(self.solved)

    def test_extension_without_source_edits(self):
        def evaluate(params, phases):
            series = tuple(params["height"] for _ in phases)
            return Analysis("示例", "常量", {"height_mm": series},
                            (Metric("height", "高度", series[0], "mm", 0),),
                            "height_mm", "高度 / mm")
        plugin = Mechanism({"height": "mm"}, evaluate,
                           {"height": Criterion("upper", "mm", "<=")}, "test", lambda p: None)
        registry = {"fixed": plugin}
        request = {"schema": 1, "cases": [{"id": "test", "mechanism": "fixed", "steps": 4,
                                            "parameters": {"height": [1, "cm"]}}]}
        self.assertIn("fixed", api.tools(registry=registry)["mechanisms"])
        result = api.solve(request, registry=registry)
        limits = {"schema": 1, "limits": {"test": {"upper": [10, "mm"]}}}
        self.assertEqual(api.check(result, limits, registry=registry).document["status"], "PASS")
        with self.assertRaises(ValueError):
            api.solve(request)

    def test_inclusive_thresholds_without_hidden_slack(self):
        low, high = self.solved.document["cases"][1]["metrics"]
        lower = low["actual"]
        self.limits["limits"]["rocker"] = {
            "min_angle": [lower, "deg"], "max_angle": [high["actual"], "deg"]}
        self.assertEqual(api.check(self.solved, self.limits).document["status"], "PASS")
        self.limits["limits"]["rocker"]["min_angle"][0] += 1e-11
        self.assertEqual(api.check(self.solved, self.limits).document["status"], "FAIL")

    def test_bad_selections_and_limits(self):
        for limits in ({}, {"unknown": {}}, {"slider": {"tolerance": [-1, "mm"]}},
                       {"slider": {"tolerance": [0, "deg"]}},
                       {"rocker": {"min_angle": [10, "deg"]}},
                       {"rocker": {"min_angle": [135, "deg"], "max_angle": [130, "deg"]}}):
            with self.subTest(limits=limits), self.assertRaises(ValueError):
                api.check(self.solved, {"schema": 1, "limits": limits})

    def test_bad_schema(self):
        for value in (False, 1.0, "1", 2):
            with self.subTest(value=value), self.assertRaises(ValueError):
                api.solve(dict(self.request, schema=value))

    def test_bad_identifiers_or_sampling(self):
        for field, value in (("id", "../file"), ("id", "ROCKER"), ("steps", 3),
                             ("steps", True), ("steps", 36001), ("mechanism", "other"),
                             ("extra", "x")):
            request = deepcopy(self.request)
            request["cases"][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                api.solve(request)

    def test_reject_wrong_units_and_nonfinite_parameters(self):
        for pair in ([0, "mm"], [-1, "mm"], [1, "rad"], [float("inf"), "mm"],
                     [True, "mm"], [float("nan"), "mm"], [1], "25 mm", ["25", "mm"]):
            self.request["cases"][0]["parameters"]["crank"] = pair
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                api.solve(self.request)

    def test_no_singular_or_unreachable_geometry(self):
        for i, key, value in ((0, "rod", 25), (0, "rod", 5), (1, "coupler", 50),
                              (1, "coupler", 49), (1, "rocker", 5), (1, "ground", 20)):
            request = deepcopy(self.request)
            request["cases"][i]["parameters"][key] = [value, "mm"]
            with self.subTest(i=i, value=value), self.assertRaises(ValueError):
                api.solve(request)

    def test_unit_conversion(self):
        p = self.request["cases"][0]["parameters"]
        p.update(crank=[2.5, "cm"], rod=[0.1, "m"], bias=[0, "um"])
        self.assertEqual(api.solve(self.request).curves, self.solved.curves)
        self.limits["limits"]["rocker"].update(min_angle=[0, "rad"], max_angle=[pi, "rad"])
        self.assertEqual(api.check(self.solved, self.limits).document["status"], "PASS")


class GeometryTests(unittest.TestCase):
    def test_slider_closure_and_sign(self):
        c = api.solve(example("solve")).curves["slider"]
        for phase, value in zip(c["phase_deg"], c["solved_mm"], strict=True):
            t = radians(phase)
            self.assertAlmostEqual(hypot(125 - value - 25 * cos(t), 25 * sin(t)), 100, places=10)
        self.assertAlmostEqual(c["solved_mm"][0], 0)
        self.assertAlmostEqual(c["solved_mm"][180], 50)
        self.assertEqual(c["solved_mm"][0], c["solved_mm"][-1])

    def test_bias_changes_comparison_only(self):
        original = api.run(example("batch"))
        a, b = (original.curves[k] for k in ("slider-ok", "slider-bias"))
        self.assertEqual(a["solved_mm"], b["solved_mm"])
        self.assertEqual(a["reference_mm"], b["reference_mm"])
        self.assertLess(max(a["abs_error_mm"]), 1e-10)
        self.assertAlmostEqual(max(b["abs_error_mm"]), 0.05)

    def test_four_bar_circle_closure(self):
        c = api.solve(example("solve")).curves["rocker"]
        for q, angle in zip(c["phase_deg"], c["rocker_deg"], strict=True):
            x, y = 100 + 70 * cos(radians(angle)), 70 * sin(radians(angle))
            self.assertGreater(y, 0)
            self.assertAlmostEqual(hypot(x - 20 * cos(radians(q)), y - 20 * sin(radians(q))),
                                   85, places=10)

    def test_coarse_sampling_does_not_hide_rocker_violation(self):
        request = example("solve")
        request["cases"][1]["steps"] = 4
        result = api.solve(request)
        limits = example("narrow")
        limits["limits"]["rocker"]["max_angle"] = [139.6, "deg"]
        self.assertLess(max(result.curves["rocker"]["rocker_deg"]), 139.6)
        checked = api.check(result, limits)
        minimum, maximum = checked.document["cases"][0]["checks"]
        self.assertAlmostEqual(minimum["actual"], 106.068459383)
        self.assertAlmostEqual(maximum["actual"], 139.685090825)
        self.assertEqual(maximum["status"], "FAIL")


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.solved = api.solve(example("solve"))
        curve = self.solved.curves["slider"]
        self.trace = Trace("synthetic fixture", self.solved.document["input_sha256"], "slider",
                           "mm", curve["phase_deg"], curve["reference_mm"], True, True, True, True)

    def check(self, trace):
        return compare_trace(self.solved, "slider", "reference_mm", trace, [1, "um"])

    def test_trace_comparison(self):
        self.assertEqual(self.check(self.trace)["status"], "PASS")
        shifted = tuple(x + 0.01 for x in self.trace.values)
        self.assertEqual(self.check(replace(self.trace, values=shifted))["status"], "FAIL")

    def test_missing_or_failed_stage_blocks_result(self):
        for field in ("calculation", "measurement", "saved", "exited_cleanly"):
            for value in (False, None, "true", 1):
                with self.subTest(stage=field, value=value), self.assertRaises(ValueError):
                    self.check(replace(self.trace, **{field: value}))

    def test_mismatched_source_is_rejected(self):
        for key, value in (("source", " "), ("input_sha256", "other"), ("case_id", "other"),
                           ("unit", "deg"), ("phase_deg", ()), ("values", (float("nan"),)),
                           ("values", self.trace.values[:-1])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check(replace(self.trace, **{key: value}))


class StandaloneTests(unittest.TestCase):
    def test_equal_maxima_and_negative_angles(self):
        result = api.compare({"schema": 1, "observed": {"values": [-1, 1], "unit": "deg"},
                              "reference": {"values": [0, 0], "unit": "rad"},
                              "tolerance": [1, "deg"]})
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["worst_index"], 0)
        self.assertEqual(result["observed"], -1.0)

