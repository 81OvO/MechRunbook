"""Analytic and finite-difference checks of the sampled spatial solver."""
from copy import deepcopy
from hashlib import sha256
import json
from math import cos, nextafter, pi, sin, sqrt
from pathlib import Path
import unittest

try:
    import numpy as np
except ImportError:
    np = None

from mechrunbook import __version__
from mechrunbook.spatial import solve


ROOT = Path(__file__).resolve().parents[1]
ZERO = [0, 0, 0]
X, Y, Z = [1, 0, 0], [0, 1, 0], [0, 0, 1]


def sample(name):
    return json.loads((ROOT / "examples/spatial" / (name + ".json")).read_bytes())


def point(body, offset=ZERO):
    return {"body": body, "point_m": offset}


def joint(key, parent, kind, axis, origin=ZERO, **kwargs):
    return dict(id=key, parent=parent, child=key, type=kind, origin_m=origin, axis=axis,
                limits=[-4, 4], **kwargs)


def request(joints, frames, **kwargs):
    return dict(schema=1, units=dict(length="m", angle="rad", time="s"),
                joints=joints, frames=frames, **kwargs)


def rotation(axis, angle):
    # Unit-quaternion multiplication in components, independent of the solver.
    w = cos(angle / 2)
    x, y, z = np.array(axis) * sin(angle / 2)
    return np.array([
        [1 - 2*y*y - 2*z*z, 2*(x*y - z*w), 2*(x*z + y*w)],
        [2*(x*y + z*w), 1 - 2*x*x - 2*z*z, 2*(y*z - x*w)],
        [2*(x*z - y*w), 2*(y*z + x*w), 1 - 2*x*x - 2*y*y],
    ])


