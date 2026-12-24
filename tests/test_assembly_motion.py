"""Analytic kinematic controls. These tests need no geometry kernel."""
from copy import deepcopy
from math import dist, sqrt
import unittest

from mechrunbook.assembly.motion import solve


BASE = dict(id="base", part="Base", parent=None)
TURN = dict(id="theta", part="Rod", parent="base",
            joint=dict(type="turn", axis=[0, 0, 2], limits=[-360, 360]))
SLIDE = dict(id="x", part="Car", parent="base", joint=dict(type="slide", axis=[2, 0, 0]))
PAIR = [BASE, TURN, SLIDE]
SCREW = dict(terms={"x": 360, "theta": -5}, rhs=720)


def codes(report):
    return [issue["code"] for issue in report["issues"]]


class Placement(unittest.TestCase):
    def test_static_unsorted_repeated_part(self):
        post = dict(id="post", part="Rod", parent="base", xyz=[1, 0, 0])
        tip = dict(id="tip", part="Rod", parent="post", xyz=[0, 0, 6])
        root = dict(BASE, xyz=[4, 5, 6], basis=[[0, 1, 0], [-1, 0, 0], [0, 0, 1]])
        result = solve([tip, root, post], [], {}, 0)
        self.assertEqual(result["node_order"], ["base", "post", "tip"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["frames"][0]["poses"]["tip"], [[4, 6, 12], root["basis"]])
        self.assertEqual(result["frames"][0]["q"], {})

    def test_parent_space_pivot_and_moving_slide(self):
        root = dict(BASE, xyz=[4, 0, 3], basis=[[0, 0, 1], [1, 0, 0], [0, 1, 0]])
        arm = dict(TURN, xyz=[7, 2, 0], joint=dict(TURN["joint"], pivot=[2, 2, 0]))
        car = dict(SLIDE, parent="theta", xyz=[-1, 2, 3])
        tip = dict(id="tip", part="Tip", parent="x", xyz=[1, 1, 1])
        result = solve([tip, arm, root, car], [], {"theta": [90], "x": [8]}, 2)
        poses = result["frames"][0]["poses"]
        self.assertEqual(poses["theta"][0], [11, 0, 5])
        self.assertEqual(poses["x"][0], [18, 3, 3])
        self.assertEqual(poses["tip"], [[19, 4, 2], [[1, 0, 0], [0, 0, -1], [0, 1, 0]]])

    def test_turn_default_pivot_and_non_axial_rotation(self):
        arm = dict(TURN, xyz=[8, 3, 4], joint=dict(type="turn", axis=[1, 1, 1]))
        result = solve([BASE, arm], [], {"theta": [120, -120, 360]}, 1)
        for frame, axis in zip(result["frames"], ([0, 1, 0], [0, 0, 1], [1, 0, 0])):
            origin, basis = frame["poses"]["theta"]
            self.assertEqual(origin, arm["xyz"])
            self.assertLess(dist(basis[0], axis), 1e-12)

    def test_parent_frame_joint_axis_is_not_rotated_by_local_basis(self):
        car = dict(SLIDE, basis=[[0, 1, 0], [0, 0, 1], [1, 0, 0]],
                   joint=dict(type="slide", axis=[-1, 0, 1]))
        origin, _ = solve([BASE, car], [], {"x": [sqrt(2)]}, 1)["frames"][0]["poses"]["x"]
        self.assertLess(dist(origin, [-1, 0, 1]), 1e-12)


class Mobility(unittest.TestCase):
    def test_screw_lead_offset_and_inverse_drive(self):
        src = deepcopy(PAIR)
        report = solve(src, [SCREW], {"theta": [-360, -180, 0, 90, 360]}, 1)
        self.assertEqual(src, PAIR)
        self.assertEqual(report["issues"], [])
        self.assertEqual((report["rank"], report["dof"], report["remaining_dof"]), (1, 1, 0))
        travel = [frame["q"]["x"] for frame in report["frames"]]
        self.assertEqual(travel, [-3, -.5, 2, 3.25, 7])
        self.assertEqual(report["frames"], solve(PAIR, [SCREW], {"x": travel}, 1)["frames"])
        self.assertEqual(report["unlimited"], ["x"])

    def test_fully_constrained_affine_chain(self):
        nodes = PAIR + [dict(SLIDE, id="y")]
        relations = [dict(terms=dict(x=1, y=2), rhs=14),
                     dict(terms=dict(y=1, theta=-.1), rhs=-1),
                     dict(terms=dict(theta=1, x=2), rhs=50)]
        report = solve(nodes, relations, {}, 0)
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["frames"][0]["q"], dict(x=10, y=2, theta=30))

    def test_decimal_dependence_without_tolerance(self):
        rows = [dict(terms=dict(x=.1, theta=-.3), rhs=.7),
                dict(terms=dict(x=1, theta=-3), rhs=7)]
        report = solve(PAIR, rows, {"theta": [4]}, 1)
        self.assertEqual(codes(report), ["REDUNDANT_RELATION"])
        self.assertEqual(report["redundant_relations"], [1])
        self.assertEqual(report["frames"][0]["q"]["x"], 19)
        rows[1]["rhs"] = 7.0000000001
        failed = solve(PAIR, rows, {"theta": [4]}, 1)
        self.assertEqual(codes(failed), ["INCONSISTENT_RELATION"])
        self.assertEqual((failed["rank"], failed["augmented_rank"]), (1, 2))
        self.assertEqual(failed["frames"], [])

    def test_rank_shortfall_and_mismatch(self):
        report = solve(PAIR, [SCREW], {}, 0)
        self.assertEqual(codes(report), ["DOF_MISMATCH", "UNDERDRIVEN"])
        self.assertEqual(report["remaining_dof"], 1)
        self.assertEqual(report["frames"], [])

    def test_dependent_drives_can_still_leave_a_free_motion(self):
        nodes = PAIR + [dict(SLIDE, id="y")]
        report = solve(nodes, [SCREW], {"theta": [0], "x": [2]}, 2)
        self.assertEqual(codes(report), ["OVERDRIVEN", "UNDERDRIVEN"])
        self.assertEqual(report["issues"][1]["free_joints"], ["y"])
        self.assertEqual(report["frames"], [])

    def test_overdrive_and_conflict_all_or_none(self):
        good = solve(PAIR, [SCREW], {"theta": [0, 180], "x": [2, 4.5]}, 1)
        self.assertEqual(codes(good), ["OVERDRIVEN"])
        self.assertEqual(len(good["frames"]), 2)
        bad = solve(PAIR, [SCREW], {"theta": [0, 180], "x": [2, 4.6]}, 1)
        self.assertEqual(codes(bad), ["OVERDRIVEN", "DRIVE_CONFLICT"])
        self.assertEqual(bad["issues"][-1]["frames"], [1])
        self.assertEqual(bad["frames"], [])

    def test_limits_preserved_at_and_beyond_both_ends(self):
        report = solve(PAIR, [SCREW], {"theta": [-361, -360, 360, 361]}, 1)
        self.assertEqual(codes(report), ["LIMIT", "LIMIT"])
        self.assertEqual([issue["frame"] for issue in report["issues"]], [0, 3])
        self.assertEqual(report["frames"][-1]["q"]["theta"], 361)
        self.assertEqual(report["frames"][-1]["q"]["x"], 2 + 361*5/360)


