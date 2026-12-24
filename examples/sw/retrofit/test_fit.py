"""Optional B-rep regression suite. All fixtures are synthetic and temporary."""
from math import dist, pi
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

import fit


def shifted(shape, axis, angle, shift):
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(), gp_Dir(*axis)), angle)
    t.SetTranslationPart(gp_Vec(*shift))
    return BRepBuilderAPI_Transform(shape, t, True).Shape()


def fixture(*, flat=True, pitch=36, depth=6, rectangular=False, hole_count=4,
            clocking=0, bore_offset=0, asymmetric=False, boss=True):
    def cylinder(x, y, base, radius, height):
        axis = gp_Ax2(gp_Pnt(x, y, base), gp_Dir(0, 0, 1))
        return BRepPrimAPI_MakeCylinder(axis, radius, height).Shape()

    part = BRepPrimAPI_MakeBox(gp_Pnt(-25, -25, -35), gp_Pnt(25, 25, 0)).Shape()
    if boss:
        part = BRepAlgoAPI_Fuse(part, cylinder(0, 0, 0, 12, 3)).Shape()
    shaft = cylinder(0, 0, 0, 3.5, 27)
    if flat:
        cut = BRepPrimAPI_MakeBox(gp_Pnt(2.75, -5, 4), gp_Pnt(6, 5, 29)).Shape()
        shaft = BRepAlgoAPI_Cut(shaft, cut).Shape()
    if clocking:
        shaft = shifted(shaft, (0, 0, 1), clocking, (0, 0, 0))
    part = BRepAlgoAPI_Fuse(part, shaft).Shape()
    for i, (a, b) in enumerate([(-1, -1), (-1, 1), (1, -1), (1, 1)][:hole_count]):
        x = a * pitch / 2 + bore_offset
        y = b * (pitch / 2 + int(rectangular))
        length = depth + int(asymmetric and i == 1)
        part = BRepAlgoAPI_Cut(part, cylinder(x, y, -length, 1.8, length + 1)).Shape()
    return fit.one_solid(part)


class Matching(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name, "arbitrary.stp")
        self.destination = Path(tmp.name, "results")

    def apply(self, solid):
        fit.write_step(self.source, solid)
        before = fit.digest(self.source)
        try:
            return fit.prepare(self.source, self.destination)
        finally:
            self.assertEqual(fit.digest(self.source), before)

    def reject(self, solid, reason):
        with self.assertRaisesRegex(fit.Rejected, reason):
            self.apply(solid)
        self.assertFalse(self.destination.exists())

    def test_placed_motor(self):
        actual = self.apply(shifted(fixture(), (2, -6, 3), 1.75, (56, -210, 720)))
        self.assertLess(dist(actual["origin"], (56, -210, 720)), fit.EPS)
        for key, value in dict(shaft_radius=3.5, shaft_start=3, shaft_end=27,
                               shaft_flat_x=2.75, shaft_flat_start=4, body_depth=35,
                               hole_radius=1.8, hole_depth=6, hole_pitch=36,
                               boss_radius=12, boss_height=3).items():
            self.assertAlmostEqual(actual[key], value, places=6, msg=key)
        self.assertAlmostEqual(actual["source_volume_mm3"], actual["housing_volume_mm3"] +
                               actual["rotor_volume_mm3"], places=5)
        for name in ("rotor", "housing"):
            path = self.destination / (name + ".step")
            self.assertEqual(actual[name + "_sha256"], fit.digest(path))
        with self.assertRaisesRegex(fit.Rejected, "new directory"):
            fit.prepare(self.source, self.destination)

    def test_changed_pitch_and_clocking(self):
        actual = self.apply(fixture(pitch=40, clocking=pi/2))
        self.assertEqual(actual["hole_pitch"], 40)
        self.assertLess(dist(actual["x_axis"], (0, 1, 0)), fit.EPS)

    def test_modified_receipt(self):
        actual = self.apply(fixture())
        self.assertEqual(fit.verify(self.source, self.destination), actual)
        actual["hole_pitch"] += 1
        (self.destination / "fit.json").write_text(fit.encode(actual), encoding="utf-8")
        with self.assertRaisesRegex(fit.Rejected, "feature record"):
            fit.verify(self.source, self.destination)

    def test_geometric_substitution_with_new_hash(self):
        actual = self.apply(fixture())
        path = self.destination / "rotor.step"
        # Preserve volume and bounds but turn the flat through 180 degrees.
        rotated = shifted(fit.read_step(path), (0, 0, 1), pi, (0, 0, 0))
        fit.write_step(path, rotated)
        actual["rotor_sha256"] = fit.digest(path)
        (self.destination / "fit.json").write_text(fit.encode(actual), encoding="utf-8")
        with self.assertRaisesRegex(fit.Rejected, "round-trip mismatch"):
            fit.verify(self.source, self.destination)

    def test_missing_flat(self):
        self.reject(fixture(flat=False), "shaft flat")

    def test_bad_clocking(self):
        self.reject(fixture(clocking=pi/4), "flat misaligned")

    def test_missing_boss(self):
        self.reject(fixture(boss=False), "locating boss|projecting shaft")

    def test_wrong_pattern(self):
        self.reject(fixture(rectangular=True), "non-square")

    def test_unequal_depth(self):
        self.reject(fixture(asymmetric=True), "unequal bore")

    def test_missing_hole(self):
        self.reject(fixture(hole_count=3), "four circular bores")

    def test_eccentric_bores(self):
        self.reject(fixture(bore_offset=1), "locating boss")

    def test_extra_slot_on_flange(self):
        slot = BRepPrimAPI_MakeBox(gp_Pnt(-3, 19, -2), gp_Pnt(3, 22, 1)).Shape()
        self.reject(BRepAlgoAPI_Cut(fixture(), slot).Shape(), "mounting-face openings")

    def test_two_valid_interfaces_on_one_solid(self):
        motor = fixture()
        opposite = shifted(motor, (1, 0, 0), pi, (0, 0, -70))
        symmetric = fit.one_solid(BRepAlgoAPI_Fuse(motor, opposite).Shape())
        self.reject(symmetric, "ambiguous flange candidates")

    def test_two_distinct_solids(self):
        motor = fixture()
        other = shifted(motor, (1, 0, 0), 0, (100, 0, 0))
        self.reject(BRepAlgoAPI_Fuse(motor, other).Shape(), "multiple solids")


if __name__ == "__main__":
    unittest.main()