@unittest.skipIf(np is None, "NumPy is optional")
class SpatialMechanisms(unittest.TestCase):
    def test_unordered_tree_local_axes_fixed_body_and_binding(self):
        axis = [2/3, -2/3, 1/3]
        base = rotation(Y, 0.8)
        mount = rotation(X, -0.35)
        slide = joint("slide", "tilt", "P", Y, [0.2, 0.1, 0], rotation=mount.tolist())
        tilt = joint("tilt", "world", "R", axis, [1, 0, 0], rotation=base.tolist())
        fixed = dict(id="flange", parent="slide", child="tool", type="fixed", origin_m=[0, 0, 0.15])
        data = request([fixed, slide, tilt], [dict(time_s=0, given={"tilt": -0.9, "slide": -0.23})])
        before = deepcopy(data)
        report = solve(data)
        self.assertEqual(data, before)
        self.assertEqual(report["status"], "SOLVED")
        self.assertEqual(report["joint_ids"], ["slide", "tilt"])
        self.assertEqual(report["version"], __version__)
        raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
        self.assertEqual(report["input_sha256"], sha256(raw).hexdigest())
        self.assertFalse(report["engineering_release"] or report["safety_release"] or report["continuous_check"])
        self.assertEqual(report["native_status"], "NOT_RUN")
        frame = report["frames"][0]
        self.assertEqual(frame["q"], data["frames"][0]["given"])
        self.assertEqual(set(frame["poses"]), {"world", "tool", "slide", "tilt"})
        orientation = base @ rotation(axis, -0.9)
        expected = [1, 0, 0] + orientation @ ([0.2, 0.1, 0] + mount @ [0, -0.23, 0.15])
        tip = frame["poses"]["tool"]
        np.testing.assert_allclose(tip["origin_m"], expected, atol=2e-15)
        np.testing.assert_allclose(tip["rotation"], orientation @ mount, atol=2e-15)
        tip["origin_m"][0] = 9
        self.assertNotEqual(solve(data)["frames"][0]["poses"]["tool"]["origin_m"][0], 9)
        json.dumps(report, allow_nan=False)

    def test_mixed_spatial_closed_chain_forward_inverse_and_return(self):
        data = sample("good")
        report = solve(data)
        self.assertEqual(report["status"], "SOLVED")
        self.assertEqual(len(report["frames"]), 5)
        self.assertEqual([f["selected_seed"] for f in report["frames"]], [1, -1, -1, -1, -1])
        poses = [[0.02, -0.025, 0.5, 0.1, -0.2], [0.029, -0.02, 0.51, 0.2, -0.1],
                 [0.05, -0.01, 0.52, 0.28, 0.05]]
        centers = np.array([[0.265, 0.032], [-0.154, 0.254], [-0.178, -0.199]])
        lengths = np.array([0.52, 0.52, 0.535])
        for i, frame in enumerate(report["frames"]):
            x, y, z, yaw, pitch = poses[min(i, 4-i)]
            horizontal = np.array([x, y]) - centers
            rise = np.sqrt(lengths**2 - np.sum(horizontal**2, axis=1))
            h = z - rise
            expected = [*h, x, y, z, yaw, pitch]
            np.testing.assert_allclose([frame["q"][k] for k in "uvwxyz"] +
                                       [frame["q"]["yaw"], frame["q"]["pitch"]], expected, atol=5e-13, rtol=0)
            units = np.column_stack((horizontal, rise)) / lengths[:, None]
            full = np.column_stack((-np.diag(units[:, 2]), units, np.zeros((3, 2))))
            singular_values = np.linalg.svd(full, compute_uv=False)
            np.testing.assert_allclose(frame["ranks"]["closure"]["singular_values"],
                                       singular_values, atol=5e-13, rtol=0)
            self.assertEqual(frame["ranks"]["closure"]["rank"], 3)
            self.assertEqual(frame["ranks"]["passive"]["rank"], 3)
            self.assertEqual(frame["ranks"]["task"]["rank"], 5 if i == 2 else 0)
            self.assertEqual(frame["monitors"][0]["rank"], 5)
            self.assertGreater(frame["monitors"][0]["margin"], 0.47)
            self.assertEqual(frame["mobility"], 5)
            self.assertEqual(frame["redundancy"], 0)
            self.assertEqual(frame["branches"][0]["sign"], 1)
            self.assertLess(frame["max_error_m"], 1e-12)
            self.assertLess(frame["max_error_rad"], 1e-12)
            tool = frame["poses"]["tip"]
            arm = 0.055 + 0.1*cos(pitch) + 0.03*sin(pitch)
            np.testing.assert_allclose(tool["origin_m"], [x + arm*cos(yaw), y + arm*sin(yaw),
                                       z + 0.06 - 0.1*sin(pitch) + 0.03*cos(pitch)], atol=5e-13, rtol=0)
            np.testing.assert_allclose(tool["rotation"], rotation(Z, yaw) @ rotation(Y, pitch),
                                       atol=5e-13, rtol=0)
        self.assertAlmostEqual(report["frames"][1]["interval_speed"]["pitch"], 0.5)
        self.assertAlmostEqual(report["frames"][3]["interval_speed"]["pitch"], -0.75)

    def test_assembly_modes_are_reflections_and_both_close(self):
        data = sample("good")
        data["frames"] = data["frames"][:1]
        upper = solve(data)["frames"][0]
        self.assertEqual(upper["attempts"][0]["diagnostics"], ["branch_mismatch"])
        self.assertLess(upper["attempts"][0]["max_error_m"], 1e-12)
        data["branches"][0]["sign"] = -1
        lower = solve(data)["frames"][0]
        self.assertEqual(lower["status"], "SOLVED")
        a, b, c = np.array([[0.265, 0.032, upper["q"]["u"]], [-0.154, 0.254, upper["q"]["v"]],
                            [-0.178, -0.199, upper["q"]["w"]]])
        normal = np.cross(b-a, c-a)
        p = np.array([0.02, -0.025, 0.5])
        reflection = p - 2*normal*((p-a) @ normal)/(normal @ normal)
        np.testing.assert_allclose(lower["poses"]["carriage"]["origin_m"], reflection, atol=1e-13, rtol=0)
        data["branches"][0]["c"] = data["branches"][0]["b"]
        degenerate = solve(data)["frames"][0]
        self.assertIn("branch_mismatch", degenerate["diagnostics"])
        self.assertEqual(degenerate["branches"][0]["sign"], 0)

    def test_coincident_closure_tracks_a_spatial_crank(self):
        axis = [1/3, 2/3, 2/3]
        joints = [joint("a", "world", "R", axis, [0.2, -0.1, 0.3]),
                  joint("x", "world", "P", X), joint("y", "x", "P", Y),
                  joint("z", "y", "P", Z)]
        link = dict(id="socket", type="coincident", a=point("a", [0.1, 0, 0.12]), b=point("z"))
        data = request(joints, [dict(time_s=i, given={"a": angle}) for i, angle in enumerate([0.1, 0.8, 1.3])],
                       constraints=[link], monitors=[dict(id="path", body="z", type="position", expected_rank=1)])
        report = solve(data)
        self.assertEqual(report["status"], "SOLVED")
        for frame in report["frames"]:
            p = [0.2, -0.1, 0.3] + rotation(axis, frame["q"]["a"]) @ [0.1, 0, 0.12]
            np.testing.assert_allclose([frame["q"][k] for k in "xyz"], p, atol=1e-14, rtol=0)
            self.assertEqual(frame["ranks"]["passive"]["rank"], 3)
            self.assertEqual(frame["monitors"][0]["rank"], 1)
            self.assertEqual(len(frame["residuals"][0]["residual_m"]), 3)

    def test_all_given_monitor_projects_out_closure_and_checks_local_point(self):
        data = request([joint("a", "world", "R", Z)], [dict(time_s=0, given={"a": 0.2})],
                       monitors=[dict(id="tip", body="a", point_m=[0.3, 0, 0],
                                      type="position", expected_rank=1),
                                 dict(id="axis", body="a", type="orientation", expected_rank=1)],
                       options=dict(length_scale_m=0.5))
        frame = solve(data)["frames"][0]
        self.assertEqual(frame["status"], "SOLVED")
        self.assertAlmostEqual(frame["monitors"][0]["margin"], 0.6)
        self.assertAlmostEqual(frame["monitors"][1]["margin"], 1.0)
        data["monitors"][0]["point_m"] = [0, 0, 0.3]
        self.assertIn("monitor_rank", solve(data)["diagnostics"])

    def test_redundant_seven_axis_tcp_inverse(self):
        data = sample("redundant")
        frame = solve(data)["frames"][0]
        self.assertEqual(frame["status"], "SOLVED")
        self.assertEqual(frame["ranks"]["task"]["rank"], 6)
        self.assertEqual(frame["redundancy"], 1)
        self.assertAlmostEqual(frame["q"]["x"], 0.3)
        self.assertAlmostEqual(frame["q"]["y"], -0.08)
        self.assertAlmostEqual(frame["q"]["z"], 0.4)
        t = data["frames"][0]["targets"][0]
        np.testing.assert_allclose(frame["poses"]["tip"]["rotation"], t["rotation"], atol=1e-13)
        np.testing.assert_allclose(frame["poses"]["tip"]["origin_m"], t["position_m"], atol=1e-13)
        del data["allow_redundancy"]
        self.assertIn("redundancy", solve(data)["diagnostics"])
        data["frames"][0]["given"] = {"spin": 0.1}
        result = solve(data)
        self.assertEqual(result["status"], "SOLVED")
        self.assertEqual(result["frames"][0]["redundancy"], 0)

    def test_half_turn_and_nearby_rotations_behind_one_sided_stops(self):
        axis = [2/3, 1/3, -2/3]
        for q in [pi, -pi, pi - 1e-7, pi + 1e-7, -pi - 1e-8, 1e-8]:
            with self.subTest(angle=q):
                j = joint("j", "world", "R", axis)
                j["limits"] = [0, 4] if q > 0 else [-4, 0]
                target = dict(id="turn", body="j", rotation=rotation(axis, q).tolist())
                data = request([j], [dict(time_s=0, targets=[target])], seed={"j": 0})
                result = solve(data)
                self.assertEqual(result["status"], "SOLVED")
                self.assertAlmostEqual(result["frames"][0]["q"]["j"], q, places=11)

    def test_position_and_rotation_search_jacobian_matches_differences(self):
        from mechrunbook.spatial.geometry import evaluate
        from mechrunbook.spatial.model import parse
        data = sample("good")
        data["frames"][2]["targets"][0]["point_m"] = [0.01, -0.04, 0.15]
        model = parse(data)
        frame = model.frames[2]
        q = np.array([0.02, 0.12, 0.08, 0.04, -0.05, 0.46, -0.65, 1.1])
        step = 1e-6
        def residual(q):
            return evaluate(model, frame, q, np.ones(len(q)))
        numerical = np.column_stack([(residual(q + d).errors - residual(q - d).errors) / (2*step)
                                     for d in np.eye(len(q)) * step])
        np.testing.assert_allclose(residual(q).jacobian, numerical, atol=5e-10, rtol=0)


