"""Inspect actual SVG dimensions, leader endpoints, balloon IDs and BOM links."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import unittest
from xml.etree.ElementTree import fromstring

from mechrunbook.manufacture import build, export
from mechrunbook.manufacture.drawing import render


def sample(name):
    root = Path(__file__).resolve().parents[1] / "examples" / "manufacture"
    return json.loads((root / (name + ".json")).read_bytes())


def elements(svg):
    return {e.get("id"): e for e in svg.iter() if "id" in e.attrib}


def text(element):
    return [t.text for t in element.iter("{http://www.w3.org/2000/svg}text")]


def rect(node):
    return tuple(float(node.get(k)) for k in ("x", "y", "width", "height"))


def first_point(polygon):
    return tuple(map(float, polygon.get("points").split()[0].split(",")))


class DrawingTests(unittest.TestCase):
    def test_standalone_a3_in_package(self):
        for name in ("plate", "welded"):
            spec = sample(name)
            result = build(spec)
            original = deepcopy((spec, result))
            sheets = render(spec, result)
            files = export(spec)
            self.assertEqual((spec, result), original)
            self.assertEqual(sheets.keys(), result["sheets"].keys())
            for filename, sheet in sheets.items():
                self.assertEqual(files[filename], sheet.encode())
                root = fromstring(sheet)
                self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
                self.assertEqual((root.get("width"), root.get("height")), ("420mm", "297mm"))
                self.assertEqual(root.get("data-drawing"), result["sheets"][filename])
                self.assertEqual(root.get("data-revision"), spec["revision"])
                self.assertEqual(len(elements(root)), sum("id" in e.attrib for e in root.iter()))
                self.assertIn("REVIEW ONLY", sheet)
                self.assertIn("NTS", sheet)
                for e in root.iter():
                    self.assertIn(e.tag.split("}")[-1], {
                        "svg", "title", "desc", "rect", "line", "polygon", "text", "circle", "g"})
                    self.assertFalse(any(k.endswith("href") or k.startswith("on") for k in e.keys()))

    def test_plate_signed_limits_and_leader_at_underside(self):
        spec = dict(sample("plate"), lower_mm=0, upper_mm=0.035, ra_um=0.8)
        sheets = render(spec, build(spec))
        self.assertEqual(set(sheets), {"base.svg"})
        ids = elements(fromstring(sheets["base.svg"]))
        self.assertEqual(text(ids["dim-x"]), ["240", "+0.035", "0"])
        self.assertEqual(text(ids["dim-y"]), ["80"])
        self.assertEqual(text(ids["dim-z"]), ["12"])
        x, y, w, h = rect(ids["front"])
        mark = ids["surface-finish"]
        tx, ty = first_point(mark.find("{*}polygon"))
        self.assertLess(x, tx)
        self.assertLess(tx, x+w)
        self.assertAlmostEqual(ty, y+h, places=3)
        self.assertEqual(mark.get("data-face"), "-Z")
        self.assertEqual(text(mark), ["Ra 0.8 µm max"])

    def test_centering_and_balloon_counts(self):
        spec = sample("welded")
        for off in (8.001, 50, 111.949):
            spec["ribs"]["offset_mm"] = off
            ids = elements(fromstring(export(spec)["assembly.svg"]))
            counts = Counter()
            for key in ("B1", "R1", "R2"):
                balloon = ids["balloon-"+key]
                number, label = text(balloon)
                counts[number] += 1
                self.assertEqual(label, key)
                self.assertEqual(balloon.get("data-part"), ids["bom-"+number].get("data-part"))
                x, y, w, h = rect(ids["plan-"+key])
                cx, cy = (float(balloon.find("{*}circle").get(k)) for k in ("cx", "cy"))
                self.assertTrue(x < cx < x+w and y < cy < y+h)
                a, _, b, _ = rect(ids["front-"+key])
                self.assertEqual((a, b), (x, w))
                if key != "B1":
                    self.assertEqual(text(ids["offset-"+key]), [str(off)])
                    self.assertAlmostEqual(cx, x+w/2, places=3)
            self.assertEqual(counts, {"1": 1, "2": 2})
            for number, qty in counts.items():
                self.assertEqual(text(ids["bom-"+number])[-1], str(qty))
            left, _, width, _ = rect(ids["front-R1"])
            right, _, _, _ = rect(ids["front-R2"])
            self.assertGreater(right - left - width, 184)  # both weld leaders fit
            self.assertAlmostEqual(left + width/2 + right + width/2, 1160, places=3)

    def test_weld_side_and_rib_edge(self):
        spec = sample("welded")
        ids = elements(fromstring(export(spec)["assembly.svg"]))
        _, top, _, _ = rect(ids["front-B1"])
        for i, (rib, side, position) in enumerate((
            ("R1", "-X", "46"), ("R1", "+X", "54"),
            ("R2", "-X", "186"), ("R2", "+X", "194")
        ), 1):
            g = ids["W" + str(i)]
            self.assertEqual((g.get("data-rib"), g.get("data-side"), g.get("data-x-mm")),
                             (rib, side, position))
            x, y, w, h = rect(ids["front-"+rib])
            self.assertAlmostEqual(y+h, top, places=3)
            bead, arrow = g.findall("{*}polygon")
            root, level = first_point(bead)
            self.assertEqual(level, top)
            self.assertAlmostEqual(root, x if side == "-X" else x+w, places=3)
            ax, ay = first_point(arrow)
            self.assertEqual(ax < root, side == "-X")
            self.assertTrue(y < ay < top)
        self.assertEqual(text(ids["joint"]).count("z4"), 2)
        self.assertEqual(text(ids["joint"]).count("80"), 2)

    def test_changed_model_reaches_views_and_checks(self):
        original = sample("welded")
        spec = dict(original, length_mm=300.1, width_mm=60.001, revision="B",
                    lower_mm=-0.121, upper_mm=0,
                    ribs=dict(offset_mm=40, thickness_mm=5.003, height_mm=33, leg_mm=3))
        old = export(original)
        new = export(spec)
        for sheet in ("assembly.svg", "base.svg", "rib.svg"):
            self.assertNotEqual(old[sheet], new[sheet])
            self.assertEqual(fromstring(new[sheet]).get("data-revision"), "B")
        base = elements(fromstring(new["base.svg"]))
        self.assertEqual(text(base["dim-x"]), ["300.1", "0", "-0.121"])
        self.assertIn("299.979", new["base.svg"].decode())
        rib = elements(fromstring(new["rib.svg"]))
        self.assertEqual([text(rib["dim-"+axis])[0] for axis in "xyz"], ["5.003", "60.001", "33"])
        self.assertNotIn("surface-finish", rib)
        assy = elements(fromstring(new["assembly.svg"]))
        self.assertEqual(text(assy["joint"]).count("z3"), 2)
        self.assertEqual(text(assy["joint"]).count("60.001"), 2)
        self.assertEqual(assy["W3"].get("data-x-mm"), "257.5985")
        self.assertIn("240.004", new["assembly.svg"].decode())
        self.assertNotEqual(rect(assy["front-R1"]),
                            rect(elements(fromstring(old["assembly.svg"]))["front-R1"]))


if __name__ == "__main__":
    unittest.main()

