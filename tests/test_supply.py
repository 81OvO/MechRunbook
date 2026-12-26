"""Fictional sourcing records, mutation tests and an independent order oracle."""
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from math import pi
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook.supply import review, review_pins, specification_sha256, tools
from mechrunbook.supply.economics import _best_quantity
from mechrunbook.supply.evidence import claims


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT/"examples/supply"
SIMPLE = "D1+G1+B1+A1+H1+F1+F1+S1+M1"
ECONOMIC = "D2+G2+B1+A1+H1+F1+F1+S1+M1"


def batch(name="batch"):
    return json.loads((EXAMPLE/(name+".json")).read_bytes())


def pick(items, key):
    return next(x for x in items if x["id"] == key)


def quote(spec, key):
    return pick(spec["prices"]["quotes"], key)


def card(spec, key):
    return pick(spec["candidates"], key)


def line(spec, key):
    return pick(spec["lines"], key)


def pin(spec, commercial=False):
    doc = spec["prices"] if commercial else spec
    for key, value in review_pins(spec, commercial=commercial).items():
        doc["sources"][key]["review_sha256"] = value


def docs(spec, folder):
    """Emulate a reviewed local package solely to exercise the complete path."""
    for commercial, owner in [(False, spec), (True, spec["prices"])]:
        rows = claims(spec, commercial)
        for key, item in owner["sources"].items():
            path = folder/(key+".txt")
            contents = "Fictional evidence record "+key
            raw = (contents+"\n"+json.dumps(rows[key], sort_keys=True)).encode("utf8")
            path.write_bytes(raw)
            item.update(basis="documented", filename=path.name, sha256=hashlib.sha256(raw).hexdigest(),
                        excerpt=contents)
        pin(spec, commercial)
    return spec


def cli(*args, data=None):
    done = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", *args], cwd=ROOT,
                          input=data, capture_output=True)
    return done.returncode, json.loads(done.stdout)


