"""Independent boundary, provenance and decision tests for radial pairs."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from mechrunbook.verification import bearings, span


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/verification/bearings.json"


def sample():
    return json.loads(DATA.read_bytes())


def one():
    spec = sample()
    spec["mode"] = "course"
    spec["candidates"] = spec["candidates"][:1]
    return spec, spec["candidates"][0]["records"][0]


def quote(key, amount):
    return dict(id=key, basis="documented", source="Synthetic quote fixture "+key,
                currency="CNY", unit_minor=amount, available=2, lead_days=14,
                issued="2025-01-02", valid_until="2025-01-02")


def documented(spec):
    s = spec["span"]
    groups = [s["shaft"]["material"], s["posts"]["material"], s["limits"],
              *s["cases"], spec["requirements"]]
    for c in spec["candidates"]:
        groups.extend(c["records"])
    for row in groups:
        row["basis"] = "documented"


class Bearings(unittest.TestCase):
    def test_two_independent_maxima(self):
        spec = sample()
        r = bearings(spec)
        self.assertEqual(spec, sample())
        self.assertEqual(r["span"], span(spec["span"]))
        self.assertEqual(r["envelope"], dict(radial_N=420, case="offset", side="left",
                                             cycles=10000000, cycles_case="center"))
        self.assertEqual(r["technical_matches"], ["A", "B"])
        self.assertIsNone(r["recommended"])
        self.assertEqual(r["status"], "UNVERIFIED")
        self.assertEqual(r["screening_status"], "PASS")
        a,b,c = r["candidates"]
        self.assertEqual(a["offer"]["failed"], ["missing_quote"])
        self.assertIsNone(a["offer"]["total_minor"])
        self.assertAlmostEqual(a["L10_hours"], (7100/420)**3*1e6/54000)
        self.assertAlmostEqual(b["static_factor"], 3400/420)
        self.assertEqual(c["failed"], ["D_mm"])
        self.assertNotIn("offer", c)
        spec["span"]["cases"][0]["x_mm"] = 280
        self.assertEqual(bearings(spec)["envelope"]["side"], "right")
        self.assertEqual(r["span"]["inputs"]["cases"][0]["x_mm"], 120)

    def test_course_ignores_all_quotes_and_tie_order(self):
        spec = sample()
        spec["mode"] = "course"
        del spec["prices"]
        r = bearings(spec)
        self.assertEqual(r["recommended"], "B")
        self.assertEqual(r["alternatives"], ["A"])
        self.assertEqual(r["status"], "UNVERIFIED")
        for ignored in (object(), None, dict(quotes=[quote("A",1),quote("B",10**9)])):
            spec["prices"] = ignored
            self.assertEqual(bearings(spec), r)
        self.assertNotRegex(json.dumps(r), "quote|price|currency|minor|offer|lead_days|cost")
        spec["candidates"][0]["complexity"] = 1
        spec["candidates"].reverse()
        documented(spec)
        r = bearings(spec)
        self.assertEqual(r["ties"], ["A", "B"])
        self.assertEqual(r["recommended"], "A")
        self.assertEqual(r["status"], "PASS")
        self.assertFalse(r["engineering_release"])

    def test_engineering_qualification_and_ties(self):
        spec = sample()
        documented(spec)
        spec["prices"]["quotes"] = [quote("A",20), quote("B",30), quote("C",1)]
        r = bearings(spec)
        self.assertEqual(r["recommended"], "A")
        self.assertEqual(r["alternatives"], ["B"])
        self.assertEqual(r["status"], "PASS")
        self.assertFalse(r["engineering_release"])
        self.assertEqual(r["candidates"][0]["offer"]["total_minor"], 40)
        self.assertNotIn("offer", r["candidates"][2])
        spec["prices"]["quotes"][1]["unit_minor"] = 20
        spec["candidates"].reverse()
        self.assertEqual(bearings(spec)["ties"], ["A","B"])
        spec["prices"]["quotes"][0]["available"] = 1
        self.assertEqual(bearings(spec)["recommended"], "B")
        del spec["prices"]
        self.assertIsNone(bearings(spec)["recommended"])

    def test_quote_ineligible(self):
        for name, value, reason in (
                ("basis","assumed","documented"), ("currency","USD","currency"),
                ("available",1,"quantity"), ("lead_days",15,"lead_days"),
                ("valid_until","2025-01-01","validity"), ("issued","2025-01-03","validity")):
            spec = sample()
            documented(spec)
            q = dict(quote("A",1), issued="2025-01-01", valid_until="2025-01-03")
            q[name] = value
            spec["prices"]["quotes"] = [q]
            r = bearings(spec)
            self.assertEqual(r["candidates"][0]["offer"]["failed"], [reason])
            self.assertIsNone(r["recommended"])
            self.assertEqual(r["technical_matches"], ["A","B"])
            self.assertEqual(r["status"], "UNVERIFIED")

    def test_each_hard_limit(self):
        for key, value, reason in (
                ("d_mm",23,"d_mm"), ("D_mm",51,"D_mm"), ("B_mm",13,"B_mm"),
                ("da_min_mm",29.1,"da_min_mm"), ("da_max_mm",28.9,"da_max_mm"),
                ("Da_max_mm",44.9,"Da_max_mm"), ("ra_max_mm",.9,"ra_max_mm"),
                ("grease_rpm",899,"grease_rpm"), ("C_N",900,"L10_cycles"),
                ("C0_N",839.99,"static_factor"), ("clearance","C3","clearance"),
                ("protection","open","protection")):
            spec,record = one()
            record[key] = value
            r = bearings(spec)
            self.assertEqual(r["status"],"FAIL",key)
            self.assertEqual(r["candidates"][0]["failed"],[reason],key)
            self.assertIsNone(r["recommended"])

    def test_inclusive_decimal_limits(self):
        spec,record = one()
        spec["span"]["cases"] = spec["span"]["cases"][:1]
        spec["span"]["cases"][0].update(force_N=600.1, cycles=8000000)
        record.update(C_N=840.14, C0_N=840.14, grease_rpm=900,
                      da_min_mm=29, da_max_mm=29, Da_max_mm=45, ra_max_mm=1)
        r = bearings(spec)
        self.assertEqual(r["envelope"]["radial_N"],420.07)
        self.assertEqual(r["candidates"][0]["L10_cycles"],8000000)
        self.assertEqual(r["recommended"],"A")
        spec["span"]["cases"][0]["cycles"] += 1
        self.assertEqual(bearings(spec)["status"],"FAIL")

    def test_short_duty_does_not_bypass_heavy_load_limits(self):
        spec, record = one()
        documented(spec)
        spec["span"]["cases"] = spec["span"]["cases"][:1]
        spec["span"]["cases"][0].update(force_N=600.1, cycles=100000)
        spec["requirements"]["static_factor"] = 1
        record.update(C_N=840.14, C0_N=420.07)
        boundary = bearings(spec)
        self.assertEqual(boundary["status"], "PASS")
        self.assertEqual(boundary["candidates"][0]["domain_issues"], [])
        self.assertEqual(boundary["candidates"][0]["L10_cycles"], 8000000)
        for dynamic, static, issues, status in (
                (840.139, 420.07, ["P_exceeds_half_C"], "UNVERIFIED"),
                (840.14, 420.069, ["P_exceeds_C0"], "FAIL"),
                (840.139, 420.069, ["P_exceeds_half_C", "P_exceeds_C0"], "FAIL")):
            record.update(C_N=dynamic, C0_N=static)
            result = bearings(spec)
            c = result["candidates"][0]
            self.assertEqual(c["domain_issues"], issues)
            self.assertIsNone(c["L10_cycles"])
            self.assertIsNone(c["L10_hours"])
            self.assertIsNone(c["checks"]["L10_cycles"])
            self.assertEqual(c["failed"], ["static_factor"] if status == "FAIL" else [])
            self.assertEqual(result["status"], status)
            self.assertIsNone(result["recommended"])
        record.update(C0_N=420.07, clearance="C3")
        self.assertEqual(bearings(spec)["status"], "FAIL")
        record.update(C_N=840.14, clearance="CN", C0_N=None)
        self.assertIsNone(bearings(spec)["candidates"][0]["L10_cycles"])

    def test_independent_records_and_conflict(self):
        spec,record = one()
        more = deepcopy(record)
        more["locator"] = "Second sheet"
        del record["C_N"]
        del more["C0_N"]
        spec["candidates"][0]["records"].append(more)
        r = bearings(spec)
        self.assertEqual(r["recommended"],"A")
        self.assertEqual(r["candidates"][0]["sources"]["C_N"],[1])
        self.assertEqual(r["candidates"][0]["sources"]["d_mm"],[0,1])
        record["C_N"] = 1000
        r = bearings(spec)
        self.assertIsNone(r["recommended"])
        self.assertEqual(r["status"],"UNVERIFIED")
        self.assertEqual(r["candidates"][0]["conflicts"],["C_N"])
        self.assertIsNone(r["candidates"][0]["checks"]["L10_cycles"])
        self.assertNotIn("C_N",r["candidates"][0]["parameters"])

    def test_missing_data_and_independent_rejection(self):
        spec,record = one()
        record["C_N"] = None
        del record["Da_max_mm"]
        r = bearings(spec)
        self.assertEqual(r["status"],"UNVERIFIED")
        self.assertEqual(set(r["candidates"][0]["missing"]),{"Da_max_mm","C_N"})
        self.assertIsNone(r["recommended"])
        record["protection"] = "open"
        self.assertEqual(bearings(spec)["status"],"FAIL")
        del record["locator"]
        r = bearings(spec)
        self.assertEqual(r["status"],"UNVERIFIED")
        self.assertIsNone(r["candidates"][0]["checks"]["protection"])
        self.assertIn("records[0].locator",r["candidates"][0]["missing"])

    def test_upstream_veto_and_assumptions(self):
        spec,record = one()
        documented(spec)
        record["basis"] = "assumed"
        self.assertEqual(bearings(spec)["status"],"UNVERIFIED")
        spec["span"]["shaft"]["material"]["tested_cycles"] = 1
        self.assertIsNone(bearings(spec)["recommended"])
        self.assertEqual(bearings(spec)["screening_status"],"UNVERIFIED")
        spec["span"]["limits"]["deflection_mm"] = .1
        r = bearings(spec)
        self.assertEqual(r["status"],"FAIL")
        self.assertIsNone(r["recommended"])

    def test_invalid_inputs(self):
        for k,v in (("url","http://example.invalid"), ("url","https://user@server/"),
                    ("accessed","2025-01-03"), ("accessed","2025-02-29"), ("units","mm,kN,rpm"),
                    ("basis","guess"), ("locator"," "), ("d_mm",True), ("C_N",float("nan")),
                    ("C0_N",float("inf")), ("grease_rpm",0), ("C_kN",3)):
            spec,record = one()
            record[k] = v
            with self.assertRaises(ValueError, msg=k):
                bearings(spec)
        for k,v in (("id","a"), ("designation","SAMPLE  A")):
            spec = sample()
            spec["candidates"][1][k] = v
            with self.assertRaises(ValueError):
                bearings(spec)
        for qs in ([quote("A",0)], [quote("A",True)], [quote("A",10)]*2, [quote("X",10)]):
            spec = sample()
            spec["prices"]["quotes"] = qs
            with self.assertRaises(ValueError):
                bearings(spec)

    def test_cli_both_entrypoints(self):
        for entry in (["mechrunbook","verification"],["mechrunbook.verification"]):
            spec = sample()
            spec["mode"] = "course"
            spec["prices"] = dict(hidden=1)
            for code in (3,0,1,2):
                if code == 0:
                    documented(spec)
                elif code == 1:
                    spec["requirements"]["rpm"] = 9000
                elif code == 2:
                    spec["requirements"]["rpm"] = False
                raw = json.dumps(spec).replace('"hidden": 1','"hidden": 1e900').encode()
                run = subprocess.run([sys.executable,"-B","-S","-m",*entry,"bearings","-"],
                                     input=raw,cwd=ROOT,capture_output=True)
                self.assertEqual(run.returncode,code,run.stderr)
                r = json.loads(run.stdout)
                self.assertNotIn("hidden",str(r))
                if code != 2:
                    self.assertEqual({k:r[k] for k in bearings(spec)},bearings(spec))
