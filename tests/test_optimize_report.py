"""Exercise both report modes using actual solves. No browser or extra packages needed."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import unittest

from mechrunbook.optimize import solve
from mechrunbook.optimize.report import render


class Document(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.ids = set()
        self.tags = []
        self.blocks = []
        self.policy = ""
        self.capturing = False
        self.feed(markup)
        self.close()

    def handle_starttag(self, name, attrs):
        attrs = dict(attrs)
        self.tags.append((name, attrs))
        if "id" in attrs:
            if attrs["id"] in self.ids:
                raise ValueError("duplicate element ID")
            self.ids.add(attrs["id"])
        if name in ("script", "style"):
            self.blocks.append("")
            self.capturing = True
        if attrs.get("http-equiv") == "Content-Security-Policy":
            self.policy = attrs["content"]

    def handle_endtag(self, name):
        if name in ("script", "style"):
            self.capturing = False

    def handle_data(self, text):
        if self.capturing:
            self.blocks[-1] += text


def example(mode):
    path = Path(__file__).resolve().parents[1] / "examples" / "optimize" / (mode + ".json")
    return json.loads(path.read_bytes())


class OptimizeReportTests(unittest.TestCase):
    def test_offline_and_deterministic(self):
        for mode in ("course", "engineering"):
            with self.subTest(mode=mode):
                spec = example(mode)
                result = solve(spec)
                original = deepcopy((spec, result))
                html = render(spec, result)
                self.assertEqual((spec, result), original)
                self.assertEqual(html, render(dict(reversed(list(spec.items()))), result))
                doc = Document(html)
                style, payload, script = doc.blocks
                self.assertEqual(json.loads(payload), {"request": spec, "result": result})
                self.assertIn("default-src 'none'", doc.policy)
                for kind, block in (("style", style), ("script", script)):
                    digest = b64encode(sha256(block.encode()).digest()).decode()
                    self.assertIn(f"{kind}-src 'sha256-{digest}'", doc.policy)
                for tag, attrs in doc.tags:
                    self.assertFalse("src" in attrs or "href" in attrs or tag in ("iframe", "img"))
                    self.assertFalse(any(key.startswith("on") for key in attrs))
                self.assertNotRegex(script, r"innerHTML|outerHTML|document\.write|eval\(|fetch\(")
                self.assertIn("@media print", style)
                self.assertIn("@media(max-width", style)
                self.assertTrue({"plot", "selection", "shape", "checks", "rows", "status", "type",
                                 "reason", "query", "sort", "lang", "prev", "next", "alternate",
                                 "restore", "delta", "reset"} <= doc.ids)
                self.assertIn("<h2>" + result["recommended"] + "</h2>", html)
                self.assertEqual(288, len(json.loads(payload)["result"]["candidates"]))
                if mode == "engineering":
                    self.assertIn("¥5.86", html)
                    self.assertIn("illustrative", payload)
                else:
                    self.assertNotRegex(html, r"(?i)price|cost|CNY|fen_|单价|成本|¥")
                    self.assertIn("工序", html)

    def test_course_ignores_untrusted_price_block(self):
        spec = example("course")
        html = render(spec, solve(spec))
        for value in (None, -1, {"source": "</script>"}, example("engineering")["prices"]):
            spec["prices"] = value
            self.assertEqual(html, render(spec, solve(spec)))

    def test_infeasible_can_still_be_explored(self):
        spec = example("course")
        spec["limits"]["max_mass_kg"] = 1e-6
        result = solve(spec)
        html = render(spec, result)
        self.assertIn("无可行方案", html)
        self.assertNotIn("推荐项经", html)
        doc = Document(html)
        data = json.loads(doc.blocks[1])["result"]
        self.assertIsNone(data["recommended"])
        self.assertEqual([], data["pareto"])
        self.assertTrue(all("max_mass_kg" in row["reasons"] for row in data["candidates"]))

    def test_raw_text_safe_if_future_sources_allow_markup(self):
        spec = example("engineering")
        result = solve(spec)
        spec["prices"]["source"] = '</script><img src="x" onerror="alert(1)">&'
        spec["force_y_N"] = spec["prices"]["source"]
        html = render(spec, result)
        doc = Document(html)
        self.assertNotIn("<img", html)
        self.assertIn("&lt;img", html)
        self.assertEqual(json.loads(doc.blocks[1])["request"], spec)

    def test_reject_inconsistent_or_non_finite_result(self):
        spec = example("course")
        result = solve(spec)
        for override in ({"total": 4}, {"status": "FAIL"}, {"pareto": []}, {"recommended": None},
                         {"recheck": None}, {"mode": "engineering"}, {"candidates": []}):
            with self.subTest(fields=list(override)), self.assertRaises(ValueError):
                render(spec, dict(result, **override))
        result["candidates"][-1]["metrics"]["mass_kg"] = float("inf")
        with self.assertRaises(ValueError):
            render(spec, result)

    def test_only_one_feasible_option(self):
        spec = example("course")
        spec["grid"] = {"widths_mm": [12], "heights_mm": [16], "walls_mm": [1]}
        result = solve(spec)
        self.assertEqual(result["feasible_count"], 1)
        self.assertIn("<h2>S-12x16</h2>", render(spec, result))


if __name__ == "__main__":
    unittest.main()
