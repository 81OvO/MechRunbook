"""Geometric reference regression on a separate two-dowel tooling coupon."""
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import remodel

BODY = {"contains_mm": [5, 24, 5]}


def point(p):
    return dict(kind="plane", at_mm=p, axis=[0, 0, 1])


def bore(p):
    return dict(kind="hole", at_mm=p)


def coupon(dx=0, dy=0, lifted=False, void=None, thickness=10, shift=0):
    """Exposed pad and a blind service port outside the locating pair."""
    from mechrunbook.solid import kernel as k
    from mechrunbook.remodel.brep import export
    def tube(x, y, z, r, h):
        return k.BRepPrimAPI_MakeCylinder(k.gp_Ax2(k.gp_Pnt(x, y, z), k.gp_Dir(0, 0, 1)), r, h).Shape()
    part = k.BRepPrimAPI_MakeBox(100, 65, thickness).Shape()
    for x in (10, 90):
        part = k.BRepAlgoAPI_Cut(part, tube(x, 10, -1, 3, 12)).Shape()
    part = k.BRepAlgoAPI_Fuse(part, tube(25+dx, 40+dy, thickness, 5, 4)).Shape()
    if lifted:
        raised = k.make(dict(op="box", origin=[49, 34, 10], size=[12, 12, 7]), {})
        part = k.BRepAlgoAPI_Fuse(part, raised).Shape()
    bottom = 15 if lifted else thickness-2
    part = k.BRepAlgoAPI_Cut(part, tube(55, 40, bottom, 2, 3)).Shape()
    if void:
        part = k.BRepAlgoAPI_Cut(part, tube(*void, -1, 3, thickness+2)).Shape()
    if shift:
        part = k.make(dict(op="transform", base="part", shift=[shift, 0, 0]), {"part": part})
    return export([k.one_solid(part)])


