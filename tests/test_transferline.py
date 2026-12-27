"""Independent analytical checks of simultaneous transfer, duty and evidence."""
from copy import deepcopy
from hashlib import sha256
import json
from math import pi, sqrt
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import pressline, transferline
from mechrunbook.transferline.envelopes import minimum
from mechrunbook.transferline.timing import pose

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "examples" / "transferline"


def source(case="line"):
    return json.loads((CASES / (case + ".json")).read_bytes())


def cli(code, *args, data=None):
    proc = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", *args], cwd=ROOT,
                          input=data, capture_output=True, timeout=45)
    if proc.returncode != code:
        raise AssertionError((proc.returncode, proc.stdout[:800], proc.stderr[:400]))
    return json.loads(proc.stdout)


class TransferLine(unittest.TestCase):
    def setUp(self):
        self.job = source()
        self.gate = self.job["station"]

    def check(self, grade="PASS", *codes):
        before = deepcopy(self.job)
        r = transferline.run(self.job)
        self.assertEqual(before, self.job)
        self.assertEqual(r["screening_status"], grade, r["issues"][:3])
        self.assertEqual(r["status"], "FAIL" if grade == "FAIL" else "UNVERIFIED")
        self.assertTrue(set(codes) <= {row["code"] for row in r["issues"]}, r["issues"][:3])
        self.assertFalse(any(v for k, v in r.items() if k.endswith("_release")))
        self.assertEqual(r["native_status"], "NOT_RUN")
        return r

    def test_minimum_interior_crossing_and_turnaround(self):
        # d_x=4u, d_y=3-4u. The minimizing time is neither a sample nor a vertex.
        self.assertEqual(minimum((0, 3, 0), (2, 1, 0), (4, -1, 0), (1, 1, 1)), (.5, .375))
        # d_x=1+(u-1/4)^2 makes an isolated tangency.
        self.assertEqual(minimum((1.0625, 0, 0), (1.0625, 0, 0), (1.5625, 0, 0), (1, 1, 1)), (0., .25))
        # |u^2|=|1-u| is an irrational branch change.
        value, t = minimum((0, 1, 0), (.25, .5, 0), (1, 0, 0), (.5, .5, .5))
        self.assertAlmostEqual(t, (sqrt(5) - 1) / 2)
        self.assertAlmostEqual(value, t * t - .5)

    def test_same_station_and_rated_force_path(self):
        r = self.check()
        self.assertEqual(r["station"], pressline.run(self.gate))
        self.assertEqual(r["load_path"]["vertical_reaction_from_jaws_N"], 0)
        for key, force in (("rated", 1100), ("trip", 1274)):
            row = r["load_path"][key]
            self.assertAlmostEqual(row["force_N"], force)
            self.assertAlmostEqual(row["right_N"], force * 61 / 116)
            self.assertEqual(row["moment_Nmm"], [2 * force, 3 * force, 0])

    def test_clock_poses_and_overlap(self):
        r = self.check()
        c = r["cycle"]
        self.assertEqual(c["period_s"], 7.7)
        self.assertAlmostEqual(c["reserve_mm"], 5.8)
        self.assertAlmostEqual(c["index_ready_s"], .08 + 225 / 480 + 480 / 1600 + .1)
        p = pose(c, .2)
        self.assertAlmostEqual(p["ring_x"], -405 + 800 * .2 ** 2)
        self.assertAlmostEqual(p["previous_x"], 180 + 800 * .12 ** 2)
        self.assertEqual(pose(c, c["index_s"])["ring_x"], -180)
        self.assertEqual(pose(c, c["period_s"])["ring_y"], 70)
        self.assertAlmostEqual(pose(c, sum(c["phases_s"]["load"]) / 2)["force"], 550)
        self.assertEqual(pose(c, c["read_s"][0])["head_z"], 76)
        self.assertEqual(pose(c, c["read_s"][0])["force"], 0)
        self.assertEqual(len(r["sweep"]["routes"]), 4)
        n = r["sweep"]["body_count"]
        segments = r["sweep"]["nominal_intervals"] + r["sweep"]["stop_intervals"]
        self.assertEqual(r["sweep"]["production_pairs"], 4 * segments * n * (n - 1) // 2)
        self.assertAlmostEqual(r["sweep"]["minimum_gap_mm"], 3)

    def test_interior_obstruction_and_fixed_requirements(self):
        ok = self.check()
        self.job = source("blocked")
        bad = self.check("FAIL", "drive_capacity", "brake_overrun", "line_clearance",
                         "brake_clearance", "handoff_mismatch")
        self.assertEqual(ok["requirements_sha256"], bad["requirements_sha256"])
        self.assertNotEqual(ok["input_sha256"], bad["input_sha256"])
        witness = next(i for i in bad["issues"] if i["code"] == "line_clearance")
        self.assertEqual(witness["pair"], ["box_Pin", "ring"])
        self.assertLess(witness["gap_mm"], 0)
        self.assertLess(0, witness["time_s"])
        self.assertLess(witness["time_s"], .75)
        self.assertGreater(min(abs(-282 - x) for x in (-405, -180)), 23 + 4 + 1.5)

    def test_concurrent_trigger_speed_cap_and_braking(self):
        r = self.check()
        axes = r["stops"]["probe_down"]["active"]
        self.assertEqual(set(axes), {"return_x", "probe_down"})
        self.assertAlmostEqual(axes["probe_down"]["speed_mm_s"], 140)
        self.assertAlmostEqual(axes["probe_down"]["delay_mm"], 150 * .012 - 10 ** 2 / 3000)
        self.assertAlmostEqual(axes["probe_down"]["brake_mm"], 150 ** 2 / 5000)
        self.assertEqual(axes["return_x"]["direction"], {"x": -1})
        self.assertEqual(set(r["stops"]["outlet"]["active"]), {"inlet", "outlet"})
        self.assertFalse(any(b["restart"] for b in r["stops"].values()))

    def test_brake_only_probe_collision(self):
        self.job["layout"]["probe_gap_mm"] = 2
        self.job["triggers"]["probe_down"] = .72
        self.job["drives"]["probe"]["brake_mm_s2"] = 1100
        r = self.check("FAIL", "brake_clearance", "brake_overrun")
        self.assertEqual(r["station"]["screening_status"], "PASS")
        self.assertFalse(any(i["code"] == "line_clearance" for i in r["issues"]))
        self.assertTrue(any(i["code"] == "brake_clearance" and i["gap_mm"] < 0 and
                            "probe_left" in i["pair"] for i in r["issues"]))

    def test_brake_energy_and_load_bound(self):
        r = self.check()
        mass = pi * (23 ** 2 - 14 ** 2) * 24 * 7800e-9
        radius = .04 / (2 * pi)
        axis = r["drives"]["x"]
        self.assertAlmostEqual(axis["brake_J"], .5 * (16 + mass + .00004 / radius ** 2) * .39 ** 2)
        self.assertAlmostEqual(axis["brake_Nm"], (16 + mass) * 2.7 * radius / .84 + .00004 * 2.7 / radius)
        self.assertAlmostEqual(axis["rpm"], .39 * 60 / .04)
        self.assertAlmostEqual(r["drives"]["inlet"]["traction_N"], mass * 9.80665 * .45)

    def test_rms_and_static_hold(self):
        r = self.check()
        z = r["drives"]["z"]
        ratio = .01 / (2 * pi * .84)
        base, demand = 5 * 9.80665 * ratio, 1100 * ratio
        self.assertAlmostEqual(z["peak_Nm"], demand - base)
        self.assertAlmostEqual(z["hold_brake_Nm"], 1274 * ratio - base)
        ramp = next(row for row in z["segments"] if row["name"] == "load")
        self.assertAlmostEqual(ramp["mean_square_Nm2"], base ** 2 - base * demand + demand ** 2 / 3)
        t = sum(s["end_s"] - s["start_s"] for s in z["segments"])
        self.assertAlmostEqual(t, 7.7)
        area = sum((s["end_s"] - s["start_s"]) * s["mean_square_Nm2"] for s in z["segments"])
        self.assertAlmostEqual(z["rms_Nm"], sqrt(area / t))
        self.assertEqual(r["drives"]["jaw"]["count"], 2)

    def test_jaw_transverse_transfer_and_open_return(self):
        r = self.check()
        j = r["drives"]["jaw"]
        mass = pi * (23 ** 2 - 14 ** 2) * 24 * 7800e-9
        ratio = .01 / (2 * pi * .84)
        change = mass * (9.80665 * .2 + 1.6) / 2
        travel = [s for s in j["segments"] if "carrier" in s]
        first = travel[0]
        self.assertEqual(first["carrier"]["move"], "divert")
        self.assertAlmostEqual(first["carrier"]["normal_N"][0], 48 + change)
        self.assertAlmostEqual(first["carrier"]["normal_N"][1], 48 - change)
        swing = change + .4 * 1.6
        self.assertAlmostEqual(j["peak_Nm"], (48 + swing) * ratio)
        self.assertAlmostEqual(first["mean_copper_W"], 45 * 2 * (48 ** 2 + swing ** 2) * (ratio / .32) ** 2)
        self.assertAlmostEqual(first["supply_W"], first["mean_copper_W"] + 28)
        self.assertEqual(first["shaft_W"], 0.)
        empty = next(s for s in travel if s["carrier"]["move"] == "return_y")
        self.assertEqual(empty["carrier"]["normal_N"], [0., 0.])
        self.assertAlmostEqual(empty["peak_Nm"], .4 * 1.6 * ratio)
        self.assertGreater(empty["supply_W"], 28.)
        # Mirror lanes exchange the physical motors. Integrate each separately.
        area = [0., 0.]
        for row in j["segments"]:
            dt = row["end_s"] - row["start_s"]
            if "carrier" in row:
                acc = row["carrier"]["acceleration_m_s2"]
                loaded = row["carrier"]["move"] == "divert"
                extra = (mass * (acc + 9.80665 * .2) / 2 if loaded else 0.) + .4 * acc
                for index, sign in enumerate((1, -1)):
                    area[index] += dt * (((48 if loaded else 0) + sign * extra) * ratio) ** 2
            else:
                for index in (0, 1):
                    area[index] += dt * row["peak_Nm"] ** 2
        for index in (0, 1):
            self.assertAlmostEqual(j["rms_by_motor_Nm"][index], sqrt(area[index] / 7.7))
        self.assertAlmostEqual(j["rms_Nm"], sqrt(max(area) / 7.7))
        self.assertAlmostEqual(j["copper_J"], 45 * sum(area) / .32 ** 2)

    def test_jaw_preload_only_would_false_pass(self):
        self.job["motors"]["jaw"].update(peak_Nm=.091, continuous_Nm=.090, brake_Nm=.091)
        r = self.check("FAIL", "drive_capacity")
        channels = {issue["channel"] for issue in r["issues"] if issue["axis"] == "jaw"}
        self.assertEqual(channels, {"peak_Nm", "brake_Nm"})
        j = r["drives"]["jaw"]
        self.assertLess(48 * .01 / (2 * pi * .84), .091)
        # Pressline also bounds the adverse direction of slide drag during a stop.
        normal = r["station"]["handling"]["normal_range_N"][1]
        expected = (normal + .4 * 2.1) * .01 / (2 * pi * .84)
        self.assertAlmostEqual(j["carrier"]["normal_bound_N"], normal)
        self.assertAlmostEqual(j["response_Nm"], expected)
        self.assertAlmostEqual(j["hold_brake_Nm"], expected)
        self.assertGreater(j["response_Nm"], j["peak_Nm"])

    def test_jaw_response_only_and_continuous_only(self):
        # Nominal peak just below both ratings, emergency holding above both.
        self.job["motors"]["jaw"].update(peak_Nm=.093, continuous_Nm=.09, brake_Nm=.093)
        r = self.check("FAIL", "drive_capacity")
        self.assertEqual({i["channel"] for i in r["issues"]}, {"peak_Nm", "brake_Nm"})
        self.assertLess(r["drives"]["jaw"]["peak_Nm"], .093)
        self.job["motors"]["jaw"].update(peak_Nm=.5, continuous_Nm=.06391, brake_Nm=.45)
        r = self.check("FAIL", "drive_capacity")
        self.assertEqual({i["channel"] for i in r["issues"]}, {"continuous_Nm"})

    def test_short_motion_delay_shaft_bound(self):
        self.job["layout"]["probe_stroke_mm"] = 10
        self.job["motors"]["probe"]["shaft_W"] = 9
        r = self.check("FAIL", "drive_capacity")
        row = r["drives"]["probe"]
        self.assertLess(row["shaft_W"], 9)
        self.assertGreater(row["response_shaft_W"], 9)
        ratio = (sqrt(15000) + 1500 * .012) / sqrt(15000)
        self.assertAlmostEqual(row["response_shaft_W"], row["shaft_W"] * ratio)
        self.assertEqual({i["channel"] for i in r["issues"]}, {"shaft_W"})

    def test_energy_covers_all_channels(self):
        r = self.check()
        total = 7.7 * 115
        for axis, row in r["drives"].items():
            motor = self.job["motors"][axis]
            self.assertAlmostEqual(row["copper_J"], 45 * 7.7 * sum(
                (t / motor["continuous_Nm"]) ** 2 for t in row["rms_by_motor_Nm"]))
            self.assertGreater(row["supply_bound_J"], row["copper_J"])
            total += row["supply_bound_J"]
        self.assertAlmostEqual(total, r["power"]["pitch_bound_J"])
        self.assertGreaterEqual(r["power"]["response_peak_W"], r["power"]["peak_W"])
        self.assertTrue(any(s["response_W"] > s["supply_W"] for s in r["power"]["intervals"]))

    def test_low_motor_ratings_and_mechanical_support(self):
        self.job["motors"]["x"].update(brake_J=.001, max_rpm=200, shaft_W=10)
        self.job["motors"]["z"].update(continuous_Nm=.2, peak_Nm=2.1, brake_Nm=.15)
        self.gate["capacity"]["left_N"] = 100
        r = self.check("FAIL", "drive_capacity", "load_capacity", "trip_load")
        channels = {i["channel"] for i in r["issues"] if i["code"] == "drive_capacity"}
        self.assertEqual(channels, {"peak_Nm", "continuous_Nm", "brake_Nm", "brake_J", "max_rpm", "shaft_W"})

    def test_simultaneous_power_and_trip(self):
        p = self.check()["power"]
        self.assertEqual(p["peak_NL_min"], 37)
        self.assertTrue(any(set(r["active"]) >= {"probe", "x"} for r in p["intervals"]))
        self.assertGreater(p["trip_peak_W"], p["peak_W"])
        self.job["requirements"]["max_power_W"] = (p["trip_peak_W"] + p["peak_W"]) / 2
        r = self.check("FAIL", "trip_power")
        self.assertNotIn("power", {i["code"] for i in r["issues"]})

    def test_service_and_missing_energy(self):
        self.gate["service"]["measured_J"] = None
        self.check("UNVERIFIED", "missing_energy")
        self.gate["geometry"]["obstacles"].append(dict(id="Hook", center_mm=[-110, 58, 16],
                                                         size_mm=[8, 8, 8]))
        self.check("FAIL", "service_clearance", "missing_energy")

    def test_obstacle_in_negative_outlet_only(self):
        self.gate["geometry"]["obstacles"].append(dict(id="Gate", center_mm=[297, -70, 60],
                                                         size_mm=[10, 10, 12]))
        r = self.check("FAIL", "line_clearance")
        affected = {i["route"] for i in r["issues"] if i["code"] == "line_clearance"}
        self.assertEqual(affected, {"NG/OK", "NG/NG"})

    def test_serial_custody_and_incomplete_trace(self):
        flow = self.check()["flow"]
        self.assertEqual(flow["counts"], {"OK": 1, "NG": 2, "withheld": 0})
        self.assertAlmostEqual(flow["elapsed_s"], 3 * 7.7 + .94875)
        self.job["handoffs"][1]["outlet"] = None
        r = self.check("UNVERIFIED", "handoff_unknown")
        self.assertEqual(r["flow"]["counts"]["withheld"], 2)
        self.assertIsNone(r["flow"]["elapsed_s"])
        self.job["handoffs"][2]["probe"] = "A2"
        self.check("FAIL", "handoff_mismatch", "handoff_unknown")

    def test_lost_record_and_insufficient_slots(self):
        self.job["buffers"]["OK"].update(slots=1, hold_s=7.7)
        self.check()
        self.job["buffers"]["OK"]["hold_s"] += .0001
        self.job["handoffs"].pop()
        self.check("FAIL", "buffer_capacity", "handoff_count")

    def test_bad_transfer_conditions(self):
        self.job["layout"].update(probe_offset_mm=1, belt_mu=.05, fixed_air_NL_min=200)
        self.job["schedule"].update(outlet_start_s=1.1, read_s=1.8)
        self.job["motors"]["x"]["mass_kg"] = 1
        self.job["drives"]["probe"]["travel_mm"] = 15
        self.check("FAIL", "index_late", "late_barrier", "travel", "moving_mass", "belt_slip",
                   "air", "probe_off_face")

    def test_invalid_inputs(self):
        for path, value in [(("schema",), True), (("triggers", "probe_down"), 1),
                            (("drives", "probe", "speed_mm_s"), float("inf")),
                            (("motors", "x", "efficiency"), 1.01), (("buffers", "OK", "slots"), 1.2),
                            (("layout", "head_mm"), [20, False, 16]), (("handoffs", 0, "clear"), 1)]:
            job = deepcopy(self.job)
            at = job
            for key in path[:-1]:
                at = at[key]
            at[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                transferline.run(job)

    def test_build_replay_tamper_and_unexpected_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "out"
            r = transferline.build(self.job, out=root)
            pin = r["manifest_sha256"]
            self.assertEqual(pin, sha256((root / "manifest.json").read_bytes()).hexdigest())
            self.assertEqual(dict(r, verified=True), transferline.verify(root, expect_sha256=pin))
            with self.assertRaises(FileExistsError):
                transferline.build(self.job, out=root)
            with self.assertRaises(ValueError):
                transferline.verify(root, expect_sha256="0" * 64)
            (root / "drives.csv").write_bytes(b"modified")
            with self.assertRaises(ValueError):
                transferline.verify(root)
            (root / "extra.txt").write_bytes(b"extra")
            with self.assertRaises(ValueError):
                transferline.verify(root)

    def test_cli(self):
        self.assertIn("transferline", cli(0, "tools")["tools"])
        info = cli(0, "transferline", "tools")
        for k in ("guide", "example", "counterexample"):
            self.assertTrue((ROOT / info[k]).is_file())
        with TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "demo")
            r = cli(3, "transferline", "run", info["example"], "--out", out)
            check = cli(3, "transferline", "verify", out, "--expect-sha256", r["manifest_sha256"])
            self.assertTrue(check["verified"])
            self.assertEqual(r["screening_status"], "PASS")
            self.assertEqual(cli(1, "transferline", "run", info["counterexample"])["status"], "FAIL")
            self.assertEqual(cli(2, "transferline", "run", "-", data=b"{}")["status"], "ERROR")


if __name__ == "__main__":
    unittest.main()
