"""Off-line mechanics, ranking and closed-schema checks for the sizing engine."""
from copy import deepcopy
import json
import math
from pathlib import Path
import unittest

from mechrunbook.sizing.engine import select


def catalog():
    source = Path(__file__).resolve().parents[1] / "examples" / "sizing" / "axis.json"
    return json.loads(source.read_text(encoding="utf8"))


def single():
    request = catalog()
    for group, index in (("motors", 1), ("screws", 1), ("bearings", 1), ("reducers", 0)):
        request[group] = [request[group][index]]
    return request


def first(request):
    return select(request)["combinations"][0]


class SizingEngineTests(unittest.TestCase):
    def test_exhaustion_and_reproducible_ranking(self):
        q = catalog()
        before = deepcopy(q)
        result = select(q)
        self.assertEqual(q, before)
        json.dumps(result, allow_nan=False)
        self.assertEqual((result["status"], result["total"], result["feasible_count"]), ("PASS", 81, 2))
        rows = result["combinations"]
        self.assertEqual(len({tuple(r["ids"].values()) for r in rows}), 81)
        self.assertEqual(list(rows[0]["ids"].values()), ["M-B", "S-2010", "B-12", "R-2"])
        self.assertEqual([r["cost_points"] for r in rows[:2]], [120, 191])
        self.assertTrue(any(not r["feasible"] and r["cost_points"] < 120 for r in rows))
        for k in ("motors", "screws", "bearings", "reducers"):
            q[k].reverse()
        self.assertEqual(select(q), result)

    def test_equal_cost_then_headroom_then_identifiers(self):
        q = single()
        strong = q["motors"][0]
        q["motors"] += [dict(strong, id="A", max_rpm=3100), dict(strong, id="B")]
        self.assertEqual([r["ids"]["motor"] for r in select(q)["combinations"]], ["B", "M-B", "A"])
        q["motors"][1]["cost_points"] -= 1
        self.assertEqual(first(q)["ids"]["motor"], "A")

    def test_signed_phases_and_time_closure(self):
        motion = select(single())["motion"]
        phases = motion["phases"]
        self.assertEqual(motion["shape"], "trapezoid")
        self.assertEqual([p["force_n"] for p in phases], [455, 320, 185, 0, -225, -90, 45, 0])
        self.assertAlmostEqual(motion["cycle_s"], 11 / 3)
        for p, following in zip(phases, phases[1:] + phases[:1]):
            self.assertEqual(p["end_mm_s"], following["start_mm_s"])
            self.assertAlmostEqual(p["end_mm_s"] - p["start_mm_s"], p["accel_mm_s2"] * p["duration_s"])
        self.assertAlmostEqual(sum(p["distance_mm"] for p in phases), 700)

    def test_short_stroke_zero_dwell_and_ramp_boundary(self):
        q = single()
        q["duty"].update(stroke_mm=10, accel_mm_s2=1000, dwell_s=0)
        for limit, expected in ((250, "triangle"), (100, "triangle"), (99, "trapezoid")):
            q["duty"]["speed_mm_s"] = limit
            result = select(q)
            m = result["motion"]
            self.assertEqual(m["shape"], expected)
            self.assertAlmostEqual(m["peak_mm_s"], min(100, limit))
            self.assertEqual(len(m["phases"]), 4 if limit >= 100 else 6)
            self.assertAlmostEqual(sum(p["turns"] for p in result["combinations"][0]["spectrum"]), 2)
            self.assertTrue(all(p["duration_s"] > 0 for p in m["phases"]))

    def test_power_flow_reverses_on_return_braking(self):
        q = single()
        result = first(q)
        p = {s["name"]: s for s in result["spectrum"]}
        self.assertAlmostEqual(p["return_cruise"]["motor_nm"], -90 * .01 / (2*math.pi*.9*2*.94))
        brake = p["return_decel"]
        self.assertAlmostEqual(brake["screw_nm"], 45 * .01 / (2*math.pi) * .84)
        alpha = 2 * math.pi * 300
        self.assertAlmostEqual(brake["output_nm"], brake["screw_nm"] + alpha * 7850*math.pi*.02**4*.8/32)
        self.assertAlmostEqual(brake["motor_nm"], brake["output_nm"] * .9/2 + alpha * 2 * .00009)
        self.assertEqual((p["far_dwell"]["motor_nm"], p["home_dwell"]["motor_nm"]), (0, 0))

    def test_stages_can_have_different_power_signs(self):
        q = single()
        q["duty"]["forward_n"] = 145
        decel = first(q)["spectrum"][2]
        self.assertGreater(decel["screw_nm"], 0)
        self.assertLess(decel["output_nm"], 0)
        self.assertAlmostEqual(decel["motor_nm"], decel["output_nm"] * .9/2 - 1200*math.pi*.00009)

    def test_ideal_stages_match_independent_inertia_balance(self):
        q = single()
        for group in ("screws", "reducers"):
            q[group][0].update(eta_drive=1, eta_back=1)
        q["duty"].update(forward_n=0, return_n=0)
        m = first(q)["metrics"]
        lead_radius = .01 / (2 * math.pi)
        j = (.8 * math.pi * .01**2 * 7850) * .01**2 / 2
        external = .00003 + (j + 45 * lead_radius**2) / 4
        self.assertAlmostEqual(m["reflected_kg_m2"], external)
        self.assertAlmostEqual(m["motor_peak_nm"], (external + .00006) * 6 / lead_radius)
        self.assertAlmostEqual(m["motor_rms_nm"], m["motor_peak_nm"] / math.sqrt(11))

    def test_turn_weighting_and_elapsed_life(self):
        q = single()
        m = first(q)["metrics"]
        # The sum of four ramp distances is 1/16.8 of the round trip.
        fraction = 1 / 67.2
        cube = fraction * (455**3 + 185**3 + 225**3 + 45**3) + (.5 - 2*fraction)*(320**3 + 90**3)
        self.assertAlmostEqual(m["screw_eq_n"], cube**(1/3))
        self.assertAlmostEqual(m["bearing_static_n"], .6*120 + 455)
        self.assertAlmostEqual(m["screw_life_h"], 1e6 * 6500**3 / cube / 70 * (11/3) / 3600)
        q["duty"]["dwell_s"] += 11/6
        longer = first(q)["metrics"]
        for k in ("screw_eq_n", "bearing_eq_n", "motor_peak_nm"):
            self.assertEqual(m[k], longer[k])
        for k in ("screw_life_h", "bearing_life_h"):
            self.assertAlmostEqual(longer[k], 2*m[k])
        self.assertAlmostEqual(longer["motor_rms_nm"], m["motor_rms_nm"]/math.sqrt(2))

    def test_support_length_scaling_and_derating(self):
        q = single()
        base = first(q)["metrics"]
        self.assertAlmostEqual(base["critical_rpm"], 3046.673841396444)
        self.assertAlmostEqual(base["euler_n"], 10418.108964580739)
        q["duty"]["span_mm"] *= 2
        row = first(q)
        self.assertIn("screw_critical", row["reasons"])
        checks = {c["key"]: c for c in row["checks"]}
        self.assertAlmostEqual(checks["screw_critical"]["limit"], base["critical_rpm"] * .2)
        self.assertAlmostEqual(checks["screw_buckling"]["limit"], base["euler_n"] / 8)
        self.assertAlmostEqual(row["metrics"]["screw_kg_m2"], base["screw_kg_m2"] * 2)

    def test_margins_reasons_and_no_solution(self):
        q = catalog()
        seen = set()
        for duty in ({}, {"mass_kg": 1500}, {"speed_mm_s": 900}):
            q["duty"].update(duty)
            result = select(q)
            if duty:
                self.assertEqual((result["status"], result["feasible_count"]), ("FAIL", 0))
            for row in result["combinations"]:
                checks = row["checks"]
                self.assertEqual(len({c["key"] for c in checks}), 19)
                self.assertEqual(row["reasons"], [c["key"] for c in checks if not c["pass"]])
                self.assertEqual(row["feasible"], not row["reasons"])
                seen.update(row["reasons"])
                for c in checks:
                    a, b = c["actual"], c["limit"]
                    if c["op"] == "=":
                        self.assertEqual(c["pass"], a == b)
                        self.assertIsNone(c["margin_pct"])
                        self.assertIsNone(c["utilization"])
                    else:
                        u = a/b if c["op"] == "<=" else b/a
                        self.assertEqual(c["pass"], u <= 1)
                        self.assertAlmostEqual(c["margin_pct"], 100*(1-u))
        self.assertEqual(len(seen), 19)

    def test_exact_limits_and_nearby_failure(self):
        q = single()
        life = first(q)["metrics"]["bearing_life_h"]
        q["duty"]["life_h"] = life
        q["motors"][0]["max_rpm"] = 3000
        self.assertEqual(first(q)["reasons"], [])
        q["duty"]["life_h"] = math.nextafter(life, math.inf)
        q["motors"][0]["max_rpm"] = math.nextafter(3000, 0)
        self.assertEqual(first(q)["reasons"], ["motor_speed", "bearing_life"])

    def test_missing_unknown_and_invalid_records(self):
        q = single()
        for key, record in list(q.items()):
            missing = deepcopy(q)
            del missing[key]
            with self.assertRaisesRegex(ValueError, key):
                select(missing)
            if type(record) not in (dict, list):
                continue
            item = record[0] if isinstance(record, list) else record
            for field in list(item):
                value = item.pop(field)
                with self.assertRaisesRegex(ValueError, field):
                    select(q)
                for invalid in (None, True, False, "", [], {}, math.inf, -math.inf, math.nan, 10**5000):
                    item[field] = invalid
                    with self.assertRaises(ValueError):
                        select(q)
                item[field] = value
            item["typo"] = 1
            with self.assertRaisesRegex(ValueError, "typo"):
                select(q)
            del item["typo"]

    def test_shape_bounds_duplicates_and_contradictions(self):
        q = single()
        for bad in (None, [], {1: None}, dict(q, schema=True), dict(q, source="unverified"),
                    dict(q, motors=[]), dict(q, motors=[q["motors"][0], dict(q["motors"][0], id="m-b")]),
                    dict(q, duty=dict(q["duty"], stroke_mm=701)),
                    dict(q, reducers=[dict(q["reducers"][0], eta_back=1.01)]),
                    dict(q, reducers=[dict(q["reducers"][0], ratio=.9)]),
                    dict(q, motors=[dict(q["motors"][0], continuous_nm=3)]),
                    dict(q, screws=[dict(q["screws"][0], root_mm=20)]),
                    dict(q, screws=[dict(q["screws"][0], drive_mm=21)]),
                    dict(q, bearings=[dict(q["bearings"][0], id="=1+1")])):
            with self.assertRaises(ValueError):
                select(bad)
        for group in ("motors", "screws"):
            q[group] = [dict(q[group][0], id=str(n)) for n in range(45)]
        with self.assertRaisesRegex(ValueError, "2000"):
            select(q)