class Technical(unittest.TestCase):
    def test_scope_and_no_mutation(self):
        req = batch()
        old = deepcopy(req)
        r = review(req)
        self.assertEqual(req, old)
        self.assertEqual(set(tools()["kinds"]), {c["kind"] for c in req["candidates"]})
        self.assertEqual(r["technical_matches"], [SIMPLE, ECONOMIC])
        self.assertEqual(r["technical_reference"], SIMPLE)
        self.assertEqual(r["status"], "UNVERIFIED")
        self.assertFalse(r["procurement_authorized"] or r["safety_release"] or r["manufacturing_release"])

    def test_cheap_weak_drive_never_priced(self):
        r = review(batch())
        self.assertEqual(r["screens"]["motor"]["D3"]["screening_status"], "PASS")
        bad = r["combinations"][4]
        self.assertEqual(bad["checks"]["motor.input_torque"]["limit"], 0.5)
        self.assertIn("motor.input_torque", bad["failed"])
        self.assertEqual(bad["supply"]["status"], "BLOCKED")
        self.assertNotIn("D3/3", r["order_reviews"])

    def test_cross_interface_rejection(self):
        r = review(batch())
        self.assertIn("motor.shaft", r["combinations"][1]["failed"])
        spec = batch()
        card(spec, "S1")["interfaces"]["grade"] = "other"
        row = review(spec)
        self.assertEqual(row["status"], "FAIL")
        self.assertIn("link.1", row["combinations"][0]["failed"])
        self.assertEqual(row["bom"], [])

    def test_speed_at_ratio(self):
        s = batch()
        card(s, "D1")["ratings"]["speed"]["value"] = 649
        r = review(s)
        self.assertEqual(r["technical_matches"], [ECONOMIC])
        self.assertIn("motor.input_speed", r["combinations"][0]["failed"])

    def test_transmission_peak_is_not_continuous(self):
        s = batch()
        values = card(s, "G1")["ratings"]
        del values["torque"]
        values["peak_torque"] = dict(value=600, unit="N.m")
        values["input_speed_max"] = dict(value=500, unit="rpm")
        r = review(s)["screens"]["head"]["G1"]
        self.assertIn("ratings.torque", r["missing"])
        self.assertIn("input_speed", r["failed"])

    def test_catalog_units_and_ball_life(self):
        r = review(batch())
        fact = r["candidates"]["B1"]["facts"]["dynamic"]
        self.assertEqual((fact["unit"], fact["value"], fact["factor"]), ("N", 2100, 1000))
        expected = (0.9*2100/250)**3*1e6/(60*65)
        self.assertAlmostEqual(r["screens"]["journal"]["B1"]["checks"]["basic_L10"]["actual"], expected)
        self.assertEqual(r["candidates"]["G1"]["facts"]["efficiency"]["value"], 0.8)

    def test_rod_area_and_both_pressures(self):
        r = review(batch())
        for k, sku, pressure, bore, rod in [("index", "A1", 0.55, 32, 12), ("clamp", "H1", 5.5, 25, 12)]:
            c = r["screens"][k][sku]["checks"]
            self.assertAlmostEqual(c["extend"]["actual"], pi*bore**2/4*pressure*0.8)
            self.assertAlmostEqual(c["retract"]["actual"], pi*(bore**2-rod**2)/4*pressure*0.8)

    def test_catalog_force_only_at_stated_pressure(self):
        s = batch()
        values = card(s, "A1")["ratings"]
        del values["rod"]
        values.update(force_extend=dict(value=450, unit="N"), force_retract=dict(value=325, unit="N"),
                      force_pressure=dict(value=5.5, unit="bar"))
        row = review(s)["screens"]["index"]["A1"]
        self.assertEqual(row["screening_status"], "PASS")
        self.assertEqual(row["checks"]["retract"]["actual"], 260)
        values["force_pressure"]["value"] = 6
        self.assertIn("force_pressure", review(s)["screens"]["index"]["A1"]["failed"])

    def test_pressure_missing_field_kept_pending(self):
        s = batch()
        card(s, "H1")["ratings"].pop("pressure_min")
        r = review(s)
        self.assertEqual(r["screening_status"], "UNVERIFIED")
        self.assertIn("ratings.pressure_min", r["screens"]["clamp"]["H1"]["missing"])
        self.assertNotIn("total_minor", r)

    def test_proof_and_engagement(self):
        s = batch()
        checks = review(s)["screens"]["bolts"]["F1"]["checks"]
        self.assertEqual(checks["proof"]["margin"], 4200)
        self.assertEqual(checks["engagement_min"]["margin"], 1)
        line(s, "cover")["duty"]["grip_mm"] = 13.0001
        self.assertEqual(review(s)["status"], "FAIL")

    def test_material_interval_is_lower_open(self):
        s = batch()
        facts = card(s, "S1")["ratings"]
        facts["thickness_above"] = dict(value=8, unit="mm")
        self.assertEqual(review(s)["status"], "FAIL")
        facts["thickness_above"]["value"] = 7.99
        facts["thickness_through"] = dict(value=8, unit="mm")
        self.assertEqual(review(s)["screening_status"], "PASS")

    def test_process_rejected_even_with_open_data(self):
        s = batch("rejected")
        card(s, "M1")["ratings"].pop("depth")
        r = review(s)
        self.assertEqual((r["status"], r["recommended"]), ("FAIL", None))
        self.assertIn("finish/error_max", r["combinations"][0]["failed"])
        self.assertIn("finish/depth", r["combinations"][0]["missing"])

    def test_missing_line_is_unknown(self):
        s = batch()
        line(s, "motor")["choices"] = []
        r = review(s)
        self.assertEqual((r["missing_lines"], r["status"]), (["motor"], "UNVERIFIED"))
        self.assertEqual(r["combinations"], [])

    def test_impossible_line_dominates_unknown_line(self):
        s = batch()
        line(s, "motor")["choices"] = []
        line(s, "stock")["duty"]["stress_MPa"] = 200
        r = review(s)
        self.assertEqual((r["status"], r["failed_lines"]), ("FAIL", ["stock"]))

    def test_gate_priority(self):
        for name in ("manufacturing", "safety"):
            for gate, state in [(None, "UNVERIFIED"), (dict(status="FAIL"), "FAIL"),
                                (dict(status="PASS"), "UNVERIFIED")]:
                with self.subTest(gate=name, status=state):
                    s = batch()
                    s["gates"][name] = gate
                    r = review(s)
                    self.assertEqual(r["status"], state)
                    self.assertNotIn("total_minor", r)
                    self.assertIsNone(r["recommended"])
                    self.assertFalse(r["order_reviews"])


