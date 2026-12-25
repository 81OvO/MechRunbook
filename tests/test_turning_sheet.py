"""Offline drawing checks against explicit meridians, independent of OCP."""
from pathlib import Path
import json
import unittest
from xml.etree.ElementTree import fromstring

from mechrunbook.turning.sheet import profile_dxf, sheet


def _ring():
    part = dict(id="W1", revision="R2", title="Spacer <ring>", material="CuSn12",
                process="Turn & inspect", condition="As cast", chamfer="C",
                angle_tol_deg=.5, left_ra_um=1.25, datum_axis="Bore", datum_face="right",
                perpendicularity_mm=.01, parallelism_mm=.015, runout_mm=.025,
                dimensions={}, segments=[dict(id="Wall", od="OD", id_mm="Bore", length="L")])
    for key, n in (("L", 3), ("OD", 30), ("Bore", 18), ("C", .5)):
        part["dimensions"][key] = dict(nominal_mm=n, lower_mm=-.01, upper_mm=.015, ra_um=.8)
    return part, [[0, 14.5], [.5, 15], [2.5, 15], [3, 14.5],
                  [3, 9.5], [2.5, 9], [.5, 9], [0, 9.5]]


def _find(svg, key):
    return svg.find(f".//*[@id='{key}']")


class TurningSheetTest(unittest.TestCase):
    def test_scaled_through_section_and_right_projection(self):
        part, profile = _ring()
        svg = fromstring(sheet(part, profile, "FAIL"))
        self.assertEqual((svg.get("width"), svg.get("height")), ("420mm", "297mm"))
        self.assertEqual(svg.get("data-screening"), "FAIL")
        self.assertIn("FAIL", "".join(svg.itertext()))
        self.assertIn("NOT RELEASED FOR PRODUCTION", "".join(svg.itertext()))
        self.assertIn("Turn & inspect", list(svg.itertext()))
        sec = _find(svg, "section-xx")
        s, x0, cy = (float(sec.get("data-"+name)) for name in ("scale", "x0", "axis-y"))
        self.assertEqual(len(sec.findall("{*}polygon")), 2)
        for polygon, sign in zip(sec.findall("{*}polygon"), (-1, 1), strict=True):
            coords = [[float(n) for n in xy.split(",")] for xy in polygon.get("points").split()]
            self.assertEqual(coords, [[x0+x*s, cy+sign*r*s] for x, r in profile])
        end = _find(svg, "right-view")
        self.assertEqual([float(c.get("r")) for c in end.findall("{*}circle")],
                         [s*r for r in (9, 9.5, 14.5, 15)])
        self.assertEqual(_find(svg, "dim-C").get("data-count"), "4")
        self.assertEqual(_find(svg, "datum-a").get("data-feature"), "Bore")
        self.assertEqual(_find(svg, "control-perpendicularity").get("data-face"), "right")
        self.assertEqual(_find(svg, "control-parallelism").get("data-face"), "left")
        self.assertEqual(_find(svg, "control-total-runout").get("data-tolerance-mm"), "0.025")
        self.assertEqual(_find(svg, "segment-Wall").get("data-bore"), "Bore")

    def test_axisymmetric_shaft_no_axis_seam_or_fake_runout(self):
        part, _ = _ring()
        part["segments"][0]["id_mm"] = None
        del part["dimensions"]["Bore"]
        part.update(runout_mm=None, datum_axis="OD", datum_face="left")
        profile = [[0, 14.5], [.5, 15], [2.5, 15], [3, 14.5], [3, 0], [0, 0]]
        svg = fromstring(sheet(part, profile, "PASS"))
        sec = _find(svg, "section-xx")
        self.assertEqual(len(sec.findall("{*}polygon")), 1)
        self.assertEqual(len(sec.find("{*}polygon").get("points").split()), 8)
        self.assertIsNone(_find(svg, "control-total-runout"))
        self.assertEqual(_find(svg, "dim-C").get("data-count"), "2")
        self.assertEqual(_find(svg, "datum-b").get("data-face"), "left")

    def test_stepped_shaft_nominal_and_signed_deviations(self):
        path = Path(__file__).resolve().parents[1]/"examples"/"turning"/"pair.json"
        p = json.loads(path.read_text(encoding="utf-8"))["parts"][0]
        profile = [[0, 15.2], [.8, 16], [8, 16], [8, 10], [49.2, 10], [50, 9.2], [50, 0], [0, 0]]
        svg = fromstring(sheet(p, profile, "PASS"))
        ids = [n.get("id") for n in svg.iter() if "id" in n.attrib]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual({s[4:] for s in ids if s.startswith("dim-")}, set(p["dimensions"]))
        self.assertEqual(_find(svg, "overall-reference").get("data-nominal-mm"), "50")
        self.assertIn("-0.007", list(_find(svg, "dim-D2").itertext()))
        self.assertIn("-0.02", list(_find(svg, "dim-D2").itertext()))
        circles = _find(svg, "right-view").findall("{*}circle")
        self.assertEqual([float(c.get("data-r-mm")) for c in circles if c.get("stroke-dasharray")],
                         [15.2])

    def test_model_space_dxf_uses_unscaled_x_and_radius(self):
        part, points = _ring()
        content = profile_dxf(part, points)
        pairs = content.splitlines()
        tags = list(zip(pairs[::2], pairs[1::2], strict=True))
        self.assertEqual(tags[tags.index(("9", "$INSUNITS"))+1], ("70", "4"))
        start = tags.index(("8", "MERIDIAN"))
        self.assertEqual(tags[start+2:start+4], [("90", "8"), ("70", "1")])
        xy = [float(value) for _, value in tags[start+4:start+20]]
        self.assertEqual(xy, [v for xy in points for v in xy])
        self.assertEqual(tags.count(("0", "CIRCLE")), 4)
        self.assertEqual(tags[-1], ("0", "EOF"))

