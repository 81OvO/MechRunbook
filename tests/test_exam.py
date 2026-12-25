"""Opaque IDs and fabricated marks only. No study material is loaded."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest

from mechrunbook.exam import audit, tools


EXAMPLE = Path(__file__).resolve().parents[1]/"examples/exam/record.json"


def read():
    return json.loads(EXAMPLE.read_bytes())


def digest(obj):
    body = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


def pin(q):
    q["freeze_sha256"] = digest(q["freeze"])
    q["draw_sha256"] = digest(dict(freeze_sha256=q["freeze_sha256"], draw=q["draw"]))
    q["ledger_sha256"] = digest(dict(schema=1, draw_sha256=q["draw_sha256"],
                                     records=q["records"], close=q["close"]))
    return q


class Exam(unittest.TestCase):
    def test_synthetic_ledger_is_not_external_evidence(self):
        q = read()
        prior = deepcopy(q)
        result = audit(q, expect_sha256=q["ledger_sha256"])
        self.assertEqual(q, prior)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["rule_status"], "PASS")
        self.assertFalse(tools()["engineering_release"])
        self.assertFalse(result["files_checked"])
        self.assertIsNone(result["confirmed_external_successes"])
        self.assertEqual(result["cohorts"]["external_new"]["selected"], 0)
        self.assertEqual(result["totals"], dict(selected=3, unanswered=1, points=134, possible=300,
            attempts=3, failed_attempts=1, first_passes=1, recovered=1,
            physical={"PASS":0, "FAIL":0, "UNVERIFIED":3}, reported_successes=0))
        self.assertEqual([a["reported_points"] for a in result["cases"][0]["attempts"]], [40, 84])
        self.assertEqual(result["cases"][0]["points"], 40)
        self.assertEqual(result["cases"][2]["points"], 0)

    def test_cohorts_and_physical_evidence_are_separate(self):
        q = read()
        a, b, c = q["draw"]["selected"]
        a.update(source="public_history", created_at="1999-12-31T00:00:00Z")
        b.update(source="external_new", human=True, unfamiliar=True, real=True, difficult=True)
        c.update(source="agent_proxy")
        row = q["records"]["D02"][0]
        result = audit(pin(q))
        self.assertEqual(result["rule_status"], "PASS")
        self.assertEqual(result["reported_external_successes"], 0)
        self.assertEqual(result["cohorts"]["public_history"]["failed_attempts"], 1)
        self.assertEqual(result["cohorts"]["agent_proxy"]["unanswered"], 1)
        self.assertEqual(result["cohorts"]["external_new"]["first_passes"], 1)
        row["physical"] = "PASS"
        self.assertEqual(audit(pin(q))["rule_status"], "FAIL")
        row["evidence"]["physical"] = digest(1001)
        result = audit(pin(q))
        self.assertEqual(result["reported_external_successes"], 1)
        self.assertIsNone(result["confirmed_external_successes"])
        self.assertEqual(result["status"], "UNVERIFIED")
        b.update(source="public_history", created_at="1999-01-01T00:00:00Z")
        self.assertEqual(audit(pin(q))["reported_external_successes"], 0)
        row["physical"] = "FAIL"
        result = audit(pin(q))
        self.assertEqual(result["totals"]["reported_successes"], 0)
        self.assertEqual(result["totals"]["failed_attempts"], 2)

    def test_invalid_origin_or_overlapping_roles(self):
        for name in ("human", "unfamiliar", "real", "difficult", "author"):
            q = read()
            row = q["draw"]["selected"][0]
            row.update(source="external_new", human=True, unfamiliar=True, real=True, difficult=True)
            row[name] = "r-01" if name == "author" else False
            self.assertIn("INELIGIBLE_EXTERNAL", audit(pin(q))["issues"])
        q = read()
        q["draw"]["by"] = "r_01"
        q["draw"]["selected"][0].update(source="agent_proxy", human=True)
        q["records"]["D01"][0]["reviewer"] = "r-01"
        result = audit(pin(q))
        self.assertIn("RUNNER_DREW", result["issues"])
        self.assertIn("PROXY_HUMAN", result["issues"])
        self.assertIn("SELF_REVIEW", result["cases"][0]["attempts"][0]["issues"])

    def test_alias_or_digest_reuse_including_prior_draw(self):
        for alias, code in (("x-00", "SEEN_BEFORE"), ("d_01", "DUPLICATE_SAMPLE")):
            q = read()
            q["draw"]["selected"][2]["aliases"] = [alias]
            self.assertIn(code, audit(pin(q))["issues"])
        q = read()
        a, b, c = q["draw"]["selected"]
        c["brief_sha256"] = a["brief_sha256"]
        b["brief_sha256"] = q["freeze"]["prior"][0]["brief_sha256"]
        b["source_sha256"] = a["source_sha256"]
        result = audit(pin(q))
        self.assertTrue({"SEEN_BEFORE", "DUPLICATE_SAMPLE", "REUSED_SOURCE_RECORD"} <= set(result["issues"]))

    def test_chronology_includes_offsets_retries_and_close(self):
        q = read()
        q["draw"]["selected"][0]["created_at"] = "2000-01-01T01:00:01+01:00"
        q["records"]["D01"][1]["started_at"] = "2000-01-01T01:00:09+01:00"
        q["close"]["at"] = q["draw"]["at"]
        result = audit(pin(q))
        self.assertIn("CLOSE_ORDER", result["issues"])
        self.assertIn("SOURCE_ORDER", result["issues"])
        self.assertIn("ATTEMPT_ORDER", result["cases"][0]["attempts"][1]["issues"])
        q["draw"]["at"] = "2000-01-01T00:00:07"
        with self.assertRaises(ValueError):
            audit(pin(q))

    def test_each_binding_is_checked_even_on_a_failed_attempt(self):
        for name in read()["freeze"]["bindings"]:
            q = read()
            q["records"]["D01"][0]["bindings"][name] = "1.2.3" if name == "version" else digest(177)
            result = audit(pin(q))
            self.assertEqual(result["status"], "FAIL")
            self.assertEqual(result["totals"]["first_passes"], 0)
            self.assertEqual(result["totals"]["points"], 0)
            self.assertIn("CHANGED_"+name.split("_")[0].upper(), result["cases"][0]["attempts"][0]["issues"])
        q = read()
        q["close"]["bindings"]["scripts_sha256"] = digest(178)
        self.assertIn("CHANGED_AT_CLOSE", audit(pin(q))["issues"])

    def test_independent_pin_detects_rewritten_history(self):
        q = read()
        prior = q["ledger_sha256"]
        q["records"]["D01"].pop(0)
        self.assertIn("LEDGER_PIN", audit(q)["issues"])
        self.assertIn("ATTEMPT_SEQUENCE", audit(pin(q))["cases"][0]["attempts"][0]["issues"])
        q["records"]["D01"][0]["n"] = 1
        self.assertIn("INDEPENDENT_PIN", audit(pin(q), expect_sha256=prior)["issues"])
        q["freeze"]["pass_points"] = 30
        self.assertTrue({"FREEZE_PIN", "DRAW_PIN", "LEDGER_PIN"} <= set(audit(q)["issues"]))

    def test_independent_pins_precede_the_ledger(self):
        q = read()
        fp, dp = q["freeze_sha256"], q["draw_sha256"]
        q["draw"]["selected"].reverse()
        result = audit(pin(q), expect_freeze_sha256=fp, expect_draw_sha256=dp)
        self.assertEqual(result["issues"], ["INDEPENDENT_DRAW_PIN"])
        q["freeze"]["pass_points"] -= 1
        result = audit(pin(q), expect_freeze_sha256=fp, expect_draw_sha256=dp)
        self.assertEqual(result["issues"], ["INDEPENDENT_DRAW_PIN", "INDEPENDENT_FREEZE_PIN"])
        self.assertEqual(result["totals"]["points"], 0)

    def test_selected_denominator_and_extra_record(self):
        q = read()
        q["records"].clear()
        result = audit(pin(q))
        self.assertEqual(result["totals"]["unanswered"], 3)
        self.assertEqual(result["totals"]["possible"], 300)
        self.assertEqual(result["totals"]["points"], 0)
        self.assertEqual(result["rule_status"], "PASS")
        q["records"]["D09"] = []
        q["draw"]["selected"].pop()
        self.assertTrue({"DRAW_SIZE", "EXTRA_RECORD"} <= set(audit(pin(q))["issues"]))

    def test_missing_or_reused_evidence_denies_credit(self):
        q = read()
        a, b = q["records"]["D01"]
        b["evidence"]["submission"] = a["evidence"]["submission"]
        del q["records"]["D02"][0]["evidence"]
        result = audit(pin(q))
        self.assertIn("REUSED_EVIDENCE", result["cases"][0]["attempts"][1]["issues"])
        self.assertIn("MISSING_EVIDENCE", result["cases"][1]["attempts"][0]["issues"])
        self.assertEqual(result["totals"]["first_passes"], 0)
        del q["draw"]["selected"][2]["source_sha256"]
        self.assertIn("SOURCE_EVIDENCE", audit(pin(q))["issues"])

    def test_bounded_complete_integer_marks_and_strict_schema(self):
        for marks in ({}, {"C01": True, "C02": 12}, {"C01": 61, "C02": 9}, {"C01": 1, "C02": -1}):
            q = read()
            q["records"]["D01"][0]["points"] = marks
            with self.assertRaises(ValueError):
                audit(pin(q))
        for key, value in (("schema", True), ("ledger_sha256", "bad"), ("unknown", 0)):
            with self.assertRaises(ValueError):
                audit(dict(read(), **{key:value}))