class Course(unittest.TestCase):
    def test_cli_digest_is_price_independent_even_for_extreme_literals(self):
        s = batch()
        s["mode"] = "course"
        s.pop("prices")
        raw = json.dumps(s).encode()
        expected = cli("supply", "review", "-", data=raw)
        self.assertEqual(expected[0], 3)
        huge = b'{"prices":[1e5000,1e-1000,'+b'9'*5000+b'],'+raw[1:]
        self.assertEqual(expected, cli("supply", "review", "-", "--expect-sha256",
                                      hashlib.sha256(huge).hexdigest(), data=huge))

    def test_complete_exclusion(self):
        s = batch()
        s["mode"] = "course"
        r = review(s)
        self.assertEqual(r["recommended"], SIMPLE)
        self.assertEqual(r["alternatives"], [ECONOMIC])
        self.assertEqual(r["rank"], ["complexity", "id"])
        for word in ("price", "EUR", "quote", "Example dealer", "tax_bps", "_minor", "arrival", "freight"):
            self.assertNotIn(word, json.dumps(r))
        s["prices"] = object()
        self.assertEqual(r, review(s))
        self.assertEqual(review_pins(s, commercial=True), {})
        del s["prices"]
        self.assertEqual(r, review(s))

    def test_failed_manufacturing_still_blocks(self):
        s = batch()
        s.update(mode="course", prices=4)
        s["gates"]["manufacturing"]["status"] = "FAIL"
        self.assertIsNone(review(s)["recommended"])

    def test_no_commercial_reads(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            s = docs(batch(), root)
            s["mode"] = "course"
            (root/"offers.txt").unlink()
            s["prices"]["sources"]["offers"]["filename"] = "../invalid"
            r = review(s, package=root)
            self.assertEqual((r["status"], r["recommended"]), ("PASS", SIMPLE))


class Landed(unittest.TestCase):
    def test_delivered_sum_and_date(self):
        r = review(batch())
        self.assertEqual((r["bom_for"], r["total_minor"], r["arrival"]), (ECONOMIC, 67756, "2025-03-23"))
        self.assertEqual(r["pricing_status"], "SIMULATED")
        self.assertEqual(r["simulated_order"], [ECONOMIC, SIMPLE])
        self.assertIsNone(r["recommended"])
        self.assertIn("late", pick(r["order_reviews"]["D1/3"], "LATE")["rejected"])

    def test_line_yield_then_aggregate_sku(self):
        r = review(batch())
        row = pick(r["bom"], "F1")
        self.assertEqual([row[k] for k in ("installed", "spares", "loss", "gross")], [18, 1, 1, 20])
        self.assertEqual(row["lines"], ["bolts", "cover"])
        order = row["order"]
        self.assertEqual([order[k] for k in ("ordered", "unit_minor", "duty_minor", "tax_minor",
                                             "total_minor")], [24, 65, 39, 86, 1800])

    def test_pack_boundary_and_no_overbuy(self):
        for cap in (0, 1, 3):
            s = batch()
            quote(s, "QF1")["max_extra"] = cap
            order = pick(review(s)["bom"], "F1")["order"]
            self.assertEqual((order["ordered"], order["unit_minor"]), (20, 90))
        s = batch()
        quote(s, "QF1").update(minimum=25, pack=6, available=30)
        self.assertEqual(pick(review(s)["bom"], "F1")["order"]["ordered"], 30)

    def test_moq_availability_and_unknown_price(self):
        s = batch()
        quote(s, "QF1").update(minimum=25, pack=6, available=29)
        r = review(s)
        self.assertIn("insufficient_quantity", r["order_reviews"]["F1/20"][0]["rejected"])
        self.assertNotIn("total_minor", r)
        quote(s, "QF1").update(available=100, tiers=[dict(from_qty=40, unit_minor=90)])
        self.assertIn("no_applicable_tier", review(s)["order_reviews"]["F1/20"][0]["missing"])

    def test_no_unquoted_zero(self):
        for key in ("freight_minor", "setup_minor", "duty_bps", "tax_bps", "pack", "tiers",
                    "specification_sha256", "source", "supplier", "lead_days", "valid_until"):
            with self.subTest(key=key):
                s = batch()
                del quote(s, "QB1")[key]
                r = review(s)
                self.assertNotIn("total_minor", r)
                self.assertIn("missing."+key, r["order_reviews"]["B1/6"][0]["missing"])

    def test_invalid_currency_date_and_address(self):
        for key, value, issue in [("currency", "USD", "currency_mismatch"),
                                  ("destination", "Other", "destination_mismatch"),
                                  ("valid_until", "2025-03-11", "outside_validity"),
                                  ("issued", "2025-03-13", "outside_validity"),
                                  ("lead_days", 13, "late")]:
            with self.subTest(key=key):
                s = batch()
                quote(s, "QB1")[key] = value
                r = review(s)
                self.assertIn(issue, r["order_reviews"]["B1/6"][0]["rejected"])
                self.assertNotIn("total_minor", r)

    def test_inclusive_order_and_arrival_dates(self):
        s = batch()
        quote(s, "QB1").update(issued=s["as_of"], valid_until=s["as_of"], lead_days=12)
        r = review(s)
        self.assertEqual(r["arrival"], s["prices"]["need_by"])

    def test_changed_model_requires_new_quote(self):
        s = batch()
        card(s, "B1")["model"] += "-rev"
        r = review(s)
        self.assertIn("specification_mismatch", r["order_reviews"]["B1/6"][0]["rejected"])
        quote(s, "QB1")["specification_sha256"] = specification_sha256(card(s, "B1"))
        self.assertEqual(review(s)["total_minor"], 67756)

    def test_no_prices(self):
        s = batch()
        del s["prices"]
        r = review(s)
        self.assertEqual(r["pricing_status"], "INCOMPLETE")
        self.assertEqual(r["bom_basis"], "technical_reference")
        self.assertIn("B1.no_quote", r["combinations"][0]["supply"]["missing"])
        self.assertIn("prices.currency", r["missing_terms"])

    def test_exhaustive_order_oracle(self):
        rand = Random(45278)
        for _ in range(1200):
            gross = rand.randint(1, 38)
            q = dict(pack=rand.randint(1, 9), minimum=rand.randint(1, 27), max_extra=rand.randint(0, 18),
                     tiers=[dict(from_qty=n, unit_minor=rand.randint(1, 850))
                            for n in sorted(rand.sample(range(1, 45), rand.randint(1, 8)))],
                     available=rand.randint(1, 80), freight_minor=rand.randint(0, 40),
                     setup_minor=rand.randint(0, 80), duty_bps=rand.randint(0, 10000),
                     tax_bps=rand.randint(0, 10000))

            def tax(amount, rate):
                return int((Decimal(amount)*rate/10000).quantize(1, rounding=ROUND_HALF_UP))

            options = []
            first = next(n for n in range(1, 100) if n >= max(gross, q["minimum"]) and n % q["pack"] == 0)
            for n in range(first, min(first+q["max_extra"], q["available"])+1, q["pack"]):
                tier = [t for t in q["tiers"] if t["from_qty"] <= n]
                if tier:
                    subtotal = n*tier[-1]["unit_minor"]
                    before = subtotal+tax(subtotal, q["duty_bps"])+q["freight_minor"]+q["setup_minor"]
                    options.append((before+tax(before, q["tax_bps"]), n))
            actual, best = _best_quantity(q, gross)
            self.assertEqual(actual, first)
            self.assertEqual((best["total_minor"], best["ordered"]) if best else None,
                             min(options, default=None))

class Evidence(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.s = docs(batch(), self.root)

    def check(self):
        return review(self.s, package=self.root)

    def test_complete_records(self):
        r = self.check()
        self.assertEqual((r["status"], r["recommended"], r["pricing_status"]), ("PASS", ECONOMIC, "VERIFIED"))
        self.assertEqual(r["alternatives"], [SIMPLE])
        self.assertTrue(r["all_matches_priced"])
        self.assertFalse(r["source_authenticated"] or r["procurement_authorized"])

    def test_partial_coverage(self):
        quote(self.s, "QD2")["lead_days"] = 20
        pin(self.s, True)
        r = self.check()
        self.assertEqual((r["status"], r["recommended"]), ("PASS", SIMPLE))
        self.assertFalse(r["all_matches_priced"])

    def test_documented_offer_precedes_hypothetical(self):
        p = self.s["prices"]
        p["sources"]["demo"] = batch()["prices"]["sources"]["offers"]
        p["quotes"].append(dict(quote(self.s, "QD2"), id="cheap", source="demo",
                                tiers=[dict(from_qty=1, unit_minor=1)]))
        r = self.check()
        self.assertEqual((r["status"], r["total_minor"]), ("PASS", 67756))

    def test_package_and_missing_file(self):
        self.assertEqual(review(self.s)["status"], "UNVERIFIED")
        (self.root/"offers.txt").unlink()
        r = self.check()
        self.assertIn("file_unavailable", r["commercial_sources"]["offers"]["missing"])
        self.assertNotIn("total_minor", r)

    def test_raw_digest(self):
        path = self.root/"products.txt"
        path.write_bytes(path.read_bytes()+b" ")
        r = self.check()
        self.assertIn("file_mismatch", r["sources"]["products"]["missing"])
        self.assertFalse(r["technical_matches"])

    def test_wrong_excerpt(self):
        self.s["sources"]["products"]["excerpt"] = "unseen"
        pin(self.s)
        self.assertIn("excerpt_mismatch", self.check()["sources"]["products"]["missing"])

    def test_binary_and_separate_text(self):
        source = self.s["sources"]["products"]
        raw = self.root/"product.bin"
        raw.write_bytes(b"\xff\xfd\xc0\x10")
        source.update(filename=raw.name, sha256=hashlib.sha256(raw.read_bytes()).hexdigest())
        pin(self.s)
        self.assertIn("utf8_extract_required", self.check()["sources"]["products"]["missing"])
        text = self.root/"products.txt"
        source.update(extract=text.name, extract_sha256=hashlib.sha256(text.read_bytes()).hexdigest())
        pin(self.s)
        self.assertEqual(self.check()["status"], "PASS")
        text.write_bytes(b"different")
        self.assertIn("extract_unverified", self.check()["sources"]["products"]["missing"])

    def test_revision_scope_and_expiry(self):
        for k, v, reason in [("scope", "different duty", "scope_mismatch"),
                             ("valid_until", "2025-03-11", "outside_validity"),
                             ("accessed", "2025-03-13", "accessed_in_future"),
                             ("page", None, "page"), ("version", None, "version"),
                             ("conditions", None, "conditions")]:
            with self.subTest(key=k):
                s = deepcopy(self.s)
                s["sources"]["products"][k] = v
                pin(s)
                r = review(s, package=self.root)
                self.assertIn(reason, r["sources"]["products"]["missing"])
                self.assertNotIn("total_minor", r)

    def test_reviewer_pin_on_candidate_and_gates(self):
        card(self.s, "D1")["ratings"]["torque"]["value"] = 2
        r = self.check()
        for key in ("products", "brief"):
            self.assertIn("review_mismatch", r["sources"][key]["missing"])
        self.assertNotIn("total_minor", r)

    def test_offer_pin_on_shipping_change(self):
        quote(self.s, "QD2")["freight_minor"] = 0
        r = self.check()
        self.assertIn("review_mismatch", r["commercial_sources"]["offers"]["missing"])
        self.assertNotIn("total_minor", r)

    def test_changed_issuer(self):
        self.s["sources"]["products"]["maker"] = "Wrong issuer"
        pin(self.s)
        r = self.check()
        self.assertIn("sources.products.maker_mismatch", r["screens"]["motor"]["D1"]["missing"])

    def test_local_filename_only(self):
        for name in ("..", "../something", "/tmp/other", "a:b", "con.txt", "aux", "other\\path", "x."):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.s["sources"]["products"]["filename"] = name
                self.check()

    def test_documented_cli_stdin(self):
        data = json.dumps(self.s).encode()
        code, result = cli("supply", "review", "-", "--package", str(self.root), "--expect-sha256",
                           hashlib.sha256(data).hexdigest(), data=data)
        self.assertEqual((code, result["total_minor"], result["status"]), (0, 67756, "PASS"))


class Input(unittest.TestCase):
    def test_invalid_units_and_values(self):
        for name, value in [("unit", "W"), ("value", True), ("value", "24"),
                            ("value", float("inf")), ("value", -1)]:
            with self.subTest(field=name), self.assertRaises(ValueError):
                s = batch()
                card(s, "D1")["ratings"]["voltage"][name] = value
                review(s)

    def test_malformed_fields(self):
        for mutate in [lambda s: s.update(schema=True), lambda s: s.update(mode="other"),
                       lambda s: s.update(extra=2), lambda s: s.update(builds=2.0),
                       lambda s: card(s, "F1").update(complexity=None),
                       lambda s: line(s, "bolts").update(loss_bps=10000),
                       lambda s: line(s, "motor").update(choices=["M1"]),
                       lambda s: line(s, "head").update(choices=["G1", "G1"]),
                       lambda s: card(s, "D3").update(model="Demo-D2"),
                       lambda s: s["links"].clear(), lambda s: s["trains"].clear(),
                       lambda s: s["trains"].append(s["trains"][0]),
                       lambda s: quote(s, "QB1").update(duty_bps=0.5),
                       lambda s: quote(s, "QF1")["tiers"].reverse(),
                       lambda s: quote(s, "QD1").update(issued="2025-03-21"),
                       lambda s: quote(s, "QD2").update(sku="unknown"),
                       lambda s: quote(s, "QD2").update(id="qd1"),
                       lambda s: s["prices"].update(currency="eur")]:
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                s = batch()
                mutate(s)
                review(s)

    def test_combination_cap(self):
        s = batch()
        for i in range(8):
            s["lines"].append(dict(line(s, "motor"), id="motor"+str(i), interfaces=dict(shaft="K8", mount="F48")))
        with self.assertRaisesRegex(ValueError, "2048"):
            review(s)

    def test_normal_cli(self):
        code, data = cli("supply", "tools")
        self.assertEqual((code, data), (0, tools()))
        for name, expected in [("batch", 3), ("rejected", 1)]:
            code, data = cli("supply", "review", str(EXAMPLE/(name+".json")))
            self.assertEqual((code, data["status"]), (expected, review(batch(name))["status"]))

    def test_bad_cli(self):
        for raw in (b'{"mode":"course","mode":"engineering"}', b'{"mode":NaN}', b'[]'):
            code, data = cli("supply", "review", "-", data=raw)
            self.assertEqual((code, data["status"]), (2, "ERROR"))
        code, data = cli("supply", "review", str(EXAMPLE/"batch.json"), "--expect-sha256", "0"*64)
        self.assertEqual((code, data["status"]), (2, "ERROR"))


if __name__ == "__main__":
    unittest.main()