@unittest.skipUnless(find_spec("OCP"), "OCCT 8 required")
class FiniteReferences(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.stock = self.write("old.stp", coupon())
        self.seq = 0

    def write(self, name, data):
        (self.root/name).write_bytes(data)
        return dict(file=name, sha256=sha256(data).hexdigest())

    def replace(self, **changes):
        donor = self.write("vendor.stp", coupon(**changes))
        datums = dict(mount=dict(kind="plane", at_mm=[20, 28, 0], axis=[0, 0, -1]),
                      primary=bore([10, 10, 0]), clock=bore([90, 10, 0]))
        return dict(op="replace", part=donor, body=BODY, datums=datums, replacement_datums=datums)

    def build(self, operations, refs=(), failure=None):
        self.seq += 1
        self.out = self.root/str(self.seq)
        req = dict(schema=1, units="mm", source=self.stock, operations=operations)
        if refs:
            req["references"] = [dict(id="r"+str(i), body=BODY, feature=f) for i, f in enumerate(refs)]
        result = remodel.build(req, out=self.out, base_dir=self.root)
        self.assertEqual(result["status"], "FAIL" if failure else "OK", result["issues"])
        if failure:
            self.assertEqual(result["issues"][0]["code"], failure)
            self.assertFalse((self.out/"model.step").exists())
        return result

    def select(self, name, kind):
        fs = remodel.scan(self.root/name)["bodies"][0]["features"]
        if kind == "plane":
            return next(f for f in fs if f["kind"] == "plane" and f["center_mm"][2] == 14)
        return next(f for f in fs if f.get("opening") == "blind")

    def test_disjoint_pads_reject_pick_and_ref_even_when_boxes_overlap(self):
        step = self.replace(dx=8, dy=8)
        old = self.select("old.stp", "plane")
        donor = self.select("vendor.stp", "plane")
        self.assertNotEqual(old["ref"], donor["ref"])
        # Bounding boxes overlap 2 x 2, while the centre gap exceeds both radii combined.
        for sel in (point([25, 40, 14]), dict(ref=old["ref"])):
            result = self.build([step], [sel], "LOST_REFERENCE")
        replay = remodel.verify(self.out, expect_sha256=result["manifest_sha256"])
        self.assertEqual((replay["status"], replay["verified"]), ("FAIL", True))

    def test_automatic_rebind_requires_the_original_pick(self):
        step = self.replace(dx=4)
        old = self.select("old.stp", "plane")
        self.build([step], [point([21, 40, 14])], "LOST_REFERENCE")
        result = self.build([step], [point([25, 40, 14]), dict(ref=old["ref"])])
        repairs = result["history"][0]["reference_repairs"]
        self.assertTrue(all(0 < r["common_area_mm2"] < old["area_mm2"] for r in repairs))
        self.assertEqual(result["readback"]["references"][0]["pick_mm"], [25, 40, 14])

    def test_old_plane_selector_cannot_jump_to_disjoint_pad(self):
        ref = self.select("old.stp", "plane")["ref"]
        operation = dict(op="offset", body=BODY, feature=dict(ref=ref), distance_mm=1)
        self.build([self.replace(dx=8, dy=8), operation], failure="MISSING_FEATURE")
        self.build([self.replace(dx=4), operation])

    def test_pairwise_overlaps_cannot_walk_off_the_original_pad(self):
        old = self.select("old.stp", "plane")
        first = self.replace(dx=6)
        first["part"] = self.write("middle.stp", (self.root/"vendor.stp").read_bytes())
        second = self.replace(dx=12)
        self.build([first, second], [dict(ref=old["ref"])], "LOST_REFERENCE")
        operation = dict(op="offset", body=BODY, feature=dict(ref=old["ref"]), distance_mm=1)
        self.build([first, second, operation], failure="MISSING_FEATURE")

    def test_disjoint_coaxial_blind_ports(self):
        step = self.replace(lifted=True)
        old, donor = (self.select(name, "hole") for name in ("old.stp", "vendor.stp"))
        self.assertNotEqual(old["ref"], donor["ref"])
        self.assertLess(old["ends_mm"][1][2], donor["ends_mm"][0][2])
        self.build([step], [dict(ref=old["ref"])], "LOST_REFERENCE")
        self.build([step], [bore([55, 40, 9])], "LOST_REFERENCE")
        self.build([step], list(step["datums"].values()))

    def test_cut_consumes_an_independent_pick(self):
        enlarge = dict(op="resize", body=BODY, feature=bore([10, 10, 5]), diameter_mm=9)
        self.build([enlarge], [point([13.5, 10, 10])], "LOST_REFERENCE")
        self.build([enlarge], [point([19, 10, 10])])

    def test_secondary_support_cannot_fall_back_to_mount_datum(self):
        step = self.replace(void=[45, 18])
        support = dict(kind="plane", at_mm=[45, 18, 0])
        refs = [step["datums"]["mount"], support]
        result = self.build([step], refs, "LOST_REFERENCE")
        self.assertEqual(remodel.verify(self.out, expect_sha256=result["manifest_sha256"])["status"], "FAIL")
        faces = remodel.scan(self.root/"old.stp")["bodies"][0]["features"]
        old = next(f for f in faces if f["kind"] == "plane" and f["axis"] == [0, 0, -1])
        step["datums"] = dict(step["datums"], mount={"ref": old["ref"]})
        self.build([step], [support], "LOST_REFERENCE")

    def test_only_explicit_mount_pick_can_move_to_local_donor_pick(self):
        step = self.replace(void=[20, 28], shift=37)
        step["replacement_datums"] = dict(mount=dict(kind="plane", at_mm=[77, 28, 0]),
                                          primary=bore([47, 10, 0]), clock=bore([127, 10, 0]))
        first = step["datums"]["mount"]
        result = self.build([step], [first, dict(kind="plane", at_mm=[65, 28, 0])])
        self.assertEqual([r["pick_mm"] for r in result["readback"]["references"]],
                         [[40, 28, 0], [65, 28, 0]])
        self.build([step], [first, dict(kind="plane", at_mm=[21, 28, 0])], "LOST_REFERENCE")

    def test_extra_axial_pick_cannot_slide_to_a_shorter_bore(self):
        step = self.replace(thickness=6)
        self.build([step], [bore([10, 10, 8])], "LOST_REFERENCE")
        result = self.build([step], [bore([10, 10, 4])])
        self.assertEqual(result["readback"]["references"][0]["pick_mm"], [10, 10, 4])

    def test_offset_carries_pick_before_subsequent_cut(self):
        offset = dict(op="offset", body=BODY, feature=point([19, 10, 10]), distance_mm=1)
        enlarge = dict(op="resize", body=BODY, feature=bore([10, 10, 5]), diameter_mm=9)
        result = self.build([offset, enlarge], [point([19, 10, 10])])
        self.assertEqual(result["readback"]["references"][0]["pick_mm"], [19, 10, 11])
        self.build([offset, enlarge], [point([13.5, 10, 10])], "LOST_REFERENCE")
