"""Nominal dimensions, exchange measurement and evidence boundaries."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import acos, asin, cos, degrees, hypot, pi, radians, sqrt, tan
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import api, driveparts

HERE = Path(__file__).resolve().parents[1]/"examples"/"driveparts"


def example(name):
    return json.loads((HERE/(name+".json")).read_bytes())


def build(spec, detail="detailed", **options):
    return driveparts.build(dict(schema=1, revision="P", detail=detail, spec=spec, **options))


class Dimensions(unittest.TestCase):
    def test_discovery_and_phase(self):
        self.assertIn("driveparts", api.tools()["tools"])
        spec = example("pinion")["spec"]
        original = deepcopy(spec)
        a = driveparts.describe(spec, detail="detailed")
        self.assertEqual(original, spec)
        pitch_d = 24*2/cos(radians(18))
        self.assertAlmostEqual(a["dimensions"]["pitch_diameter_mm"], pitch_d)
        self.assertAlmostEqual(a["dimensions"]["rim_mm"], (pitch_d-5)/2-hypot(3, 17.8))
        d = degrees(26*tan(radians(18))/pitch_d)
        for side, angle in zip((-1, 0, 1), a["datums"]["tooth_0"]["angle_deg"]):
            self.assertAlmostEqual(angle, 7.5+side*d)
        b = driveparts.describe(dict(spec, hand="left", phase_deg=-31), detail="compact")
        self.assertEqual(a["datums"]["keyway"], b["datums"]["keyway"])
        self.assertAlmostEqual(b["dimensions"]["twist_deg"], -2*d)
        self.assertFalse(b["datums"]["tooth_0"]["modeled"])
        self.assertFalse(a["engineering_release"] or b["safety_release"])

    def test_defaults_and_spur(self):
        spec = dict(kind="gear", teeth=32, normal_module_mm=3, bore_mm=0, helix_deg=0,
                    hand="spur", width_mm=18)
        d = driveparts.describe(spec, detail="compact")["dimensions"]
        self.assertEqual(d["pitch_diameter_mm"], 96)
        self.assertEqual(d["pressure_deg"], 20)
        self.assertAlmostEqual(d["pitch_thickness_mm"], 1.5*pi-.02)
        self.assertEqual(d["twist_deg"], 0)
        self.assertIsNone(d["lead_mm"])
        self.assertNotIn("phase_deg", spec)

    def test_reject_gear_inputs(self):
        spec = example("pinion")["spec"]
        for edit in (dict(teeth=True), dict(teeth=21.0), dict(teeth=12, helix_deg=4),
                     dict(helix_deg=-10), dict(helix_deg=0), dict(helix_deg=1e-310),
                     dict(normal_module_mm=2, module_mm=2), dict(pressure_deg=0),
                     dict(hand="R"), dict(backlash_mm=-.01), dict(phase_deg=float("nan")),
                     dict(width_mm=1000), dict(keyway=dict(width_mm=12, depth_mm=False)),
                     dict(bore_mm=40), dict(keyway=dict(width_mm=31, depth_mm=2))):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                driveparts.describe(dict(spec, **edit), detail="detailed")
        with self.assertRaises(ValueError):
            driveparts.describe(spec, detail="preview")

    def test_malformed_request(self):
        req = example("pinion")
        for edit in (dict(schema=True),dict(revision="../x"),dict(price=1),
                     dict(spec=example("shaft")),dict(minimum_rim_mm=-1)):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                driveparts.build(dict(req, **edit))

    def test_shaft_intervals(self):
        spec = example("shaft")
        a = driveparts.describe(spec, detail="compact")["datums"]
        self.assertEqual(a["journals"][1], dict(z_mm=[16, 42], diameter_mm=30))
        self.assertEqual(a["keyways"][0]["floor_y_mm"], 11.5)
        for edit in (dict(z_mm=-2), dict(length_mm=25), dict(depth_mm=.01), dict(width_mm=50)):
            bad = dict(spec, keyways=[dict(spec["keyways"][0], **edit)])
            with self.assertRaises(ValueError):
                driveparts.describe(bad, detail="detailed")
        with self.assertRaises(ValueError):
            driveparts.describe(dict(spec, keyways=spec["keyways"]*2), detail="detailed")

    def test_disconnected_or_open_parts(self):
        for spec in (dict(kind="nut", bore_mm=10, across_flats_mm=10, width_mm=6),
                     dict(kind="seal", bore_mm=10, outer_mm=8, width_mm=6),
                     dict(kind="support", bore_mm=47, width_mm=16, span_mm=72, height_mm=70,
                          pitch_mm=52, hole_mm=7)):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                driveparts.describe(spec, detail="compact")


@unittest.skipUnless(find_spec("OCP"), "OCP required for STEP")
class Exchange(unittest.TestCase):
    def test_actual_flanks(self):
        for label, sign in (("pinion", 1), ("left", -1)):
            req = example(label)
            s = req["spec"]
            result = driveparts.build(req)
            gear = result["readback"]["gear"]
            self.assertEqual(gear["flanks"], 2*s["teeth"])
            self.assertAlmostEqual(gear["signed_helix_deg"], 18*sign, places=7)
            self.assertLess(gear["max_tangential_error_mm"], 1e-6)
            for t in gear["pitch_thickness_range_mm"]:
                self.assertAlmostEqual(t, pi/cos(radians(18))-.04, places=7)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["native_status"], "NOT_RUN")
            self.assertFalse(result["manufacturing_release"] or result["safety_release"])

    def test_root_equal_to_base(self):
        spec = dict(kind="gear", normal_module_mm=1.2, teeth=41, width_mm=7.1, bore_mm=0,
                    helix_deg=0, hand="spur", pressure_deg=degrees(acos(1-2.5/41)))
        r = build(spec)
        self.assertAlmostEqual(r["readback"]["gear"]["signed_helix_deg"], 0)
        self.assertAlmostEqual(r["dimensions"]["base_diameter_mm"], r["readback"]["gear"]["root_diameter_mm"])

    def test_compact_pitch_and_key(self):
        req = example("pinion")
        r = driveparts.build(dict(req, detail="compact"))
        self.assertNotIn("gear", r["readback"])
        cutout = 6*17.8-3*sqrt(15**2-3**2)-15**2*asin(3/15)
        volume = (pi*((24/cos(radians(18)))**2-15**2)-cutout)*26
        self.assertAlmostEqual(volume, r["readback"]["step"]["volume_mm3"], places=6)

    def test_shaft_slots_and_key(self):
        spec = example("shaft")
        spec["keyways"].append(dict(z_mm=50, length_mm=15, width_mm=5, depth_mm=3))
        r = build(spec)
        expected = pi*(12.5**2*46 + 15**2*26 + 18**2*6)
        for x, radius, depth, length in [(3, 15, 3.5, 22), (2.5, 12.5, 3, 15)]:
            area = x*sqrt(radius**2-x**2)+radius**2*asin(x/radius)-2*x*(radius-depth)
            expected -= area*length
        self.assertAlmostEqual(expected, r["readback"]["step"]["volume_mm3"], places=6)
        self.assertEqual(len(r["readback"]["keyway_faces_mm"]), 2)
        key = build(dict(kind="key", width_mm=6, height_mm=6, length_mm=22))
        self.assertAlmostEqual(key["readback"]["step"]["volume_mm3"], 792)

    def test_races_and_lip(self):
        for kind in ("bearing", "seal", "washer", "shim"):
            spec = dict(kind=kind, bore_mm=22, outer_mm=49, width_mm=13)
            envelope = build(spec, "compact")["readback"]
            detailed = build(spec)["readback"]
            self.assertAlmostEqual(envelope["step"]["volume_mm3"], pi*(24.5**2-11**2)*13)
            if kind in ("bearing", "seal"):
                self.assertLess(detailed["step"]["volume_mm3"], envelope["step"]["volume_mm3"])
            if kind == "bearing":
                self.assertEqual(detailed["solids"], 2+len(detailed["balls_xyz_radius_mm"]))
                self.assertAlmostEqual(detailed["races_major_minor_z_mm"][0][0], 17.75)
            else:
                self.assertEqual(detailed["solids"], 1)

    def test_support_and_hex(self):
        spec = dict(kind="support", bore_mm=41, width_mm=16, span_mm=78, height_mm=64,
                    pitch_mm=60, hole_mm=7)
        r = build(spec)["readback"]
        self.assertEqual(len(r["y_holes_x_z_d_y0_y1_mm"]), 2)
        for a, b in zip(r["step"]["bounds_mm"], [-39, -32, 0, 39, 32, 16]):
            self.assertAlmostEqual(a, b)
        self.assertAlmostEqual(r["step"]["volume_mm3"], 78*64*16-pi*(20.5**2*16+2*3.5**2*64))
        nut = build(dict(kind="nut", across_flats_mm=12, bore_mm=7, width_mm=6))
        self.assertAlmostEqual(nut["readback"]["step"]["volume_mm3"], (72*sqrt(3)-pi*3.5**2)*6)
        bolt = build(dict(kind="bolt", across_flats_mm=12, diameter_mm=7, length_mm=70,
                          head_height_mm=5), maximum_axial_mm=74)
        self.assertEqual(bolt["issues"], ["axial"])
        self.assertEqual(bolt["datums"]["end_planes_z_mm"], [-5, 70])
        shank, = bolt["readback"]["axial_cylinders_d_z0_z1_mm"]
        for a, b in zip(shank, [7, 0, 69.51]):
            self.assertAlmostEqual(a, b)

    def test_substituted_shank_and_support(self):
        from mechrunbook.driveparts.inspect import readback
        from mechrunbook.solid import kernel
        for original, edit, reason in (
            (dict(kind="bolt", across_flats_mm=12, diameter_mm=7, length_mm=70, head_height_mm=5),
             dict(diameter_mm=6), "shank"),
            (dict(kind="support", bore_mm=41, width_mm=16, span_mm=78, height_mm=64, pitch_mm=60, hole_mm=7),
             dict(span_mm=80), "support seating")):
            for detail in ("compact", "detailed"):
                intent = driveparts.describe(original, detail=detail)
                wrong = driveparts.shape(dict(original, **edit), detail=detail)
                with self.assertRaisesRegex(ValueError, reason):
                    readback(kernel, wrong, kernel.step_bytes(wrong), intent)

    def test_false_claims_do_not_verify(self):
        with TemporaryDirectory() as folder:
            out = Path(folder)/"part"
            req = dict(example("thin"), detail="compact")
            r = driveparts.build(req, out=out)
            self.assertEqual(r["status"], "FAIL")
            self.assertEqual(r["issues"], ["rim"])
            pin = r["manifest_sha256"]
            self.assertEqual(driveparts.verify(out, expect_sha256=pin)["status"], "FAIL")
            with self.assertRaises(ValueError):
                driveparts.verify(out, expect_sha256="0"*64)
            with self.assertRaises(ValueError):
                driveparts.build(req, out=out)
            rogue = out/"extra"
            rogue.write_bytes(b"")
            with self.assertRaises(ValueError):
                driveparts.verify(out, expect_sha256=pin)
            rogue.unlink()
            manifest = out/"manifest.json"
            original = manifest.read_bytes()
            for name in ("part.step", "result.json", "input.json"):
                path = out/name
                prior = path.read_bytes()
                path.unlink()
                with self.assertRaises(ValueError):
                    driveparts.verify(out, expect_sha256=pin)
                if name == "part.step":
                    path.write_bytes(b"X"+prior[1:])
                else:
                    path.write_bytes(prior.replace(b'"A"', b'"B"'))
                forged = json.loads(original)
                forged["files"][name] = sha256(path.read_bytes()).hexdigest()
                manifest.write_bytes((json.dumps(forged, sort_keys=True, indent=2)+"\n").encode())
                with self.assertRaises(ValueError):
                    driveparts.verify(out, expect_sha256=sha256(manifest.read_bytes()).hexdigest())
                manifest.write_bytes(original)
                path.write_bytes(prior)

    def test_invalid_has_no_artifact(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"broken"
            with self.assertRaises(ValueError):
                driveparts.build(example("broken"), out=path)
            self.assertFalse(path.exists())
