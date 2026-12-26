"""Independent formulas, mid-stroke counterexamples and command replay."""
from copy import deepcopy
from hashlib import sha256
import json
from math import hypot, pi, sqrt
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import pressline
from mechrunbook.pressline.sweep import box, closest, cylinder


ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "examples" / "pressline"


def load(name="ring"):
    return json.loads((CASES / (name + ".json")).read_bytes())


def command(*args, code=0):
    proc = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", *args],
                          cwd=ROOT, capture_output=True, timeout=45)
    if proc.returncode != code:
        raise AssertionError((proc.returncode, proc.stdout[:800], proc.stderr[:400]))
    return json.loads(proc.stdout)


class Pressline(unittest.TestCase):
    def setUp(self):
        self.data = load()
        self.g = self.data["geometry"]
        self.req = self.data["requirements"]
        self.cap = self.data["capacity"]
        self.svc = self.data["service"]
        self.plan = self.data["plan"]
        self.parts = self.data["parts"]
        self.faults = self.data["faults"]

    def test_trip_includes_equality(self):
        self.parts[0]["hold_N"]=self.req["trip_N"]
        self.review("FAIL","overforce")
        self.parts[0]["uncertainty_N"]=1
        self.parts[0]["hold_N"]-=1
        self.review("UNVERIFIED","uncertain_overforce")

    def review(self, grade="PASS", *codes):
        result = pressline.run(self.data)
        self.assertEqual(result["screening_status"], grade, result["issues"])
        self.assertEqual(result["status"], "FAIL" if grade == "FAIL" else "UNVERIFIED")
        self.assertTrue(set(codes) <= {i["code"] for i in result["issues"]}, result["issues"])
        self.assertEqual(result["native_status"], "NOT_RUN")
        self.assertFalse(any(v for k, v in result.items() if k.endswith("_release")))
        return result

    def test_discovery_and_examples(self):
        self.assertIn("pressline", command("tools")["tools"])
        info = command("pressline", "tools")
        for k in ("guide", "example", "counterexample"):
            self.assertTrue((ROOT / info[k]).is_file())

    def test_same_requirements_negative_and_no_mutation(self):
        original = deepcopy(self.data)
        result = self.review()
        self.assertEqual(original, self.data)
        self.data = load("blocked")
        bad = self.review("FAIL", "load_capacity", "no_compensation", "stop_overrun", "sweep_overlap")
        self.assertEqual(result["requirements_sha256"], bad["requirements_sha256"])
        self.assertNotEqual(result["input_sha256"], bad["input_sha256"])
        self.assertEqual(bad["flow"]["counts"]["waiting"], 3)

    def test_frame_and_ports(self):
        result = self.review()
        interface = result["interfaces"]
        self.assertEqual(interface["inlet_mm"], [0, -180, 48])
        self.assertEqual(interface["outlets_mm"], {"OK": [-70, 180, 48], "NG": [70, 180, 48]})
        self.assertEqual(interface["ram_contact_z_mm"], 72)
        self.assertEqual(interface["guide_centers_mm"], [[-58, 0, 48], [58, 0, 48]])
        self.assertEqual(result["cycle"]["reserve_mm"], 6)

    def test_x_feed_without_posts(self):
        self.g.update(feed_axis="X", guide_mm=None)
        result = self.review()
        self.assertEqual(result["interfaces"]["inlet_mm"], [-180, 0, 48])
        self.assertEqual(result["sweep"]["body_count"], 10)

    def test_support_and_ring_interfaces(self):
        self.g.update(spacing_mm=123, bore_mm=30, deck_width_mm=160, deck_z_mm=46)
        self.review("FAIL", "unsupported_ring", "unsupported_foot", "unsupported_guide", "deck_step")

    def test_no_annular_contact(self):
        self.g["ram_mm"][0] = 28
        result = self.review("FAIL", "no_ram_land")
        self.assertEqual(result["load_path"]["ring_top_area_mm2"], 0)
        self.assertIsNone(result["load_path"]["top"]["pressure_MPa"])

    def test_contact_and_compensation_are_distinct(self):
        self.g["stroke_mm"] = 23
        r = self.review("FAIL", "stroke_shortfall")
        self.assertFalse(r["cycle"]["contact_reached"])
        self.assertEqual(r["cycle"]["legs"][4]["end"]["z"], 73)
        self.g["stroke_mm"] = 24
        r = self.review("FAIL", "no_compensation")
        self.assertTrue(r["cycle"]["contact_reached"])
        self.g["stroke_mm"] = 28
        self.review()

    def test_initial_intersection(self):
        self.g["home_mm"] = 68
        self.review("FAIL", "ram_home_interference", "missing_fault_motion", "sweep_overlap")

    def test_annulus_reactions_and_linear_contact_pressure(self):
        path = self.review()["load_path"]
        self.assertAlmostEqual(path["left_N"], 1100 * (58 - 3) / 116)
        self.assertAlmostEqual(path["right_N"], 1100 * (58 + 3) / 116)
        self.assertAlmostEqual(path["guide_Nmm"], 1100 * sqrt(13))
        self.assertAlmostEqual(path["reaction_residual_N"], 0)
        self.assertLess(max(map(abs, path["moment_residual_Nmm"])), 1e-9)
        for face, ro in (("top", 19), ("base", 23)):
            area = pi * (ro ** 2 - 14 ** 2)
            kernel = (ro ** 2 + 14 ** 2) / (4 * ro)
            self.assertAlmostEqual(path[face]["area_mm2"], area)
            for s, p in zip((-1, 1), path[face]["pressure_MPa"]):
                self.assertAlmostEqual(p, (1 + s * sqrt(13) / kernel) * 1100 / area)
        self.assertAlmostEqual(path["feet"]["left"]["pressure_MPa"][1],
                               path["left_N"] * (1 + 12 / 68) / (18 * 68))

    def test_signed_resultant_and_unseating(self):
        self.req["offset_mm"] = [-3, 2]
        path = self.review()["load_path"]
        self.assertGreater(path["left_N"], path["right_N"])
        self.req["offset_mm"] = [60, 15]
        r = self.review("FAIL", "foot_lift", "annulus_lift", "load_capacity")
        self.assertLess(r["load_path"]["left_N"], 0)
        self.assertFalse(r["load_path"]["top"]["applicable"])

    def test_pressure_and_branch_capacity(self):
        self.cap.update(contact_MPa=.8, foot_MPa=.1, right_N=100)
        self.review("FAIL", "bearing_pressure", "load_capacity", "trip_load")

    def test_peak_only_overload(self):
        self.cap["ram_N"] = 1250
        result = self.review("FAIL", "trip_load")
        self.assertAlmostEqual(result["faults"]["force_trip"]["peak_N"], 1220 + 4500 * .012)
        self.assertGreater(result["load_path"]["margins"]["ram_N"], 0)

    def test_handling_force_direction_and_tipping(self):
        h = self.review()["handling"]
        mass = pi * (23 ** 2 - 14 ** 2) * 24 * 7800e-9
        self.assertAlmostEqual(h["required_N"]["x"], mass * (9.80665 * .2 + 2.7))
        self.assertAlmostEqual(h["support_radius_bound_mm"], sqrt(23 ** 2 - 8 ** 2))
        self.assertEqual(h["vertical_reaction_from_jaws_N"], 0)
        self.cap.update(grip_mu=.001, carriage_N=.01, slide_mu=3)
        self.review("FAIL", "grip_loss", "handling_capacity", "tipping_bound")

    def test_time_all_phases_and_empty_return(self):
        nominal = self.review()["cycle"]
        # All eight moves in this example have a cruise interval.
        duration = (.13 + .14 + .55 + .12 + .1 + 1100 / 4200 + 1100 / 5200
                    + 2 * (5 / 65 + 65 / 1000) + (720 / 390 + 3 * 390 / 2100)
                    + 2 * (24 / 80 + 80 / 800) + 2 * (70 / 300 + 300 / 1600))
        self.assertAlmostEqual(nominal["period_s"], duration)
        self.assertAlmostEqual(nominal["margin_s"], 6.2 - duration)
        self.assertEqual(len(nominal["legs"]), 16)
        for a, b in zip(nominal["legs"], nominal["legs"][1:]):
            self.assertEqual(a["end"], b["start"])
            self.assertEqual(a["end_s"], b["start_s"])
        end = nominal["legs"][-1]["end"]
        self.assertEqual([end[k] for k in ("x", "y", "ring_x", "ring_y")], [-180, 0, 180, 70])

    def test_short_triangular_stroke(self):
        self.g["opening_mm"] = 2
        jaw = self.review()["cycle"]["legs"][1]["motion"]
        self.assertAlmostEqual(jaw["duration_s"], 2 * sqrt(2 / 1000))
        self.assertAlmostEqual(jaw["peak_mm_s"], sqrt(2000))

    def test_unsafe_timing_and_axis_travel(self):
        self.plan["hold_s"] = .49
        self.req["period_s"] = 5
        self.data["drives"]["x"]["travel_mm"] = 359
        self.data["drives"]["y"]["travel_mm"] = 139
        self.review("FAIL", "axis_travel", "short_hold", "period_limit")

    def test_nominal_sweep_all_pairs_and_return(self):
        swept = self.review()["sweep"]
        self.assertEqual(swept["pairs_checked"], 42 * (12 * 11 // 2))
        self.assertEqual(len(swept["pair_minima"]), 66)
        self.assertEqual(swept["minimum_unpermitted_gap_mm"], 3)
        self.assertTrue(all(not leg["violations"] for leg in swept["segments"]))
        self.assertEqual({row["branch"] for row in swept["segments"]}, {"OK", "NG", "stop_OK", "stop_NG"})

    def test_post_crossing_midway(self):
        self.g["feed_axis"] = "X"
        result = self.review("FAIL", "sweep_overlap")
        row = next(item for item in result["issues"] if item["phase"] == "infeed")
        self.assertEqual(row["pair"], ["guide_left", "ring"])
        self.assertTrue(0 < row["spatial_fraction"] < 1)

    def test_center_in_bore_does_not_imply_clear_transit(self):
        pillar = box(0, 0, 11, [10, 12, 22])
        a = cylinder(0, 0, 0, 46, 24, 28)
        b = cylinder(80, 0, 0, 46, 24, 28)
        self.assertAlmostEqual(closest(a, pillar, a, pillar)[0], 14 - hypot(5, 6))
        self.assertEqual(closest(b, pillar, b, pillar)[0], 52)
        gap, phase = closest(a, pillar, b, pillar)
        # Equate both signed gaps where the radial near and far limits sum to 37.
        x = (42 ** 2 - 5 ** 2 - 6 ** 2) / (2 * (42 + 5))
        self.assertAlmostEqual(phase * 80, x)
        self.assertAlmostEqual(gap, x - 5 - 23)
        self.assertAlmostEqual(closest(pillar, b, pillar, a)[1], 1 - phase)

    def test_one_lane_empty_return_hits(self):
        self.g["obstacles"].append(dict(id="Cable", center_mm=[90, -103, 58], size_mm=[8, 5, 8]))
        issues = self.review("FAIL", "sweep_overlap")["issues"]
        self.assertEqual({issue["branch"] for issue in issues}, {"NG"})
        self.assertEqual({issue["phase"] for issue in issues}, {"return_x"})

    def test_too_close_without_overlap(self):
        self.g["jaw_bottom_mm"] = 1.49
        result = self.review("FAIL", "sweep_clearance")
        self.assertAlmostEqual(result["sweep"]["minimum_unpermitted_gap_mm"], 1.49)
        self.g["jaw_bottom_mm"] = 1.5
        self.review()

    def test_stationary_contact_permissions_cannot_hide_obstacles(self):
        self.g["obstacles"].append(dict(id="bridge", center_mm=[0, 0, 46], size_mm=[10, 10, 2]))
        self.review("FAIL", "sweep_overlap")

    def test_braking_transit_and_release(self):
        result = self.review()["faults"]
        feed = result["stops"]["infeed"]
        self.assertAlmostEqual(feed["brake_mm"], 390 ** 2 / (2 * 2700))
        self.assertAlmostEqual(feed["delay_mm"], .012 * 390)
        self.assertAlmostEqual(feed["margin_mm"], 180 - feed["position_mm"] - 390 * (.012 + 390 / 5400))
        self.assertAlmostEqual(result["force_trip"]["release_s"], .012 + 1274 / 5200)
        self.assertTrue(all(row["quarantine"] and not row["production_resumed"] for row in result["stops"].values()))

    def test_ramp_delay_continues_acceleration(self):
        self.faults["triggers"]["approach"] = .05
        branch = self.review()["faults"]["stops"]["approach"]
        self.assertAlmostEqual(branch["speed_mm_s"], 16)
        self.assertAlmostEqual(branch["delay_mm"], 16 * .012 + 400 * .012 ** 2)
        self.assertAlmostEqual(branch["brake_mm"], (16 + 800 * .012) ** 2 / 2000)

    def test_late_trip_overrun_and_stop_time(self):
        self.faults["triggers"]["approach"] = .96
        self.req.update(max_stop_s=.05, max_release_s=.1)
        result = self.review("FAIL", "stop_time", "stop_overrun", "slow_relief", "sweep_overlap")
        self.assertLess(result["faults"]["stops"]["approach"]["end"]["z"], 72)

    def test_interlock_unknown_and_failed(self):
        self.plan["permits"]["seated"] = None
        self.review("UNVERIFIED", "missing_permit")
        self.plan["permits"]["ram_home"] = False
        self.review("FAIL", "missing_permit", "interlock")

    def test_disposition_and_conservation(self):
        flow = self.review()["flow"]
        self.assertTrue(flow["complete"])
        self.assertEqual(flow["counts"], {"OK": 1, "NG": 2, "quarantine": 0, "waiting": 0})
        self.parts[1]["lane"] = "OK"
        flow = self.review("FAIL", "wrong_lane")["flow"]
        self.assertEqual(flow["counts"], {"OK": 1, "NG": 0, "quarantine": 1, "waiting": 1})
        self.assertEqual(flow["halt"], "A2")

    def test_missing_result_and_separate_wrong_route(self):
        self.parts[0]["hold_N"] = None
        self.review("UNVERIFIED", "missing_force")
        self.parts[2]["lane"] = "OK"
        flow = self.review("FAIL", "missing_force", "wrong_lane")["flow"]
        self.assertEqual(flow["counts"]["waiting"], 2)

    def test_guard_bands(self):
        self.parts[0]["hold_N"] = 1152
        self.review()
        self.parts[0]["hold_N"] = 1153
        self.review("UNVERIFIED", "uncertain_force")
        self.parts[0]["hold_N"] = 1214
        self.review("UNVERIFIED", "uncertain_overforce")
        self.parts[0]["hold_N"] = 1221
        self.review("FAIL", "overforce")

    def test_service_inspection_route_and_measurement(self):
        result = self.review()["service"]
        self.assertEqual(result["access"]["insertion_mm"], 166)
        self.assertEqual(len(result["access"]["intervals"]), 4)
        self.assertTrue(all(row["closest"]["gap_mm"] == 11 for row in result["access"]["intervals"]))
        self.assertFalse(result["production_resumed"])
        self.svc["measured_J"] = None
        self.review("UNVERIFIED", "missing_energy")

    def test_rotated_service_obstacle_only(self):
        self.g["obstacles"].append(dict(id="Stud", center_mm=[-110, 58, 16], size_mm=[5, 5, 5]))
        result = self.review("FAIL", "sweep_overlap")
        self.assertEqual({row["phase"] for row in result["issues"]}, {"insert", "withdraw"})
        self.assertTrue(all(not row["violations"] for row in result["sweep"]["segments"]))

    def test_service_permission_timeline_and_tool(self):
        self.svc.update(access_s=.1, measure_s=.5, manual_reset=False, measured_J=.09,
                        reach_mm=150, tool_mm=[19, 200, 10])
        self.review("FAIL", "service_sequence", "service_permit", "stored_energy", "measured_energy",
                    "tool_reach", "tool_face_fit")

    def test_malformed_requests(self):
        for key, value in (("guide_mm", [5, 6]), ("pitch_mm", -2), ("stroke_mm", True),
                           ("feed_axis", "Z"), ("lane_mm", float("nan")), ("ring_mm", [14, 14, 20])):
            invalid = load()
            invalid["geometry"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                pressline.run(invalid)
        for key, value in (("source_sha256", "abc"), ("units", {"length": "m"}), ("schema", True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                pressline.run(load() | {key: value})

    def test_duplicate_part_and_fault_coverage(self):
        self.parts[1]["id"] = "a1"
        with self.assertRaises(ValueError):
            pressline.run(self.data)
        self.parts[1]["id"] = "A2"
        del self.faults["triggers"]["divert"]
        with self.assertRaises(ValueError):
            pressline.run(self.data)

    def test_exact_rebuild_pin_and_file_set(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "evidence"
            result = pressline.build(self.data, out=folder)
            digest = sha256((folder / "manifest.json").read_bytes()).hexdigest()
            self.assertEqual(digest, result["manifest_sha256"])
            self.assertTrue(pressline.verify(folder, expect_sha256=digest)["verified"])
            with self.assertRaises(FileExistsError):
                pressline.build(self.data, out=folder)
            with self.assertRaises(ValueError):
                pressline.verify(folder, expect_sha256="a" * 64)
            for p in folder.iterdir():
                data = p.read_bytes()
                p.write_bytes(data + b" ")
                with self.subTest(name=p.name), self.assertRaises(ValueError):
                    pressline.verify(folder)
                p.write_bytes(data)
            (folder / "extra").write_bytes(b"")
            with self.assertRaises(ValueError):
                pressline.verify(folder)

    def test_cli_replay_and_failures(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "test"
            result = command("pressline", "run", CASES / "ring.json", "--out", folder, code=3)
            verified = command("pressline", "verify", folder, "--expect-sha256", result["manifest_sha256"], code=3)
            self.assertTrue(verified["verified"])
            command("pressline", "verify", folder, "--expect-sha256", "0" * 64, code=2)
            command("pressline", "run", CASES / "ring.json", "--out", folder, code=2)
            negative = command("pressline", "run", CASES / "blocked.json", code=1)
            self.assertEqual(negative["screening_status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
