"""Independent examples for the six-slot conveyor catalog."""
from copy import deepcopy
import json
from math import pi
from pathlib import Path
import unittest

from mechrunbook.catalog import review, tools


CELL = Path(__file__).resolve().parents[1]/"examples/catalog/cell.json"


def data():
    return json.loads(CELL.read_bytes())


def card(req, key):
    return next(p for p in req["parts"] if p["id"] == key)


def project():
    """Fictional complete records, used only to test gate logic."""
    req = data()
    req.update(mode="engineering", basis="documented")
    req["sources"]["demo"]["basis"] = "documented"
    req["gates"] = {g:dict(status="PASS", source="illustrative gate") for g in req["gates"]}
    req["prices"] = dict(currency="EUR", max_lead_days=10,
                         quotes=[dict(id=p["id"], basis="documented", source="synthetic test record",
                                      currency="EUR", unit_minor=6 if p["id"] == "C2" else 8,
                                      available=4, lead_days=10, issued="2024-12-30", valid_until="2025-01-01")
                                 for p in req["parts"]])
    return req


class Catalog(unittest.TestCase):
    def test_course_simplest_match_keeps_all_alternatives(self):
        req = data()
        original = deepcopy(req)
        result = review(req)
        self.assertEqual(req, original)
        self.assertEqual(set(tools()["kinds"]), {p["kind"] for p in req["parts"]})
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["screening_status"], "PASS")
        self.assertEqual(result["recommended"], "A+B+C+D+E+F")
        self.assertEqual(result["alternatives"], ["A+B+C2+D+E+F"])
        self.assertEqual([x["qty"] for x in result["bom"]], [1,1,2,1,1,4])
        self.assertEqual(result["bom"][3]["rail"], "Demo rail 260")
        req["prices"] = object()
        self.assertEqual(review(req), result)
        req["duty"]["bearing"]["protection"] = ["sealed"]
        result = review(req)
        self.assertEqual(result["bom"][2]["id"], "C2")
        self.assertEqual(result["combinations"][0]["failed"], ["bearing.protection"])

    def test_independent_numbers_and_unit_conversion(self):
        result = review(data())
        by_id = {p["id"]:p for p in result["candidates"]}
        self.assertEqual(by_id["D"]["converted"]["roll"]["value"], 120)
        self.assertEqual(by_id["E"]["converted"]["pressure_max"]["value"], .8)
        self.assertEqual(by_id["A"]["converted"]["power"]["value"], 100)
        combo = result["combinations"][0]
        m, c = combo["metrics"], combo["checks"]
        self.assertEqual(m["drive"]["torque_Nm"], 6)
        self.assertAlmostEqual(m["drive"]["motor_power_W"], pi*70*6/(30*.8))
        self.assertAlmostEqual(m["bearing"]["L10_h"], 1e6*(7200/500)**3/4200)
        self.assertAlmostEqual(m["guide"]["L10_km"], 50*(4800/312.5)**3)
        self.assertEqual(m["guide"]["required_km"], 162)
        self.assertEqual(m["guide"]["rail_required_mm"], 193)
        self.assertEqual(m["cylinder"]["kinetic_J"], .125)
        self.assertAlmostEqual(m["cylinder"]["retract_available_N"], 48*pi)
        self.assertEqual(m["fastener"]["engagement_min_mm"], 9.7)
        self.assertEqual(m["fastener"]["engagement_max_mm"], 10.3)
        self.assertEqual(c["fastener.slip"]["limit"], 1200)
        self.assertEqual(c["drive.torque"]["margin"], 2)

    def test_failure_does_not_disappear_with_unknown_rating(self):
        req = data()
        req["duty"]["drive"]["tangential_N"] = 1000
        del card(req, "B")["ratings"]["output_speed"]
        result = review(req)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["bom"], [])
        for row in result["combinations"]:
            self.assertIn("drive.torque", row["failed"])
            self.assertIn("B.ratings.output_speed", row["pending"])
            self.assertIsNone(row["metrics"]["bearing"]["L10_h"])

    def test_damage_and_interface_cases(self):
        for section, field, value, check in (
            ("drive", "radial_N", 161, "drive.radial"),
            ("drive", "frequency_Hz", 60, "drive.frequency"),
            ("drive", "speed_max_rpm", 69, "drive.speed_max"),
            ("drive", "efficiency", .3, "drive.power"),
            ("bearing", "fillet_mm", .81, "bearing.fillet_max"),
            ("bearing", "radial_N", 4000, "bearing.static"),
            ("bearing", "life_h", 1e6, "bearing.life"),
            ("guide", "height_mm", 30, "guide.height"),
            ("guide", "yaw_Nm", 45, "guide.yaw"),
            ("guide", "rail_length_mm", 192, "guide.travel"),
            ("guide", "cycles", 2_000_000_000, "guide.life"),
            ("cylinder", "mount_pitch_mm", 49, "cylinder.mount_pitch"),
            ("cylinder", "retract_N", 151, "cylinder.retract"),
            ("cylinder", "pressure_MPa", .81, "cylinder.pressure_max"),
            ("cylinder", "mass_kg", 10, "cylinder.energy"),
            ("fastener", "grip_mm", 6.8, "fastener.engagement_min"),
            ("fastener", "tension_N", 9000, "fastener.clamp"),
            ("fastener", "shear_N", 1201, "fastener.slip"),
            ("fastener", "qty", 5, "fastener.holes"),
            ("fastener", "preload_N", 7000, "fastener.tensile")):
            req = data()
            req["duty"][section][field] = value
            with self.subTest(check=check):
                result = review(req)
                self.assertEqual(result["status"], "FAIL")
                self.assertIn(check, result["combinations"][0]["failed"])

    def test_unknown_and_incompatible_pairings(self):
        req = data()
        card(req, "B")["interfaces"]["motor"] = "Different motor"
        card(req, "D")["interfaces"]["thread"] = "M10"
        combo = review(req)["combinations"][0]
        self.assertEqual(combo["failed"], ["drive.pair", "fastener.guide"])
        req = data()
        card(req, "B")["interfaces"]["speed_basis"] = "synchronous"
        self.assertEqual(review(req)["screening_status"], "UNVERIFIED")
        req["parts"] = [p for p in req["parts"] if p["kind"] != "guide"]
        self.assertEqual(review(req)["missing_kinds"], ["guide"])

    def test_signed_limits_and_extra_envelopes(self):
        req = data()
        req["duty"]["fastener"].update(engagement_min_mm=9.7, engagement_max_mm=10.3)
        self.assertEqual(review(req)["screening_status"], "PASS")
        req["duty"]["fastener"]["length_tolerance_mm"] = .201
        row = review(req)["combinations"][0]
        self.assertEqual(row["failed"], ["fastener.engagement_min", "fastener.engagement_max"])
        req = data()
        req["duty"]["guide"]["block_length_max_mm"] = 69
        req["duty"]["cylinder"]["stroke_max_mm"] = 79
        self.assertEqual(set(review(req)["combinations"][0]["failed"]),
                         {"guide.block_envelope", "cylinder.stroke_envelope"})

    def test_source_overrides_are_traced_and_missing_locator_blocks(self):
        req = data()
        req["sources"]["other"] = dict(req["sources"]["demo"])
        card(req, "D")["ratings"]["life_base"]["source"] = "other"
        result = review(req)
        guide = next(p for p in result["candidates"] if p["kind"] == "guide")
        self.assertEqual(guide["converted"]["life_base"]["source"], "other")
        del req["sources"]["other"]["locator"]
        result = review(req)
        self.assertIn("D.sources.other.locator", result["combinations"][0]["pending"])
        self.assertEqual(result["screening_status"], "UNVERIFIED")
        del req["sources"]["other"]
        self.assertEqual(review(req)["technical_matches"], [])

    def test_incompatible_units_and_invalid_inputs(self):
        for bad in (True, 0, -2, "15", float("nan"), float("inf")):
            req = data()
            card(req,"E")["ratings"]["rod"]["value"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                review(req)
        req = data()
        card(req, "C")["ratings"]["static"]["unit"] = "W"
        with self.assertRaisesRegex(ValueError, "incompatible unit"):
            review(req)
        req = data()
        req["sources"]["demo"]["accessed"] = "2025-01-02"
        with self.assertRaisesRegex(ValueError, "after as_of"):
            review(req)
        req = data()
        card(req, "C")["id"] = "a"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            review(req)
        req = data()
        req["parts"][0]["model"] = "Demo E"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            review(req)

    def test_sourced_cylinder_force_caps_geometry(self):
        req = data()
        card(req, "E")["ratings"].update(force_pressure=dict(value=5, unit="bar"),
                                        force_extend=dict(value=160, unit="N"),
                                        force_retract=dict(value=180, unit="N"))
        row = review(req)["combinations"][0]
        self.assertEqual(row["metrics"]["cylinder"]["extend_available_N"], 96)
        self.assertEqual(row["failed"], ["cylinder.extend"])

    def test_complete_gate_and_full_eligible_bom_required_to_price(self):
        req = project()
        result = review(req)
        self.assertFalse(result["procurement_authorized"])
        self.assertFalse(result["engineering_release"])
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["recommended"], "A+B+C2+D+E+F")
        self.assertEqual(result["combinations"][1]["total_minor"], 76)
        self.assertEqual(result["bom"][2]["id"], "C2")
        for field, value in (("available", 3), ("lead_days", 11), ("issued", "2025-01-02"),
                             ("basis", "assumed"), ("currency", "USD")):
            bad = deepcopy(req)
            quote = bad["prices"]["quotes"][-1]
            quote[field] = value
            if field == "issued":
                quote["valid_until"] = "2025-01-02"
            with self.subTest(field=field):
                result = review(bad)
                self.assertIsNone(result["recommended"])
                self.assertNotIn("total_minor", result["combinations"][0])
                self.assertEqual(result["status"], "UNVERIFIED")

    def test_no_counting_when_engineering_evidence_is_missing(self):
        for field in ("safety", "manufacturing", "basis", "sources", "prices"):
            req = project()
            if field in req["gates"]:
                req["gates"][field] = None
            elif field == "basis":
                req[field] = "assumed"
            elif field == "sources":
                req["sources"]["demo"]["basis"] = "assumed"
            else:
                del req["prices"]
            with self.subTest(field=field):
                result = review(req)
                self.assertEqual(result["status"], "UNVERIFIED")
                self.assertIsNone(result["recommended"])
                self.assertEqual(result["technical_reference"], "A+B+C+D+E+F")
                self.assertTrue(all("total_minor" not in row for row in result["combinations"]))
        req = project()
        req["gates"]["safety"]["status"] = "FAIL"
        result = review(req)
        self.assertEqual(result["status"], "FAIL")
        self.assertIsNone(result["recommended"])
