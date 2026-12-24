"""Read the actual review, including failed branches and course-mode isolation."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import unittest

from mechrunbook.agent import plan
from mechrunbook.agent.report import render


def example(name):
    path = Path(__file__).resolve().parents[1] / "examples" / "agent" / (name + ".json")
    return json.loads(path.read_bytes())


def review(request):
    spec, result, _, _ = plan(request)
    return render(spec, result)


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.refs = set()
        self.anchors = set()
        self.active = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            self.anchors.add("#" + values["id"])
        if "href" in values:
            self.refs.add(values["href"])
        if tag in ("script", "iframe", "object", "embed", "link", "img") or any(
                k.startswith("on") or k == "src" for k in values):
            self.active.append(tag)


class AgentReport(unittest.TestCase):
    def test_offline_navigation_and_stable_markup(self):
        for name in ("engineering", "course", "repair", "missing", "impossible", "budget"):
            with self.subTest(name=name):
                spec, result, studies, drawing = plan(example(name))
                snapshot = deepcopy((spec, result))
                html = render(spec, result)
                self.assertEqual(snapshot, (spec, result))
                self.assertEqual(render(dict(reversed(list(spec.items()))), result), html)
                self.assertIn("default-src 'none'", html)
                css = html.split("<style>")[1].split("</style>")[0]
                digest = b64encode(sha256(css.encode()).digest()).decode()
                self.assertIn("sha256-" + digest, html)
                self.assertIn("@media print", css)
                self.assertIn("max-width", css)
                doc = Links(html)
                self.assertFalse(doc.active)
                expected = {"input.json", "results.json", "trace.jsonl", "manifest.json"}
                if drawing:
                    expected.update({"drawing/base.svg", "drawing/bom.csv", "part.step"})
                expected.update(f"studies/{i:02d}/report.html" for i in range(1, len(studies)+1))
                self.assertEqual(doc.refs - doc.anchors, expected)
                self.assertIn("No production or safety approval", html)

    def test_objectives_and_rate_provenance(self):
        eng = review(example("engineering"))
        for text in ("B20x12", "DEMO-STEEL-A", "Illustrative rates", "¥11.79", "¥14.09"):
            self.assertIn(text, eng)
        spec = example("course")
        page = review(spec)
        self.assertIn("B24x12", page)
        self.assertIn("minimize operations", page)
        self.assertNotRegex(page, r"(?i)price|cost|CNY|_fen|DEMO-STEEL-A|¥|成本|价格|单价")
        self.assertEqual(page, review(dict(spec, prices=example("engineering")["prices"])))
        self.assertEqual(page, review(dict(spec, prices={"source": "</style><script>"})))

    def test_repair_has_witness_and_corrected_values(self):
        html = review(example("repair"))
        for text in ("B20x12", "1.5576571", "98.857424", "B22x12", "86.769145",
                     "Revise and recheck", "B24x12", "1.2575086", "77.169381", "≤ 85",
                     "≤ 1.5", "≥ 100", "300.2 mm", "Fy = -98.0665 N", "Fx = 100 N"):
            self.assertIn(text, html)
        self.assertIn("Conservative value", html)
        self.assertIn("X/Y/Z map to FEA Z/X/Y", html)
        self.assertIn("FEA 01", html)
        self.assertIn("FEA 02", html)

    def test_distinct_stops_and_no_spurious_drawing(self):
        for name, label in (("missing", "task.payload_kg"), ("budget", "Attempt limit reached"),
                            ("impossible", "Catalogue exhausted")):
            html = review(example(name))
            self.assertIn(label, html)
            self.assertNotIn("drawing/", html)
        self.assertIn("Mode missing", review({}))
        no_trials = example("course")
        no_trials["limits"]["max_mass_kg"] = 0.001
        html = review(no_trials)
        self.assertIn("No candidate reached FEA", html)
        self.assertNotIn("studies/", html)
        self.assertNotIn("drawing/", html)

    def test_lateral_direction_and_drawing_guard(self):
        spec = example("course")
        spec["task"]["side_N"] = -10
        canonical, result, _, _ = plan(spec)
        self.assertIn("Fx = -10 N", render(canonical, result))
        self.assertIn("h-74", render(canonical, result))
        with self.assertRaises(ValueError):
            render(canonical, dict(result, recommended="unverified"))
        with self.assertRaises(ValueError):
            render(canonical, dict(result, status="FAIL"))
        spec["task"]["side_N"] = 0
        self.assertNotIn('marker-end="url(#tip)"', review(spec).split("M328 18")[-1])


if __name__ == "__main__":
    unittest.main()