@unittest.skipIf(np is None, "NumPy is optional")
class SpatialDiagnostics(unittest.TestCase):
    def test_unreachable_bound_stops_and_retains_failed_frame(self):
        data = sample("bad")
        data["frames"].append(dict(time_s=2, given={"azimuth": 0.2, "elevation": 0.3}))
        report = solve(data)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["requested_frames"], 3)
        self.assertEqual(report["failed_index"], 1)
        self.assertEqual(len(report["frames"]), 2)
        f = report["frames"][-1]
        self.assertIn("outside_reach", f["diagnostics"])
        self.assertIn("residual_exceeded", f["diagnostics"])
        self.assertGreaterEqual(f["max_error_m"], sqrt(0.6**2 + 0.02**2 + 0.1**2) - 0.5)
        self.assertEqual(f["outside_reach"], [{"source": "target", "id": "reach"}])

    def test_coincident_distance_endpoint_is_nondifferentiable(self):
        data = request([joint("p", "world", "P", X)], [dict(time_s=0, given={"p": 0.0})],
                       constraints=[dict(id="rod", type="distance", a=point("p"),
                                         b=point("world"), length_m=1e-10)])
        f = solve(data)["frames"][0]
        self.assertEqual(f["status"], "FAIL")
        self.assertIn("degenerate_distance", f["diagnostics"])
        self.assertEqual(f["degenerate_distances"], ["rod"])
        self.assertLess(f["max_error_m"], 1e-9)

    def test_dependent_closure_rows_require_declared_rank_and_all_residuals(self):
        first = dict(id="one", type="distance", a=point("p"), b=point("world"), length_m=1.0)
        data = request([joint("p", "world", "P", X)], [dict(time_s=0, given={"p": 1.0})],
                       constraints=[first, {**first, "id": "two"}])
        self.assertIn("closure_rank", solve(data)["diagnostics"])
        data["expected_closure_rank"] = 1
        self.assertEqual(solve(data)["status"], "SOLVED")
        data["constraints"][1]["length_m"] = 0.8
        self.assertIn("residual_exceeded", solve(data)["diagnostics"])

    def test_tangent_closure_loses_passive_rank_but_keeps_global_rank(self):
        joints = [joint("x", "world", "P", X), joint("y", "world", "P", Y)]
        data = request(joints, [dict(time_s=0, given={"y": 1})],
                       constraints=[dict(id="rod", type="distance", a=point("x"),
                                         b=point("y"), length_m=1.0)])
        f = solve(data)["frames"][0]
        self.assertEqual(f["status"], "FAIL")
        self.assertEqual(f["ranks"]["closure"]["rank"], 1)
        self.assertEqual(f["ranks"]["passive"]["rank"], 0)
        self.assertIn("passive_rank", f["diagnostics"])
        self.assertEqual(f["max_error_m"], 0.0)

    def test_zero_residual_singular_target_and_near_singular_monitor(self):
        data = sample("singular")
        f = solve(data)["frames"][0]
        self.assertEqual(f["status"], "FAIL")
        self.assertEqual(f["max_error_m"], 0.0)
        self.assertIn("task_rank", f["diagnostics"])
        self.assertEqual(f["ranks"]["task"]["rank"], 1)
        data["frames"] = [dict(time_s=0, given=dict(azimuth=0.2, elevation=1e-5))]
        data["monitors"] = [dict(id="xy", body="tip", type="position", expected_rank=2)]
        f = solve(data)["frames"][0]
        self.assertEqual(f["monitors"][0]["rank"], 2)
        self.assertIn("monitor_near_singular", f["diagnostics"])
        data["frames"][0]["given"]["elevation"] = 0.6
        self.assertEqual(solve(data)["status"], "SOLVED")

    def test_point_target_at_singularity_is_refined_from_a_regular_seed(self):
        data = sample("singular")
        data["seed"] = {"azimuth": 0.3, "elevation": -0.9}
        report = solve(data)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(set(report["diagnostics"]) & {"task_rank", "task_near_singular"})

    def test_unknown_reach_stall_and_iteration_cap_are_unverified(self):
        data = request([joint("p", "world", "P", X)],
                       [dict(time_s=0, targets=[dict(id="off", body="p", position_m=[0, 0.3, 0])])])
        report = solve(data)
        self.assertEqual(report["status"], "UNVERIFIED")
        self.assertIn("stalled", report["diagnostics"])
        self.assertNotIn("outside_reach", report["diagnostics"])
        data = sample("good")
        data["options"] = {"max_iterations": 1}
        report = solve(data)
        self.assertEqual(report["status"], "UNVERIFIED")
        self.assertIn("iteration_limit", report["diagnostics"])

    def test_free_stop_is_distinct_from_prescribed_violation(self):
        j = joint("p", "world", "P", X)
        j["limits"] = [-1, 3]
        data = request([j], [dict(time_s=0, targets=[dict(id="off", body="p", position_m=[-2, 0, 0])])])
        f = solve(data)["frames"][0]
        self.assertEqual(f["status"], "UNVERIFIED")
        self.assertIn("search_at_limit", f["diagnostics"])
        self.assertEqual(f["q"]["p"], -1)
        data["frames"] = [dict(time_s=0, given={"p": -2})]
        f = solve(data)["frames"][0]
        self.assertEqual(f["status"], "FAIL")
        self.assertIn("joint_limit", f["diagnostics"])
        self.assertEqual(f["q"]["p"], -2)
        self.assertEqual(f["limit_margin"]["p"], -1)

    def test_sampled_steps_secants_and_unwrapped_turns(self):
        data = sample("limits")
        f = solve(data)["frames"][-1]
        self.assertEqual(f["status"], "FAIL")
        self.assertEqual(set(f["diagnostics"]), {"speed_limit", "step_limit"})
        self.assertAlmostEqual(f["q_step"]["slide"], 0.18)
        self.assertAlmostEqual(f["interval_speed"]["slide"], 1.8)
        self.assertAlmostEqual(f["speed_margin"]["slide"], -1)
        self.assertAlmostEqual(f["step_margin"]["slide"], -0.03)
        data = request([joint("r", "world", "R", Z, max_step=0.1)],
                       [dict(time_s=0, given={"r": pi}), dict(time_s=1, given={"r": -pi})])
        report = solve(data)
        self.assertEqual(report["diagnostics"], ["step_limit"])
        self.assertAlmostEqual(report["frames"][1]["q_step"]["r"], -2*pi)

    def test_interval_decimal_boundary_preserves_original_margin(self):
        j = joint("j", "world", "P", X, max_step=0.1, max_speed=1)
        j["limits"] = [0, 1]
        data = request([j], [dict(time_s=i/10, given={"j": i/10}) for i in range(6)])
        report = solve(data)
        self.assertEqual(report["status"], "SOLVED")
        f = report["frames"][4]
        self.assertGreater(f["q_step"]["j"], 0.1)
        self.assertEqual(f["step_margin"]["j"], 0)
        self.assertEqual(f["roundoff_adjustments"][0]["criterion"], "step")
        self.assertLess(f["roundoff_adjustments"][0]["raw_margin"], 0)
        data["frames"] = [dict(time_s=i/10, given={"j": i/8}) for i in range(6)]
        j["max_step"], j["max_speed"] = 0.125, 1.25
        report = solve(data)
        self.assertEqual(report["status"], "SOLVED")
        self.assertTrue(any(f["roundoff_adjustments"] for f in report["frames"]))

    def test_one_ulp_real_overshoot_still_fails(self):
        j = joint("j", "world", "P", X, max_step=0.1, max_speed=0.1)
        j["limits"] = [0, 0.1]
        data = request([j], [dict(time_s=0, given={"j": 0}),
                             dict(time_s=1, given={"j": nextafter(0.1, 1)})])
        report = solve(data)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(set(report["diagnostics"]), {"joint_limit", "step_limit", "speed_limit"})
        self.assertEqual(report["frames"][1]["roundoff_adjustments"], [])

    def test_decimal_steps_after_large_offsets_and_reverse(self):
        for a, b, step in [(4.1, 4.2, 0.1), (4.02, 4.04, 0.02), (50.01, 50.02, 0.01)]:
            for start, stop in ((a, b), (b, a)):
                with self.subTest(start=start, stop=stop):
                    j = joint("j", "world", "P", X, max_step=step, max_speed=1)
                    j["limits"] = [0, 100]
                    data = request([j], [dict(time_s=a, given={"j": start}),
                                         dict(time_s=b, given={"j": stop})])
                    f = solve(data)["frames"][1]
                    self.assertEqual(f["status"], "SOLVED")
                    self.assertEqual(f["step_margin"]["j"], 0)
                    self.assertEqual(f["speed_margin"]["j"], 0)
                    self.assertTrue(f["roundoff_adjustments"])

    def test_binary_cancellation_cannot_mask_a_decimal_violation(self):
        j = joint("j", "world", "P", X, max_step=0.1, max_speed=0.1)
        data = request([j], [dict(time_s=0, given={"j": -1e-18}), dict(time_s=1, given={"j": 0.1})])
        f = solve(data)["frames"][1]
        self.assertEqual(f["q_step"]["j"], 0.1)
        self.assertEqual(f["step_margin"]["j"], -1e-18)
        self.assertEqual(set(f["diagnostics"]), {"step_limit", "speed_limit"})
        self.assertEqual(f["roundoff_adjustments"][0]["raw_margin"], 0)
        j["max_speed"] = 1
        data["frames"] = [dict(time_s=50.01, given={"j": 0}),
                          dict(time_s=50.02, given={"j": 0.010000000000001})]
        f = solve(data)["frames"][1]
        self.assertLess(f["interval_speed"]["j"], 1)
        self.assertEqual(f["diagnostics"], ["speed_limit"])
        self.assertLess(f["speed_margin"]["j"], 0)

    def test_redundant_solve_leaves_an_active_stop(self):
        a = joint("a", "world", "P", X)
        a["limits"] = [0, 1]
        b = joint("b", "a", "P", X)
        data = request([a, b], [dict(time_s=0, expected_task_rank=1, targets=[
            dict(id="reach", body="b", position_m=[-0.5, 0, 0])])],
            seed={"a": 0, "b": 0}, allow_redundancy=True)
        result = solve(data)
        self.assertEqual(result["status"], "SOLVED")
        self.assertAlmostEqual(result["frames"][0]["q"]["a"], 0.0)
        self.assertAlmostEqual(result["frames"][0]["q"]["b"], -0.5)

    def test_floating_point_resolution_and_fixed_only(self):
        base = dict(id="base", parent="world", child="plate", type="fixed", origin_m=[1e6, 0, 0])
        data = request([base], [dict(time_s=0, targets=[
            dict(id="reach", body="plate", point_m=[1e-11, 0, 0], position_m=[1e6, 0, 0])])],
            options={"tolerance_m": 1e-12})
        result = solve(data)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertIn("resolution_limited", result["diagnostics"])
        data["frames"] = [dict(time_s=0)]
        f = solve(data)["frames"][0]
        self.assertEqual(f["status"], "SOLVED")
        self.assertEqual(f["q"], {})


