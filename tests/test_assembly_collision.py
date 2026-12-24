"""Analytic clearance checks and insertion-order counterexamples."""
from importlib.util import find_spec
import math
import unittest

from mechrunbook.assembly.collision import check, place, validate

BASIS = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


def pose(x=0, y=0, z=0, rotation=BASIS):
    return [[x, y, z], rotation]


def frame(**poses):
    return {"poses": poses}


class Contract(unittest.TestCase):
    def test_malformed_sequences(self):
        for seq in ([], {"steps": True}, {"steps": 0}, {"steps": 129}, {"steps": 1.5},
                    {"order": ["a", "a"]}, {"order": ["a"]}, {"order": ["a", "q"]},
                    {"after": {"a": ["a"]}}, {"after": {"a": ["b", "b"]}}, {"after": {"q": []}},
                    {"approach": {"a": [0, 0, 0]}}, {"approach": {"a": [1, 2]}},
                    {"approach": {"a": [True, 2, 3]}}, {"approach": {"a": [0, math.inf, 2]}},
                    {"approach": {"a": [0, 0, 1e8]}}, {"unknown": 1}):
            with self.subTest(sequence=seq), self.assertRaises(ValueError):
                validate(["a", "b"], seq, [], 0)

    def test_invalid_contacts_and_clearance(self):
        for pairs in (None, {}, [["a", "b"], ["b", "a"]], [["a", "q"]], [["a", "a"]], [["a"]]):
            with self.subTest(pairs=pairs), self.assertRaises(ValueError):
                validate(["a", "b"], {}, pairs, 0)
        for gap in (-1, True, math.nan, "0"):
            with self.subTest(gap=gap), self.assertRaises(ValueError):
                validate(["a", "b"], {}, [], gap)


@unittest.skipUnless(find_spec("OCP"), "optional OCCT kernel")
class Collision(unittest.TestCase):
    def setUp(self):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        self.cube = BRepPrimAPI_MakeBox(2, 2, 2).Shape()
        self.pair = dict(a=self.cube, b=self.cube)

    def test_contact_exemption_never_permits_overlap(self):
        poses = [frame(a=pose(), b=pose(x)) for x in [2, 2.25, 2.5, 8, 1.5, 0]]
        result = check(self.pair, poses, {}, [], 0.5)
        self.assertEqual([x["classification"] for x in result["pairs"]],
                         ["CONTACT", "CLEARANCE", "GAP", "GAP", "INTERFERENCE", "INTERFERENCE"])
        self.assertEqual([x["frame"] for x in result["issues"]], [0, 1, 4, 5])
        self.assertEqual(result["pairs"][1]["distance_mm"], 0.25)
        self.assertIsNone(result["pairs"][3]["distance_mm"])
        self.assertAlmostEqual(result["pairs"][3]["lower_bound_mm"], 6, places=5)
        exempt = check(self.pair, poses, {}, [["b", "a"]], 0.5)
        self.assertEqual([x["frame"] for x in exempt["issues"]], [4, 5])
        self.assertAlmostEqual(exempt["pairs"][4]["overlap_mm3"], 2)
        self.assertAlmostEqual(exempt["pairs"][5]["overlap_mm3"], 8)
        self.assertFalse(exempt["continuous"])

    def test_point_contact_and_tiny_overlap(self):
        result = check(self.pair, [frame(a=pose(), b=pose(2, 2, 2)),
                                   frame(a=pose(), b=pose(2-0.0001))], {}, [], 0)
        self.assertEqual([x["code"] for x in result["issues"]], ["CONTACT", "INTERFERENCE"])
        self.assertAlmostEqual(result["pairs"][1]["overlap_mm3"], 0.0004)

    def test_inside_a_bore_and_then_in_wall(self):
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder as cylinder
        sleeve = BRepAlgoAPI_Cut(cylinder(6, 10).Shape(), cylinder(4, 10).Shape()).Shape()
        rod = cylinder(1, 6).Shape()
        poses = [frame(rod=pose(x, 0, 2), sleeve=pose()) for x in [0, 3, 5]]
        out = check(dict(rod=rod, sleeve=sleeve), poses, {}, [], 1)
        self.assertEqual(out["pairs"][0]["lower_bound_mm"], 0)
        self.assertAlmostEqual(out["pairs"][0]["distance_mm"], 3)
        self.assertEqual(out["pairs"][1]["classification"], "CONTACT")
        self.assertAlmostEqual(out["pairs"][2]["overlap_mm3"], 6*math.pi)

    def test_world_pose_and_cache(self):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from mechrunbook.solid.kernel import bounds
        bar = BRepPrimAPI_MakeBox(4, 2, 1).Shape()
        quarter = [[0, 1, 0], [-1, 0, 0], [0, 0, 1]]
        self.assertEqual(bounds(place(bar, pose(2, 3, 4, quarter))), [0, 3, 4, 2, 7, 5])
        poses = [frame(a=pose(), b=pose(3)), frame(a=pose(1), b=pose(4)),
                 frame(a=pose(1), b=pose(4, rotation=quarter))]
        out = check(dict(a=bar, b=self.cube), poses, {}, [], 0)
        self.assertEqual(out["cache_hits"], 1)
        self.assertEqual(len(out["pairs"]), 3)
        for row, volume in zip(out["pairs"], [2, 2, 4]):
            self.assertAlmostEqual(row["overlap_mm3"], volume)

    def test_insert_before_blocker(self):
        # b is installed at x=0 from +8. The obstruction a at x=4 must come later.
        poses = [frame(a=pose(4), b=pose())]
        seq = dict(approach={"b": [8, 0, 0]}, steps=4)
        result = check(self.pair, poses, seq, [["a", "b"]], 0)
        self.assertEqual(result["order"], ["b", "a"])
        self.assertEqual(result["sequence"]["unchecked"], ["a"])
        self.assertEqual(result["sequence"]["pair_checks"], 4)
        self.assertEqual(result["sequence"]["blockers"][0]["first_step"], 2)
        self.assertEqual(result["issues"], [])
        bad = check(self.pair, poses, dict(seq, order=["a", "b"]), [["a", "b"]], 0)
        self.assertEqual(bad["issues"][0]["code"], "ORDER_VIOLATION")
        blocked = check(self.pair, poses, dict(seq, after={"b": ["a"]}), [["a", "b"]], 0)
        self.assertEqual(blocked["issues"][0]["code"], "ORDER_CYCLE")
        self.assertEqual(blocked["order"], [])
        sparse = check(self.pair, poses, dict(seq, steps=1), [], 0)
        self.assertFalse(sparse["sequence"]["continuous"])
        self.assertEqual(sparse["sequence"]["blockers"], [])

    def test_order_from_multiple_constraints(self):
        bodies = dict(self.pair, c=self.cube)
        frames = [frame(a=pose(4), b=pose(), c=pose(16))]
        seq = dict(after={"b": ["c"]}, approach={"b": [8, 0, 0]}, steps=2)
        result = check(bodies, frames, seq, [], 0)
        self.assertEqual(result["order"], ["c", "b", "a"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(len(result["pairs"]), 3)
        self.assertEqual(result["sequence"]["pair_checks"], 4)
        with self.assertRaises(ValueError):
            check(bodies, frames*129, seq, [], 0)
