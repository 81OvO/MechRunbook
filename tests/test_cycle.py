"""Cycle time, concurrent consumption, stop distances and failed service attempts."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from mechrunbook.cycle import run, tools


EXAMPLE = Path(__file__).resolve().parents[1]/"examples/cycle/line.json"


def line():
    return json.loads(EXAMPLE.read_bytes())


def action(q, op, energy=None):
    return next(row for row in q["faults"][0]["actions"]
                if row["op"] == op and row.get("energy") == energy)


def concurrent():
    q = line()
    q["axes"]["Feed"] = dict(q["axes"]["Table"], max_mm=500, end_mm=270,
                              max_speed_mm_s=100, power_W=40, air_NL_min=15, delay_s=.02)
    q["events"].insert(1, dict(at_s=0, op="move", id="FeedRun", axis="Feed", target_mm=270,
                              speed_mm_s=100, load_N=30, requires={}, after=[], zones=["Inlet"]))
    return q


class Cycle(unittest.TestCase):
    def test_complete_trace_is_an_offline_screen(self):
        req = line()
        prior = deepcopy(req)
        result = run(req)
        self.assertEqual(req, prior)
        self.assertEqual(result["screening_status"], "PASS")
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertFalse(result["safety_release"])
        self.assertFalse(tools()["engineering_release"])
        base = result["nominal"]
        self.assertEqual(base["completed"], ["Index", "Lower", "Inspect", "Raise", "Return"])
        self.assertEqual(base["cycle_s"], 2.7)
        self.assertEqual(base["cycle_margin_s"], .3)
        self.assertEqual(base["work_J"], 120*1.6 + 15*.8 + 25*.2)
        self.assertEqual(base["air_NL"], .8)
        edge = [e["op"] for e in base["events"] if e["at_s"] == .9]
        self.assertEqual(edge, ["finish", "move"])
        self.assertEqual(base["axes"]["Gauge"]["position_mm"], 0)
        branch = result["faults"]["TestStop"]
        self.assertEqual(branch["stopped_at_s"], 1.2)
        self.assertEqual(branch["stop_positions_mm"]["Gauge"], 12.5)
        self.assertTrue(branch["service_completed"])
        self.assertEqual(branch["ending"], "READY")
        self.assertFalse(branch["production_resumed"])

    def test_concurrency_exact_energy_and_braking(self):
        result = run(concurrent())
        base = result["nominal"]
        self.assertEqual(base["peak_power_W"], 160)
        self.assertEqual(base["peak_air_NL_min"], 75)
        self.assertEqual(base["work_J"], 317)
        self.assertAlmostEqual(base["air_NL"], 1.475)
        self.assertEqual(base["axes"]["Feed"]["position_mm"], 270)
        branch = result["faults"]["TestStop"]
        self.assertEqual(branch["stopped_at_s"], 1.27)
        self.assertEqual(branch["stop_positions_mm"]["Feed"], 119.5)
        partial = branch["events"][1]
        self.assertEqual(partial["op"], "axis_stopped")
        self.assertEqual(partial["stopped_axes"], ["Gauge"])
        self.assertAlmostEqual(partial["axes"]["Feed"]["speed_mm_s"], 100*7/15)
        self.assertEqual(result["screening_status"], "PASS")

    def test_concurrent_demand_is_not_a_sum_of_all_installed_ratings(self):
        for field, limit, reason in (("max_power_W", 159, "Index.power"),
                                     ("max_air_NL_min", 74, "Lower.air")):
            q = concurrent()
            q["limits"][field] = limit
            result = run(q)
            self.assertIn("nominal."+reason, result["failed"])
            self.assertFalse(result["nominal"]["events"][-1]["accepted"])
            self.assertEqual(result["status"], "FAIL")

    def test_sensor_loss_while_moving_and_unknown_input(self):
        for value in (False, None):
            q = line()
            q["events"].insert(3, dict(at_s=.3, op="signal", sensor="Part", value=value))
            result = run(q)
            final = result["nominal"]["events"][-1]
            self.assertEqual(final["axes"]["Table"]["position_mm"], 25)
            self.assertEqual(final["mode"], "BLOCKED")
            self.assertEqual(result["screening_status"], "FAIL" if value is False else "UNVERIFIED")
            self.assertEqual(result["faults"]["TestStop"]["pending"], ["fault.prefix_blocked"])

    def test_resource_and_precedence_are_live(self):
        q = line()
        q["events"][3]["at_s"] = .89
        result = run(q)
        self.assertIn("nominal.Lower.predecessor.Index", result["failed"])
        self.assertIn("nominal.Lower.zone.Index", result["failed"])
        self.assertNotIn("Lower", result["nominal"]["completed"])
        self.assertIsNone(result["nominal"]["cycle_s"])

    def test_motion_envelopes_and_terminal_state(self):
        for name, value, reason in (("speed_mm_s", 200, "speed"), ("target_mm", 130, "travel"),
                                    ("load_N", 110, "load"), ("target_mm", 0, "zero_travel")):
            q = line()
            q["events"][2][name] = value
            self.assertIn("nominal.Index."+reason, run(q)["failed"])
        q = line()
        q["events"][7]["target_mm"] = 5
        q["events"][8]["value"] = True
        q["limits"]["cycle_s"] = 2.69
        result = run(q)
        self.assertEqual(set(result["nominal"]["failed"]), {"end.position.Table", "end.signal.Part",
                                                            "end.cycle_time"})

    def test_brake_time_and_overtravel_in_both_directions(self):
        q = line()
        q["axes"]["Gauge"]["max_mm"] = 20
        q["axes"]["Gauge"]["stop_s"] = .3
        q["faults"][0]["at_s"] = 1.29
        failed = run(q)["faults"]["TestStop"]["failed"]
        self.assertIn("fault.travel.Gauge", failed)
        self.assertIn("fault.stop_time.Gauge", failed)
        q = line()
        q["faults"][0].update(at_s=1.89, actions=[])
        branch = run(q)["faults"]["TestStop"]
        self.assertIn("fault.travel.Gauge", branch["failed"])
        self.assertEqual(branch["stop_positions_mm"]["Gauge"], -2)

    def test_guard_trip_is_a_separate_prefix_replay(self):
        q = line()
        second = deepcopy(q["faults"][0])
        second.update(kind="guard_open", id="Door")
        second["actions"] = [row for row in second["actions"] if row["op"] != "open_guard"]
        q["faults"].append(second)
        result = run(q)
        self.assertEqual(result["screening_status"], "PASS")
        self.assertFalse(result["faults"]["TestStop"]["events"][0]["guard_open"])
        self.assertTrue(result["faults"]["Door"]["events"][0]["guard_open"])
        self.assertEqual(result["faults"]["Door"]["events"][0]["interrupted"], ["Lower"])

    def test_stop_is_not_access_authorization(self):
        q = line()
        action(q, "isolate", "DC")["at_s"] = 1.15
        self.assertIn("faults.TestStop.isolate.still_moving", run(q)["failed"])
        q = line()
        q["energies"]["Air"]["drain_W"] = 4
        branch = run(q)["faults"]["TestStop"]
        self.assertEqual(branch["events"][-1]["energy"]["Air"]["residual_J"], 3.6)
        self.assertIn("verify.residual.Air", branch["failed"])
        q = line()
        action(q, "verify", "DC")["measured_J"] = .11
        self.assertIn("faults.TestStop.verify.measured.DC", run(q)["failed"])
        q = line()
        action(q, "verify", "DC")["measured_J"] = None
        result = run(q)
        self.assertEqual(result["screening_status"], "UNVERIFIED")
        self.assertFalse(result["faults"]["TestStop"]["service_completed"])

    def test_unverified_sources_block_access(self):
        q = line()
        q["faults"][0]["actions"].remove(action(q, "verify", "Air"))
        self.assertIn("faults.TestStop.open_guard.energy_unverified", run(q)["failed"])
        q = line()
        q["faults"][0]["actions"].insert(8, dict(at_s=2.8, op="restore", energy="DC"))
        self.assertIn("faults.TestStop.restore.unsafe_state", run(q)["failed"])
        q = line()
        q["faults"] = []
        self.assertEqual(run(q)["screening_status"], "UNVERIFIED")

    def test_manual_reset_is_not_a_restart(self):
        q = line()
        action(q, "reset")["manual"] = False
        self.assertIn("faults.TestStop.reset.manual_or_sequence", run(q)["failed"])
        q = line()
        q["faults"][0]["actions"].append(dict(at_s=3.4, op="start"))
        result = run(q)
        self.assertIn("faults.TestStop.start.restart_forbidden", result["failed"])
        self.assertFalse(result["faults"]["TestStop"]["automatic_restart"])
        self.assertEqual(result["faults"]["TestStop"]["events"][-1]["axes"]["Gauge"]["position_mm"], 12.5)

    def test_invalid_schema_types_and_timestamps(self):
        for key, value in (("load_N", True), ("target_mm", float("inf")), ("axis", "Missing"),
                           ("after", ["Missing"]), ("unexpected", 3), ("at_s", .01)):
            q = line()
            q["events"][2][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                run(q)
        q = line()
        action(q, "verify", "Air")["energy"] = "other"
        with self.assertRaises(ValueError):
            run(q)
