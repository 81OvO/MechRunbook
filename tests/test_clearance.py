"""Independent axial witnesses, incomplete budgets, strict JSON and public entry points."""
from copy import deepcopy
import json
from pathlib import Path
from random import Random
import subprocess
import sys
import unittest

from mechrunbook.verification import clearance


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/"examples"/"verification"
ZERO = dict(tolerance_mm=0, deflection_mm=0, overshoot_mm=0, required_gap_mm=0)


def sample(name="clearance"):
    return json.loads((DATA/(name+".json")).read_bytes())


def cli(*args, data=None, code=0, direct=False):
    module = ["mechrunbook.verification"] if direct else ["mechrunbook", "verification"]
    p = subprocess.run([sys.executable, "-B", "-S", "-m", *module, *args],
                       input=data, capture_output=True, cwd=ROOT, timeout=30)
    if p.returncode != code or p.stderr:
        raise AssertionError((p.returncode, p.stdout[:500], p.stderr[:500]))
    return json.loads(p.stdout)


class AxialClearance(unittest.TestCase):
    def test_asymmetric_stops_and_positive_equality(self):
        case = sample()
        original = deepcopy(case)
        result = clearance(case)
        self.assertEqual(case, original)
        self.assertEqual(result["travel_mm"], [-20, 25])
        self.assertEqual(result["status"], "PASS")
        self.assertTrue(result["budget_complete"])
        self.assertFalse(result["engineering_release"])
        for side, nominal, exact, margin in (("lower", 1, "2/5", 0), ("upper", 2, "23/20", .4)):
            row = result[side]
            self.assertEqual(row["budget"], case[side])
            self.assertEqual(row["nominal_gap_mm"], nominal)
            self.assertEqual(row["exact_worst_gap_mm"], exact)
            self.assertEqual(row["margin_mm"], margin)
            self.assertTrue(row["passed"])

    def test_zero_nominal_margin_does_not_pass(self):
        case = sample("clearance-missing")
        result = clearance(case)
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["budget_complete"])
        self.assertEqual(result["lower"]["nominal_gap_mm"], 6)
        self.assertEqual(result["upper"]["nominal_gap_mm"], 0)
        self.assertEqual(result["upper"]["nominal_kind"], "CONTACT")
        self.assertTrue(result["upper"]["violation_proven"])
        self.assertFalse(result["lower"]["violation_proven"])
        self.assertEqual(len(result["missing"]), 8)
        self.assertIsNone(result["upper"]["worst_gap_mm"])
        self.assertEqual(result["upper"]["kind"], "INCOMPLETE")
        case.update(lower=ZERO, upper=ZERO)
        explicit = clearance(case)
        self.assertTrue(explicit["budget_complete"])
        self.assertEqual(explicit["status"], "FAIL")
        self.assertEqual(explicit["upper"]["kind"], "CONTACT")
        self.assertEqual(explicit["upper"]["margin_mm"], 0)

    def test_unchanged_overtravel_and_contact(self):
        case = dict(sample("clearance-missing"), lower=ZERO, upper=ZERO)
        for travel, lower, upper in (([-72, 66], -1, -1), ([-71, 65], 0, 0), ([-66, 64], 5, 1)):
            result = clearance(dict(case, travel_mm=travel))
            self.assertEqual(result["travel_mm"], travel)
            for side, gap in (("lower", lower), ("upper", upper)):
                row = result[side]
                self.assertEqual(row["nominal_gap_mm"], gap)
                self.assertEqual(row["kind"], "CLEAR" if gap > 0 else "CONTACT" if gap == 0 else "PENETRATION")

    def test_decimal_boundaries_without_rounding(self):
        case = sample()
        for loss, kind in ((.29999999999999993, "CLEAR"), (.3, "CLEAR"),
                           (.30000000000000004, "SHORTFALL"), (.6999999999999998, "SHORTFALL"),
                           (.7, "CONTACT"), (.7000000000000001, "PENETRATION")):
            with self.subTest(loss=loss):
                case["lower"]["overshoot_mm"] = loss
                result = clearance(case)
                self.assertEqual(result["lower"]["kind"], kind)
                self.assertEqual(result["lower"]["violation_proven"], kind != "CLEAR")
                self.assertEqual(result["status"], "PASS" if kind == "CLEAR" else "FAIL")
                self.assertEqual(result["upper"]["kind"], "CLEAR")

    def test_each_missing_term_is_unresolved(self):
        for side in ("lower", "upper"):
            for key in ZERO:
                case = sample()
                del case[side][key]
                result = clearance(case)
                self.assertEqual(result["missing"], [f"{side}.{key}"])
                self.assertEqual(result["status"], "FAIL")
                self.assertEqual(result[side]["kind"], "INCOMPLETE")
                self.assertIsNone(result[side]["margin_mm"])
                self.assertEqual(result[side]["worst_gap_mm"] is None, key != "required_gap_mm")
                case[side][key] = None
                self.assertEqual(clearance(case), result)
        case = sample("clearance-missing")
        del case["lower"], case["upper"]
        self.assertEqual(len(clearance(case)["missing"]), 8)

    def test_known_violation_with_partial_budget(self):
        case = sample()
        case["lower"] = {"tolerance_mm": .75, "required_gap_mm": .3}
        row = clearance(case)["lower"]
        self.assertTrue(row["violation_proven"])
        self.assertEqual(row["gap_upper_bound_mm"], .25)
        self.assertIsNone(row["worst_gap_mm"])
        self.assertEqual(row["kind"], "INCOMPLETE")
        case["lower"].update(deflection_mm=.25, overshoot_mm=.125, required_gap_mm=None)
        row = clearance(case)["lower"]
        self.assertEqual(row["kind"], "PENETRATION")
        self.assertEqual(row["worst_gap_mm"], -.125)
        self.assertTrue(row["violation_proven"])

    def test_integer_grid_against_explicit_sweep(self):
        rng = Random(835)
        for _ in range(96):
            a = rng.randrange(-100, 50)
            b = a + rng.randrange(1, 40)
            q0 = rng.randrange(-30, 30)
            q1 = q0 + rng.randrange(0, 30)
            low = a + q0 - rng.randrange(-2, 20)
            high = max(low+1, b + q1 + rng.randrange(-2, 20))
            case = dict(schema=1, moving_mm=[a, b], stops_mm=[low, high], travel_mm=[q0, q1],
                        lower={k:rng.randrange(5) for k in ZERO}, upper={k:rng.randrange(5) for k in ZERO})
            gaps = [(a+q-low, high-(b+q)) for q in range(q0, q1+1)]
            result = clearance(case)
            for i, side in enumerate(("lower", "upper")):
                budget = case[side]
                nominal = min(pair[i] for pair in gaps)
                worst = nominal - sum(budget.values()) + budget["required_gap_mm"]
                self.assertEqual(result[side]["nominal_gap_mm"], nominal)
                self.assertEqual(result[side]["worst_gap_mm"], worst)
                self.assertEqual(result[side]["passed"], worst > 0 and worst >= budget["required_gap_mm"])

    def test_stationary_interval_and_coordinate_shift(self):
        case = dict(sample(), travel_mm=[5, 5])
        shifted = dict(case, moving_mm=[88, 118], stops_mm=[67, 145])
        for side in ("lower", "upper"):
            self.assertEqual(clearance(case)[side], clearance(shifted)[side])
        self.assertEqual(clearance(case)["lower"]["nominal_gap_mm"], 26)
        self.assertEqual(clearance(case)["upper"]["nominal_gap_mm"], 22)

    def test_reject_malformed_geometry_and_unknown_keys(self):
        case = sample()
        for bad in (None, {}, [], dict(case, schema=True), dict(case, schema=1.0),
                    dict(case, moving_mm=[-3, -3]), dict(case, stops_mm=[20, 19]),
                    dict(case, stops_mm=[0, 0]), dict(case, travel_mm=[25, -20]),
                    dict(case, travel_mm=[0, 10, 20]), dict(case, moving_mm=[0, "10"]),
                    dict(case, travel_mm=(1, 2)), dict(case, stops_mm=[True, 2]),
                    dict(case, model="unknown"), dict(case, lower=None), dict(case, upper=[]),
                    dict(case, upper={"overtravel_mm": .5})):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                clearance(bad)
        for key in ("schema", "moving_mm", "stops_mm", "travel_mm"):
            with self.assertRaises(ValueError):
                clearance({k:v for k,v in case.items() if k != key})

    def test_reject_invalid_deductions_and_targets(self):
        for key in ZERO:
            for value in (True, False, -1, "0", [], {}, 1e-10, 1e7, float("nan"), float("inf")):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    clearance(dict(sample(), lower={key:value}))