class InputChecks(unittest.TestCase):
    def test_reject_bad_tree_or_joint(self):
        for nodes in [[], [BASE, BASE], [BASE, dict(TURN, parent=None)],
                      [BASE, dict(SLIDE, parent="x")], [BASE, dict(SLIDE, parent="z")],
                      [BASE, dict(SLIDE, parent="theta"), dict(TURN, parent="x")],
                      [dict(BASE, joint=SLIDE["joint"])], [dict(BASE, junk=True)],
                      [dict(BASE, basis=[[1, 0, 0], [0, 1, 0], [0, 0, -1]])],
                      [dict(BASE, basis=[[1, 0, 0], [1e-5, 1, 0], [0, 0, 1]])],
                      [BASE, dict(SLIDE, joint=dict(SLIDE["joint"], pivot=[1, 0, 0]))],
                      [BASE, dict(SLIDE, joint=dict(SLIDE["joint"], limits=[10, 0]))],
                      [BASE, dict(TURN, joint=dict(TURN["joint"], axis=[0, 0, 0]))]]:
            with self.subTest(nodes=nodes), self.assertRaises(ValueError):
                solve(nodes, [], {}, 0)

    def test_reject_bad_drives_and_relations(self):
        for drives in ({"z": [1]}, {"theta": []}, {"x": [True]}, {"x": [float("nan")]},
                       {"x": [0]*129}, {"x": 1}, {"base": [0]}, {"theta": [90], "x": [1, 2]}):
            with self.subTest(drives=drives), self.assertRaises(ValueError):
                solve(PAIR, [], drives, 2)
        for relation in (dict(terms={"x": 0}, rhs=0), dict(terms={"unknown": 1}, rhs=0),
                         dict(terms={"x": 1}, rhs="3"), dict(SCREW, extra=False), dict(terms={})):
            with self.subTest(relation=relation), self.assertRaises(ValueError):
                solve(PAIR, [relation], {}, 2)
        with self.assertRaises(ValueError):
            solve(PAIR, [], {}, True)
