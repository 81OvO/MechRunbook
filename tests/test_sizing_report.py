"""Checks on the actual report returned for a complete sizing study."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import unittest

from mechrunbook.sizing import select
from mechrunbook.sizing.report import render


class Document(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags, self.scripts = [], []
        self.active = False
        self.feed(html)
        self.close()
        self.payload = json.loads(self.scripts[0])

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag == "script":
            self.active = True
            self.scripts.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False

    def handle_data(self, data):
        if self.active:
            self.scripts[-1] += data


class SizingReportTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "sizing" / "axis.json"
        self.q = json.loads(path.read_bytes())
        self.result = select(self.q)

    def test_full_offline_record(self):
        request, result = deepcopy(self.q), deepcopy(self.result)
        html = render(self.q, self.result)
        self.assertEqual(html, render(request, result))
        self.assertEqual((self.q, self.result), (request, result))
        doc = Document(html)
        self.assertEqual(doc.payload["result"], result)
        self.assertEqual(doc.payload["request"], request)
        self.assertEqual(len(doc.scripts), 2)
        digest = b64encode(sha256(doc.scripts[1].encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{digest}'", html)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("innerHTML", doc.scripts[1])
        self.assertIn("@media print", html)
        self.assertIn("首选组合", html)
        self.assertIn("演示数据", html)
        self.assertIn("梯形", html)
        for tag, attrs in doc.tags:
            self.assertNotIn("src", attrs)
            if "href" in attrs:
                self.assertTrue(attrs["href"].startswith("#"))
        for key in result["combinations"][0]["ids"].values():
            self.assertIn(f"<dd>{key}</dd>", html)

    def test_names_cover_all_phases_fields_checks_and_rejections(self):
        doc = Document(render(self.q, self.result))
        d = doc.payload
        self.assertEqual(set(d["phases"]), {p["name"] for p in self.result["motion"]["phases"]})
        for key in d["parts"]:
            self.assertTrue(set(self.q[key+"s"][0]) - {"id"} <= set(d["fields"]))
        rows = self.result["combinations"]
        for row in rows:
            self.assertEqual(set(d["checks"]), {c["key"] for c in row["checks"]})
            self.assertEqual(set(d["metrics"]), set(row["metrics"]))
        options = [v["value"] for tag, v in doc.tags if tag == "option"]
        self.assertTrue({k for row in rows for k in row["reasons"]} <= set(options))

    def test_infeasible_and_triangle(self):
        self.q["duty"]["mass_kg"] = 1500
        html = render(self.q, select(self.q))
        self.assertIn("无可行组合", html)
        self.assertNotIn("首选组合", html)
        self.assertIn("不推荐任何型号", html)
        self.q["duty"].update(stroke_mm=15, dwell_s=0)
        html = render(self.q, select(self.q))
        self.assertIn("三角形", html)
        self.assertEqual(len(Document(html).payload["result"]["motion"]["phases"]), 4)

    def test_only_one_feasible_tuple(self):
        for part, ident in self.result["combinations"][0]["ids"].items():
            self.q[part+"s"] = [row for row in self.q[part+"s"] if row["id"] == ident]
        html = render(self.q, select(self.q))
        self.assertIn("所有组合均通过", html)
        self.assertNotIn("查看 A / B 对比", html)
        self.assertNotIn("data-reason=", html)

    def test_summary_mismatch_and_nonfinite(self):
        for update in ({"total": 0}, {"feasible_count": 0}, {"status": "FAIL"}, {"combinations": []}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                render(self.q, dict(self.result, **update))
        self.result["combinations"][-1]["metrics"]["motor_rpm"] = float("nan")
        with self.assertRaises(ValueError):
            render(self.q, self.result)

    def test_escape_raw_text_and_markup_if_id_policy_changes(self):
        # Renderer defense in depth. Engine identifiers already have strict syntax.
        marker = '</script><img src="abc">&'
        self.result["combinations"][0]["ids"]["screw"] = marker
        html = render(self.q, self.result)
        self.assertNotIn(marker, html)
        self.assertIn("&lt;/script&gt;&lt;img", html)
        doc = Document(html)
        self.assertEqual(len(doc.scripts), 2)
        self.assertEqual(doc.payload["result"]["combinations"][0]["ids"]["screw"], marker)
        self.assertFalse(any(tag == "img" for tag, attrs in doc.tags))