class ClearanceCLI(unittest.TestCase):
    def test_discovery_file_stdin_and_module_entry(self):
        tools = cli("tools")
        self.assertIn("clearance INPUT", tools["commands"])
        self.assertIn("mechrunbook.verification.clearance", tools["api"])
        for name, code in (("clearance", 0), ("clearance-missing", 1)):
            path = tools["examples"][name]
            out = cli("clearance", path, code=code)
            self.assertEqual(out, cli("clearance", "-", data=(ROOT/path).read_bytes(), code=code, direct=True))
            api = clearance(sample(name))
            self.assertEqual({k:out[k] for k in api}, api)
            self.assertEqual(out["native_status"], "NOT_RUN")

    def test_invalid_inputs_and_precision_loss_are_errors(self):
        base = (DATA/"clearance.json").read_bytes()
        for bad in (b"[]", b"{", b"["*1200+b"]"*1200, b" "*1048577,
                    base.replace(b'"lower": {', b'"lower": {"tolerance_mm": 1,'),
                    *(base.replace(b"0.1,", value+b",", 1)
                      for value in (b"NaN", b"Infinity", b"1e999", b"1e-999", b"0.100000000000000001"))):
            self.assertEqual(cli("clearance", "-", data=bad, code=2)["status"], "ERROR")
