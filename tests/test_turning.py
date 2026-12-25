"""Feature coverage, tolerances, straight-tool access and independent STEP checks."""
from contextlib import redirect_stdout
from copy import deepcopy
import csv
from hashlib import sha256
from importlib.util import find_spec
from io import StringIO
import json
from math import pi
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

from mechrunbook.turning import build, review, tools, verify
from mechrunbook.turning.cli import main


SOURCE = Path(__file__).resolve().parents[1]/"examples/turning/pair.json"


def pair():
    return json.loads(SOURCE.read_bytes())


def counterbore():
    req = pair()
    part = req["parts"][1]
    part["segments"][1]["id_mm"] = "I2"
    part["dimensions"]["I2"] = dict(part["dimensions"]["I"], nominal_mm=24)
    return req


class Planning(unittest.TestCase):
    def test_exact_chain_at_both_limits(self):
        data = pair()
        original = deepcopy(data)
        result = review(data)
        self.assertEqual(data, original)
        self.assertEqual(result["screening_status"], "PASS")
        self.assertFalse(tools()["engineering_release"])
        fit, chain = result["fits"]["FIT"], result["chains"]["END"]
        self.assertEqual((fit["min_mm"], fit["max_mm"]), (.012, .041))
        self.assertEqual((chain["min_mm"], chain["max_mm"]), (.08, .22))
        self.assertEqual((chain["lower_margin_mm"], chain["upper_margin_mm"]), (0, 0))
        self.assertEqual(chain["terms"]["BU.L2"]["min_mm"], -5.87)
        self.assertEqual(result["parts"]["BU"]["overall_length"]["max_mm"], 41.89)
        self.assertEqual(len(result["inspection"]), 45)
        self.assertTrue(all(r["status"] == "NOT_MEASURED" for r in result["inspection"]))

    def test_failed_fit_and_stack_survive_together(self):
        data = pair()
        data["parts"][0]["dimensions"]["D2"]["upper_mm"] = .009
        data["parts"][1]["dimensions"]["L1"]["upper_mm"] = .021
        result = review(data)
        self.assertEqual(result["failed"], ["fits.FIT", "chains.END"])
        self.assertTrue(result["chains"]["END"]["nominal_ok"])
        self.assertEqual(result["fits"]["FIT"]["fit_type"], "transition")
        self.assertEqual(result["fits"]["FIT"]["min_mm"], -.004)
        self.assertEqual(result["chains"]["END"]["lower_margin_mm"], -.001)

    def test_closed_schema_and_physical_references(self):
        for key, value in (("datum_axis", "L1"), ("datum_face", "top"), ("angle_tol_deg", 0),
                           ("process", ""), ("material", " "), ("id", "AUX"), ("id", "../x"),
                           ("id", "bu"), ("extra", True), ("condition", "a\nb")):
            data = pair()
            data["parts"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                review(data)
        for key, value in (("nominal_mm", True), ("nominal_mm", .0001), ("lower_mm", .03),
                           ("upper_mm", float("nan")), ("ra_um", 0), ("upper_mm", .0009)):
            data = pair()
            data["parts"][0]["dimensions"]["D1"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                review(data)
        for key, value in (("id_mm", "D1"), ("length", "L1"), ("od", "D1"), ("id", "S1")):
            data = pair()
            data["parts"][0]["segments"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                review(data)

    def test_incomplete_or_duplicate_marks(self):
        for missing in ("ra_um", "lower_mm", "nominal_mm", "upper_mm"):
            data = pair()
            del data["parts"][1]["dimensions"]["I"][missing]
            with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, "I expects"):
                review(data)
        data = pair()
        data["parts"][0]["dimensions"]["Spare"] = data["parts"][0]["dimensions"]["D2"]
        with self.assertRaisesRegex(ValueError, "unused dimension"):
            review(data)
        data = pair()
        data["parts"][1]["segments"][1]["id_mm"] = None
        with self.assertRaisesRegex(ValueError, "continuous"):
            review(data)

    def test_no_misapplied_fit_or_chain(self):
        for key, value in (("shaft", "AX.L1"), ("hole", "BU.D1"), ("shaft", "AX.D1"),
                           ("min_mm", 3), ("id", "end")):
            data = pair()
            data["fits"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                review(data)
        for key, value in (("sign", True), ("sign", 1.0), ("sign", 2),
                           ("ref", "AX.D1"), ("ref", "BU.L1")):
            data = pair()
            data["chains"][0]["terms"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                review(data)

    def test_inner_shoulder_is_only_reachable_from_one_end(self):
        data = counterbore()
        check = review(data)["parts"]["BU"]["checks"]["tool.I2.bore"]
        self.assertTrue(check["passed"])
        self.assertTrue(check["paths"]["left"]["blocked_by_smaller_bore"])
        self.assertTrue(check["paths"]["right"]["passed"])
        data["parts"][1]["capability"].update(tool_reach_mm=5.86, probe_diameter_mm=19.006)
        result = review(data)
        self.assertIn("BU.probe.I.bore", result["failed"])
        self.assertIn("BU.tool.I2.bore", result["failed"])
        self.assertEqual(result["parts"]["BU"]["checks"]["tool.I2.bore"]["paths"]["right"]
                         ["reach"]["required"], 5.87)

    def test_worst_wall_land_finish_gdt_and_resolution(self):
        data = pair()
        cap = data["parts"][1]["capability"]
        cap.update(min_wall_mm=4, min_land_mm=2.6, best_ra_um=1.5,
                   min_gdt_mm=.029, resolution_mm=.002, min_width_mm=.02)
        result = review(data)
        for reason in ("wall.Body", "end_land.Body", "finish.I", "geometric.perpendicularity.face.right",
                       "resolution.id_mm.I", "width.I"):
            self.assertIn("BU."+reason, result["failed"])
        self.assertEqual(result["parts"]["BU"]["checks"]["wall.Body"]["available"], 3.9645)

    def test_nominal_collisions_rejected_before_kernel(self):
        data = pair()
        data["parts"][1]["dimensions"]["C"]["nominal_mm"] = 2
        with self.assertRaisesRegex(ValueError, "wall"):
            review(data)
        data = counterbore()
        data["parts"][1]["dimensions"]["I2"]["nominal_mm"] = 29
        with self.assertRaisesRegex(ValueError, "disconnect"):
            review(data)

    def test_plain_shaft_has_no_other_cylinder_to_control(self):
        p = pair()["parts"][0]
        p["segments"].pop(0)
        for key in ("D1", "L1"):
            del p["dimensions"][key]
        req = dict(schema=1, parts=[p], fits=[], chains=[])
        with self.assertRaisesRegex(ValueError, "no runout"):
            review(req)
        p["runout_mm"] = None
        self.assertEqual(review(req)["failed"], [])

    def test_missing_pin_reports_json_error(self):
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["verify", "folder"]), 2)
        self.assertEqual(json.loads(out.getvalue())["status"], "ERROR")

    def test_edited_annotation_or_meridian_is_detected_before_packaging(self):
        from mechrunbook.turning.check_sheet import check
        from mechrunbook.turning.sheet import profile_dxf, sheet
        req = pair()
        part = req["parts"][0]
        detail = review(req)["parts"]["AX"]
        svg = sheet(part, detail["profile"], "PASS")
        dxf = profile_dxf(part, detail["profile"])
        self.assertTrue(check(part, detail, svg, dxf)["svg_section_checked"])
        with self.assertRaisesRegex(ValueError, "SVG mark"):
            check(part, detail, svg.replace(">Ø20<", ">Ø21<"), dxf)
        changed = deepcopy(detail["profile"])
        changed[0][1] -= .1
        with self.assertRaisesRegex(ValueError, "DXF meridian"):
            check(part, detail, svg, profile_dxf(part, changed))


@unittest.skipUnless(find_spec("OCP"), "optional OCCT kernel")
class Bundles(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)/"study"

    def result(self):
        return json.loads((self.out/"result.json").read_bytes())

    def test_independent_solid_and_sleeve_volumes(self):
        summary = build(pair(), self.out)
        self.assertEqual(summary["status"], "BUILT")
        self.assertEqual(verify(self.out, expect_sha256=summary["manifest_sha256"])["status"], "VERIFIED")
        with self.assertRaises(FileExistsError):
            build(pair(), self.out)
        body = self.result()["parts"]
        # Outer chamfer removes pi*C^2*(R-C/3). For a bore the sign before C/3 changes.
        shaft = pi*(8*16**2+42*10**2-.8**2*(16+10-2*.8/3))
        sleeve = pi*(36*(14**2-100)+5.85*(18**2-100)-.6**2*(14+18+10+10))
        for name, volume, count in (("AX", shaft, 2), ("BU", sleeve, 4)):
            detail = body[name]["geometry"]
            self.assertAlmostEqual(detail["readback"]["volume_mm3"], volume, places=6)
            self.assertAlmostEqual(detail["readback"]["intersection_mm3"], volume, places=6)
            self.assertEqual(sum(f["kind"] == "cone" for f in detail["features"].values()), count)
            self.assertEqual((self.out/(name+".step")).read_bytes().count(b"CONICAL_SURFACE"), count)
            self.assertIn(b"MERIDIAN", (self.out/(name+".dxf")).read_bytes())
            self.assertTrue(ElementTree.parse(self.out/(name+".svg")).getroot().tag.endswith("svg"))
        with (self.out/"inspection.csv").open(newline="") as stream:
            self.assertEqual(len(list(csv.DictReader(stream))), 45)

    def test_straight_bore_changes_to_two_real_seats(self):
        build(counterbore(), self.out)
        features = self.result()["parts"]["BU"]["geometry"]["features"]
        self.assertEqual(features["I2"]["diameter_mm"], 24)
        self.assertEqual(features["id_mm.after.L1"]["endpoints_xr_mm"], [[36, 10], [36, 12]])
        self.assertEqual(features["I"]["endpoints_xr_mm"], [[.6, 10], [36, 10]])

    def test_failed_review_can_be_reproduced(self):
        data = pair()
        data["fits"][0]["max_mm"] = .040
        b = build(data, self.out)
        self.assertEqual(b["status"], "FAIL")
        verified = verify(self.out, expect_sha256=b["manifest_sha256"])
        self.assertTrue(verified["verified"])
        self.assertEqual(verified["status"], "FAIL")
        self.assertEqual(verified["failed"], ["fits.FIT"])
        self.assertFalse(verified["engineering_release"])

    def test_pin_unexpected_file_and_edited_geometry_or_drawing(self):
        pin = build(pair(), self.out)["manifest_sha256"]
        with self.assertRaisesRegex(ValueError, "pinned"):
            verify(self.out, expect_sha256="0"*64)
        extra = self.out/"extra"
        extra.write_bytes(b"overlooked")
        with self.assertRaisesRegex(ValueError, "file set"):
            verify(self.out, expect_sha256=pin)
        extra.unlink()
        for name in ("AX.svg", "BU.dxf", "inspection.csv", "result.json", "AX.step"):
            path = self.out/name
            pristine = path.read_bytes()
            path.write_bytes(pristine[:-1]+b"X")
            with self.subTest(file=name), self.assertRaises(ValueError):
                verify(self.out, expect_sha256=pin)
            path.write_bytes(pristine)

    def test_rehashed_step_replacement_is_still_rejected(self):
        build(pair(), self.out)
        alt = self.out.parent/"variant"
        build(counterbore(), alt)
        model = self.out/"BU.step"
        old, new = model.read_bytes(), (alt/"BU.step").read_bytes()
        model.write_bytes(new)
        path = self.out/"manifest.json"
        path.write_text(path.read_text().replace(sha256(old).hexdigest(), sha256(new).hexdigest()))
        with self.assertRaisesRegex(ValueError, "STEP"):
            verify(self.out, expect_sha256=sha256(path.read_bytes()).hexdigest())