@unittest.skipIf(np is None, "NumPy is optional")
class SpatialValidation(unittest.TestCase):
    def test_combined_report_and_search_budgets(self):
        data = sample("good")
        self.assertEqual(solve(data)["budget"]["upper_bounds"]["poses"], 50)
        data["joints"].append(dict(id="extra", parent="world", child="base",
                                   type="fixed", origin_m=ZERO))
        data["frames"] = [dict(time_s=i) for i in range(10000)]
        with self.assertRaisesRegex(ValueError, "budget poses"):
            solve(data)
        data = sample("redundant")
        data["frames"] = [dict(time_s=i) for i in range(2000)]
        data["seeds"] = [{}] * 16
        with self.assertRaisesRegex(ValueError, "budget attempts"):
            solve(data)
        data = sample("good")
        data["frames"] = [dict(time_s=i) for i in range(2000)]
        data["options"] = {"max_iterations": 500}
        with self.assertRaisesRegex(ValueError, "budget iteration_slots"):
            solve(data)

    def test_validate_all_frames_before_computing_even_after_failure(self):
        for frame in [dict(time_s=1), dict(time_s=2, given={"absent": 0.1}),
                      dict(time_s=2, given={"azimuth": True}),
                      dict(time_s=2, targets=[dict(id="s", body="world", position_m=ZERO)]),
                      dict(time_s=2, status="SOLVED")]:
            with self.subTest(frame=frame):
                data = sample("bad")
                data["frames"].append(frame)
                with self.assertRaises(ValueError):
                    solve(data)

    def test_minimum_sample_interval_uses_decimal_endpoints(self):
        data = request([joint("x", "world", "P", X)],
                       [dict(time_s=0.2, given={"x": 0}), dict(time_s=0.200000000001, given={"x": 0})])
        self.assertEqual(solve(data)["status"], "SOLVED")
        data["frames"][1]["time_s"] = nextafter(0.200000000001, 0)
        with self.assertRaises(ValueError):
            solve(data)

    def test_header_options_unknown_fields_and_bounds(self):
        invalid = [None, [], {}, 1]
        for key, value in [
                ("schema", True), ("schema", 2), ("units", {"length": "mm", "angle": "rad", "time": "s"}),
                ("native_status", "PASS"), ("allow_redundancy", 1), ("expected_closure_rank", -1),
                ("joints", []), ("frames", []), ("seeds", [None]), ("seeds", [{}] * 17),
                ("seed", {"x": -40}), ("seed", {"flange": 0}), ("seed", {"y": 1e-310}),
                ("options", {"tolerance_m": 0}), ("options", {"tolerance_rad": 1}),
                ("options", {"max_iterations": True}), ("options", {"rank_tolerance": 1e-4}),
                ("options", {"length_scale_m": float("nan")}), ("options", {"fake": 9})]:
            invalid.append({**sample("good"), key: value})
        for i, data in enumerate(invalid):
            with self.subTest(i=i), self.assertRaises(ValueError):
                solve(data)

    def test_joint_tree_limits_and_malformed_coordinates(self):
        for key, value in [
                ("type", "ball"), ("axis", [0, 0, 0]), ("axis", [True, 0, 0]), ("axis", [0, 0, 2]),
                ("axis", [0, 0]), ("origin_m", [1, 0, float("inf")]), ("origin_m", [-10**500, 0, 0]),
                ("rotation", [X, Y, [0, 0, -1]]), ("rotation", [X, Y, [0, 0, 1.01]]),
                ("rotation", [X, X, Z]), ("limits", [1, 1]), ("limits", [1, -1]), ("limits", [0, True]),
                ("limits", [0, float("nan")]), ("max_speed", -2), ("max_step", 0), ("id", "v"),
                ("id", " trailing"), ("id", "a\n"), ("parent", "northEast"), ("parent", "missing"),
                ("child", "world"), ("child", "south"), ("axis_frame", "world")]:
            data = sample("good")
            data["joints"][0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                solve(data)
        data = sample("good")
        data["joints"][-1]["axis"] = Z
        with self.assertRaises(ValueError):
            solve(data)

    def test_unknown_body_branch_target_and_constraint_shapes(self):
        for path, value in [
                (("constraints", 0, "length_m"), 0), (("constraints", 0, "type"), "coincident"),
                (("constraints", 1, "id"), "rod_u"), (("constraints", 0, "a", "body"), "northEast"),
                (("constraints", 0, "a", "point_m"), [0, 0, 0, 1]),
                (("monitors", 0, "type"), "invalid"), (("monitors", 0, "expected_rank"), 7),
                (("branches", 0, "sign"), True), (("branches", 0, "d", "body"), "missing"),
                (("frames", 2, "targets", 0, "rotation"), [Y, X, Z]),
                (("frames", 2, "targets", 0, "body"), "missing"),
                (("frames", 2, "expected_task_rank"), 6), (("frames", 2, "expected_passive_rank"), 4),
                (("frames", 2, "targets", 0, "angle"), 2), (("frames", 1, "time_s"), 0)]:
            data = sample("good")
            obj = data
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                solve(data)



if __name__ == "__main__":
    unittest.main()
