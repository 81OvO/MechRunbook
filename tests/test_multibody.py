"""Closed-form, transport and drive checks against sampled spatial inverse dynamics."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import cos, nextafter, pi, sin, sqrt
from pathlib import Path
import unittest

from mechrunbook.multibody import solve


EXAMPLES = Path(__file__).resolve().parents[1]/"examples/multibody"


def example(name="good"):
    return json.loads((EXAMPLES/(name+".json")).read_bytes())


def single(kind="R", times=(0., .3, 1.), law=lambda t: 0.):
    """One arbitrary-axis body. Oversized synthetic ratings isolate the load physics."""
    req = example()
    req["motion"]["joints"] = [dict(id="j", type=kind, axis=[0, 0, 1], limits=[-10, 10],
                                    parent="world", child="b", origin_m=[.35, -.4, .2])]
    req["motion"]["frames"] = [dict(time_s=t, given=dict(j=law(t))) for t in times]
    req.update(bodies=dict(b=dict(mass_kg=3, com_m=[0, 0, 0],
                                  inertia_kg_m2=[[2, 0, 0], [0, 3, 0], [0, 0, 4]])),
               external=[], gravity_m_s2=[0, 0, 0])
    ratings = dict(continuous_Nm=100., peak_Nm=200., hold_Nm=150., max_rad_s=500.)
    motor = dict(id="test", ratio=2, efficiency=.8, motor_inertia_kg_m2=.1,
                 gear_input_inertia_kg_m2=.02, motor=dict(ratings, max_inertia_ratio=100),
                 reducer=ratings)
    if kind == "P":
        motor.update(lead_m_per_rev=.2*pi, screw_efficiency=.9, screw_inertia_kg_m2=.03)
    req["axes"] = dict(j=dict(coulomb=0, viscous=0, candidates=[motor]))
    return req


def load_at(result, name, body, t=0):
    found = [r for r in result["loads"] if
             (r["interface"], r["body"], r["time_s"]) == (name, body, t)]
    assert len(found) == 1
    return found[0]


def reversed_fields(obj):
    if isinstance(obj, dict):
        return {k: reversed_fields(v) for k, v in reversed(list(obj.items()))}
    if isinstance(obj, list):
        return [reversed_fields(v) for v in obj]
    return obj


@unittest.skipUnless(find_spec("numpy"), "multibody requires NumPy")
class Multibody(unittest.TestCase):

    def vector(self, actual, expected, places=9):
        self.assertEqual(len(actual), len(expected))
        for a, b in zip(actual, expected):
            self.assertAlmostEqual(a, b, places=places)

    def solved(self, req):
        result = solve(req)
        self.assertEqual(result["status"], "SOLVED", result["diagnostics"])
        for frame in result["frames"]:
            self.assertTrue(frame["balance"]["passed"])
        return result

    def test_offset_gravity_and_external_couple(self):
        req = single()
        req["motion"]["joints"][0]["axis"] = [0, 1, 0]
        req["gravity_m_s2"] = [0, 0, -10]
        req["bodies"]["b"]["com_m"] = [.4, .1, .2]
        req["axes"]["j"]["coulomb"] = 3
        req["external"] = [dict(id="tool", body="b", point_body_m=[.6, -.15, .2],
                                frame="world", force_N=[2, 3, -4], moment_Nm=[.2, .4, .6])]
        result = self.solved(req)
        for frame in result["frames"]:
            a = frame["axes"]["j"]
            self.vector([a["effort"], a["hold"], a["friction"]], [-15.2, -15.2, 0])
        # r_com x (0,0,30) - r_load x F - M, about the translated pivot.
        load = load_at(result, "j", "b")
        self.vector(load["point_m"], [.35, -.4, .2])
        self.vector(load["force_N"], [-2, -3, 34])
        self.vector(load["moment_Nm"], [2.8, -15.2, -2.7])
        self.vector(load_at(result, "j", "world")["moment_Nm"], [-2.8, 15.2, 2.7])

    def test_quadratic_motion_inertia_and_nonuniform_rms(self):
        times = (0, .2, .55, .9, 1.4)
        law = lambda t: .1 + .4*t + .75*t*t
        req = single(times=times, law=law)
        req["bodies"]["b"]["com_m"] = [.4, 0, 0]
        req["axes"]["j"].update(coulomb=.2, viscous=.1)
        result = self.solved(req)
        candidate = result["drives"]["j"]["candidates"][0]
        moments = []
        for t, row, shaft in zip(times, result["frames"], candidate["history"]):
            a = row["axes"]["j"]
            v, angle = .4+1.5*t, law(t)
            effort = (4+3*.4**2)*1.5 + .2 + .1*v
            self.vector([a["speed"], a["acceleration"], a["apparent_inertia"],
                         a["effort"], a["hold"]], [v, 1.5, 4.48, effort, 0])
            self.vector(row["bodies"]["b"]["acceleration_m_s2"],
                        [.4*(-v*v*cos(angle)-1.5*sin(angle)),
                         .4*(-v*v*sin(angle)+1.5*cos(angle)), 0])
            self.assertAlmostEqual(shaft["motor_Nm"], effort/1.6+.12*3)
            self.assertAlmostEqual(shaft["inertia_ratio"], (4.48/4+.02)/.1)
            moments.append(effort/1.6+.12*3)
        checks = candidate["checks"]
        integral = sum((times[i]-times[i-1])*(moments[i-1]**2+moments[i]**2)/2
                       for i in range(1, len(times)))
        self.assertAlmostEqual(checks["motor.continuous_Nm"]["actual"], sqrt(integral/1.4))
        self.assertAlmostEqual(checks["motor.peak_Nm"]["actual"], moments[-1])
        self.assertEqual(checks["motor.peak_Nm"]["time_s"], times[-1])
        self.assertAlmostEqual(checks["motor.max_rad_s"]["actual"], 5)

    def test_screw_acceleration_and_hold(self):
        req = single("P", law=lambda t: t*t+.5*t)
        req["gravity_m_s2"][2] = -10
        result = self.solved(req)
        candidate = result["drives"]["j"]["candidates"][0]
        for row in candidate["history"]:
            # Output shaft sees 36 N through a 0.1 m/rad screw, plus screw inertia.
            self.assertAlmostEqual(row["reducer_Nm"], 36*.1/.9+.03*20)
            self.assertAlmostEqual(row["motor_Nm"], 4.6/1.6+.12*40)
            self.assertAlmostEqual(row["motor_hold_Nm"], 30*.1/.9/1.6)
            self.assertAlmostEqual(row["inertia_ratio"], ((3*.1**2+.03)/4+.02)/.1)
            self.assertGreater(row["transmission_loss_W"], 0)
            self.assertAlmostEqual(row["motor_power_W"], row["joint_power_W"]+
                                   row["transmission_loss_W"]+row["shaft_kinetic_rate_W"])
        self.assertEqual(result["frames"][0]["axes"]["j"]["units"]["effort"], "N")

    def test_braking_lowers_power_and_reverses_friction(self):
        req = single("P", law=lambda t: -t)
        req["gravity_m_s2"][2] = -10
        req["axes"]["j"].update(coulomb=2, viscous=1)
        result = self.solved(req)
        row = result["drives"]["j"]["candidates"][0]["history"][1]
        self.assertAlmostEqual(row["motor_Nm"], 27*.1*.9*.8/2)
        self.assertAlmostEqual(row["motor_rad_s"], -20)
        self.assertAlmostEqual(row["transmission_loss_W"], 27*(1-.9*.8))
        self.assertAlmostEqual(result["frames"][1]["balance"]["powers"]["friction_W"], 3)

    def test_reversal_incipient_friction(self):
        req = single(times=(-1, 0, 1), law=lambda t: -t*t)
        req["axes"]["j"].update(coulomb=2)
        result = self.solved(req)
        self.vector([r["axes"]["j"]["friction"] for r in result["frames"]], [2, -2, -2])
        self.assertAlmostEqual(result["frames"][1]["axes"]["j"]["effort"], -10)

    def test_decimal_uniform_speed_and_exact_ratings(self):
        times = (0, .1, .2, .3, .4, .5)
        for v in (.3, .9, 1., 1.5, 3.):
            req = single("P", times=times, law=lambda t: round(v*t, 10))
            req["motion"]["joints"][0].update(max_speed=v, max_step=round(.1*v, 10))
            for row in self.solved(req)["frames"]:
                self.assertEqual(row["axes"]["j"]["speed"], v)
                self.assertEqual(row["axes"]["j"]["acceleration"], 0.)
        req = single(law=lambda t: 1.5*t, times=(0, 1, 2))
        c = req["axes"]["j"]["candidates"][0]
        c.update(ratio=.2)
        c["motor"].update(max_rad_s=.3, max_inertia_ratio=1e6)
        self.solved(req)
        # Reduce the rating by one representable float, with the motion unchanged.
        c["motor"]["max_rad_s"] = nextafter(.3, 0)
        result = solve(req)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["drives"]["j"]["candidates"][0]["failed"], ["motor.max_rad_s"])

    def test_slow_deceleration_and_exact_dwell(self):
        req = single("P", law=lambda t: 1e-14*t-t*t)
        req["gravity_m_s2"][2] = -1e10
        req["axes"]["j"]["coulomb"] = 1e8
        result = solve(req)
        self.assertEqual(result["status"], "FAIL")  # Huge load remains an overload.
        first = result["frames"][0]
        self.assertEqual(first["axes"]["j"]["acceleration"], -2)
        self.assertGreater(first["axes"]["j"]["speed"], 0.)
        self.assertAlmostEqual(first["balance"]["powers"]["friction_W"], 1e-6, places=14)
        for row in result["drives"]["j"]["candidates"][0]["history"]:
            self.assertGreaterEqual(row["transmission_loss_W"], 0.)
        req = single(times=(0., 1., 2.), law=lambda t: 1e-14*t*t)
        req["axes"]["j"]["coulomb"] = 2
        initial = self.solved(req)["frames"][0]["axes"]["j"]
        self.assertEqual(initial["speed"], 0.)
        self.assertEqual(initial["friction"], 2)
        for row in req["motion"]["frames"]:
            row["given"]["j"] = .4
        for frame in self.solved(req)["frames"]:
            self.assertEqual(frame["axes"]["j"]["friction"], 0.)

    def test_body_frame_force_and_pre_rotation(self):
        req = single()
        req["motion"]["joints"][0]["rotation"] = [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]
        req["external"] = [dict(id="follower", body="b", frame="body", point_body_m=[0, 1, 0],
                                force_N=[2, 0, 0], moment_Nm=[[0, 0, i] for i in (3, 4, 5)])]
        result = self.solved(req)
        self.vector(load_at(result, "j", "b")["force_N"], [0, 0, 2])
        self.vector(load_at(result, "j", "b")["moment_Nm"], [-1, 0, 0])
        self.vector([f["axes"]["j"]["effort"] for f in result["frames"]], [-1, -2, -3])

    def test_two_rotations_gyroscopic_reaction(self):
        req = single(law=lambda t: t)
        req["motion"]["joints"].insert(0, dict(id="k", type="R", axis=[1, 0, 0], limits=[-3, 3],
                                               parent="b", child="end", origin_m=[0, 0, 0]))
        for row in req["motion"]["frames"]:
            row["given"]["k"] = 2*row["time_s"]
        req["bodies"]["end"] = deepcopy(req["bodies"]["b"])
        req["axes"]["k"] = deepcopy(req["axes"]["j"])
        result = self.solved(req)
        end = result["frames"][0]["bodies"]["end"]
        self.vector(end["omega_rad_s"], [2, 0, 1])
        self.vector(end["alpha_rad_s2"], [0, 2, 0])
        # I*alpha=(0,6,0), omega x I*omega=(0,-4,0).
        self.vector(load_at(result, "k", "end")["moment_Nm"], [0, 2, 0])

    def test_radial_slide_coriolis_and_moving_reference(self):
        req = single(law=lambda t: t)
        req["motion"]["joints"].append(dict(id="p", type="P", parent="b", child="tip",
                                            limits=[0, 2], axis=[1, 0, 0], origin_m=[0, 0, 0]))
        for row in req["motion"]["frames"]:
            row["given"]["p"] = .6+.4*row["time_s"]
        req["bodies"]["tip"] = deepcopy(req["bodies"]["b"])
        req["axes"]["p"] = single("P")["axes"]["j"]
        result = self.solved(req)
        initial = result["frames"][0]
        self.vector(initial["bodies"]["tip"]["acceleration_m_s2"], [-.6, .8, 0])
        self.vector(load_at(result, "p", "b")["point_m"], [.95, -.4, .2])
        self.assertAlmostEqual(initial["axes"]["p"]["effort"], -1.8)
        self.assertAlmostEqual(initial["axes"]["j"]["effort"], 1.44)

    def test_distance_analytic_tie_force_and_constrained_acceleration(self):
        result = self.solved(example("closed"))
        for row in result["frames"]:
            x = .3+.3*row["time_s"]
            z = sqrt(1-x*x)
            a = -.3**2/z**3
            thrust = 3*(9.81+a)/z
            x_axis, z_axis = row["axes"]["x"], row["axes"]["z"]
            self.vector([z_axis["speed"], z_axis["acceleration"]], [-.3*x/z, a], 7)
            self.assertAlmostEqual(x_axis["apparent_inertia"], 2+3*x*x/z**2, places=7)
            self.assertAlmostEqual(x_axis["effort"], -thrust*x, places=7)
            self.assertAlmostEqual(x_axis["hold"], -3*9.81*x/z, places=7)
            self.assertAlmostEqual(row["closures"]["tie"]["tension_N"], -thrust, places=7)
            self.vector(load_at(result, "tie", "drive", row["time_s"])["force_N"],
                        [x*thrust, 0, -z*thrust], 7)
            self.assertIsNone(z_axis["apparent_inertia"])
            self.assertEqual(z_axis["effort"], 0.)

    def test_three_row_point_closure_and_passive_friction(self):
        req = single("P", law=lambda t: t*t)
        req["gravity_m_s2"][2] = -10
        j = req["motion"]["joints"][0]
        j.update(axis=[1, 0, 0], origin_m=[0, 0, 0])
        parent = "world"
        for axis, unit in zip(("x", "y", "z"), ([1, 0, 0], [0, 1, 0], [0, 0, 1])):
            req["motion"]["joints"].append(dict(j, id=axis, parent=parent, child=axis, axis=unit))
            req["bodies"][axis] = deepcopy(req["bodies"]["b"])
            req["axes"][axis] = dict(coulomb=0, viscous=0, candidates=[])
            parent = axis
        req["axes"]["x"]["viscous"] = 2
        req["motion"]["constraints"] = [
            dict(id="seat", type="coincident", a=dict(body="b", point_m=[0, 0, 0]),
                 b=dict(body="z", point_m=[0, 0, 0]))]
        result = self.solved(req)
        for row in result["frames"]:
            t = row["time_s"]
            self.vector(row["closures"]["seat"]["force_on_a_N"], [-18-4*t, 0, -30], 7)
            self.assertAlmostEqual(row["axes"]["j"]["effort"], 24+4*t)
            self.assertAlmostEqual(row["axes"]["j"]["apparent_inertia"], 12)

    def test_closed_count_and_force_singularity_block_export(self):
        req = example("closed")
        tie = req["motion"]["constraints"][0]
        req["motion"]["constraints"].append(dict(tie, id="duplicate"))
        req["motion"]["expected_closure_rank"] = 1
        result = solve(req)
        self.assertEqual(result["motion"]["status"], "SOLVED")
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["diagnostics"][0]["reason"], "actuation_count")
        self.assertEqual(result["loads"], [])
        req = example("closed")
        req["motion"]["joints"][0]["limits"] = [0, 2]
        req["motion"]["joints"][1]["limits"] = [-1, 1]
        for row in req["motion"]["frames"]:
            row["given"] = dict(x=1, z=0)
        result = solve(req)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["diagnostics"][0]["reason"], "passive_singular")
        self.assertFalse(result["loads"] or result["drives"])

    def test_underdetermined_motion_and_passive_jump(self):
        req = single()
        req["motion"]["allow_redundancy"] = True
        req["motion"]["frames"][0]["given"] = {}
        self.assertEqual(solve(req)["status"], "UNVERIFIED")
        req = example("closed")
        req["motion"]["joints"][1]["limits"] = [-1, 1]
        for row, z in zip(req["motion"]["frames"], (.8, .8, -.8)):
            row["given"] = dict(x=.6, z=z)
        result = solve(req)
        self.assertEqual(result["diagnostics"][0]["reason"], "passive_branch_change")
        self.assertFalse(result["loads"] or result["drives"])
        self.assertEqual(len(result["frames"]), 2)

    def test_motion_failure_and_differentiated_speed(self):
        req = single(law=lambda t: t*t)
        req["motion"]["joints"][0]["max_speed"] = 1.5
        result = solve(req)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["motion"]["status"], "SOLVED")
        self.assertEqual(result["diagnostics"][0]["reason"], "differentiated_speed")
        req["motion"]["frames"][-1]["given"]["j"] = 20
        failed = solve(req)
        self.assertEqual(failed["status"], "FAIL")
        self.assertIn("joint_limit", failed["motion"]["diagnostics"])
        self.assertFalse(failed["loads"] or failed["drives"])

    def test_insufficient_drive_and_recovery_by_reselection(self):
        req = example()
        original = deepcopy(req)
        result = self.solved(req)
        self.assertEqual(req, original)
        self.assertEqual(result["drives"]["tilt"]["selected"], "heavy-24")
        weak = next(c for c in result["drives"]["tilt"]["candidates"] if c["id"] == "light-6")
        self.assertGreater(weak["checks"]["motor.peak_Nm"]["deficit"], 4.)
        self.assertIn("motor.max_inertia_ratio", weak["failed"])
        req["axes"]["tilt"]["candidates"] = req["axes"]["tilt"]["candidates"][:1]
        self.assertEqual(solve(req)["status"], "FAIL")
        overloaded = solve(example("bad"))
        self.assertEqual(overloaded["status"], "FAIL")
        self.assertTrue(overloaded["loads"])
        self.assertIsNone(overloaded["drives"]["tilt"]["selected"])
        feed = overloaded["drives"]["feed"]["candidates"][0]
        self.assertEqual(feed["failed"], ["motor.hold_Nm"])
        self.assertEqual(feed["checks"]["motor.hold_Nm"]["time_s"], .5)
        self.assertGreater(feed["checks"]["motor.hold_Nm"]["deficit"], .038)

    def test_independent_rating_limits(self):
        for part, metric in (("motor", "max_rad_s"), ("reducer", "max_rad_s"),
                             ("motor", "continuous_Nm"), ("reducer", "continuous_Nm"),
                             ("motor", "max_inertia_ratio"), ("reducer", "hold_Nm")):
            req = single("P", law=lambda t: t)
            req["gravity_m_s2"][2] = -10
            req["axes"]["j"]["candidates"][0][part][metric] = .001
            result = solve(req)
            self.assertEqual(result["status"], "FAIL")
            failures = result["drives"]["j"]["candidates"][0]["failed"]
            self.assertEqual(failures, [part+"."+metric])

    def test_revised_preserves_overload_and_previous_candidates(self):
        bad, revised = example("bad"), example("revised")
        failed, result = solve(bad), self.solved(revised)
        self.assertEqual(failed["frames"], result["frames"])
        for name, selected in (("feed", "ball-20"), ("tilt", "heavy-100")):
            self.assertEqual(result["drives"][name]["selected"], selected)
            for old in failed["drives"][name]["candidates"]:
                self.assertIn(old, result["drives"][name]["candidates"])
            revised["axes"][name]["candidates"].pop()
        self.assertEqual(bad, revised)
        self.assertNotEqual(failed["input_sha256"], result["input_sha256"])

    def test_field_order_digest_and_load_binding(self):
        for name in ("good", "bad", "revised", "closed"):
            req = example(name)
            result = solve(req)
            self.assertEqual(result, solve(reversed_fields(req)))
            canonical = json.dumps(req, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
            digest = sha256(canonical.encode()).hexdigest()
            self.assertEqual(result["input_sha256"], digest)
            self.assertFalse(result["safety_release"] or result["engineering_release"] or
                             result["continuous_check"])
            self.assertEqual(result["native_status"], "NOT_RUN")
            for item in result["loads"]:
                self.assertEqual(item["input_sha256"], digest)
                self.assertEqual(item["frame"], "world")
                self.assertEqual(item["units"], dict(point="m", time="s", force="N", moment="N*m"))
            n = len(req["motion"]["joints"])+len(req["motion"].get("constraints", []))
            self.assertEqual(len(result["loads"]), 2*n*len(req["motion"]["frames"]))

    def test_tie_break_and_zero_hold_rating(self):
        req = single(law=lambda t: t)
        options = req["axes"]["j"]["candidates"]
        options[0]["motor"]["hold_Nm"] = 0
        options.append(dict(deepcopy(options[0]), id="a"))
        result = self.solved(req)
        self.assertEqual(result["drives"]["j"]["selected"], "a")
        options.reverse()
        self.assertEqual(result["drives"], solve(req)["drives"])
        req["external"] = [dict(id="load", body="b", point_body_m=[0, 0, 0], frame="world",
                                force_N=[0, 0, 0], moment_Nm=[0, 0, 1])]
        bad = solve(req)
        self.assertEqual(bad["status"], "FAIL")
        self.assertIsNone(bad["drives"]["j"]["candidates"][0]["max_utilization"])

    def test_invalid_data_is_never_an_engineering_result(self):
        for path, value in [
            (("schema",), True), (("units", "length"), "mm"), (("motion", "units", "angle"), "deg"),
            (("motion", "frames", 1, "time_s"), 1e-8), (("motion", "frames", 2, "given", "feed"), True),
            (("motion", "frames", 0, "poses"), {}), (("gravity_m_s2",), [True, 0, 0]),
            (("bodies", "deck", "mass_kg"), False), (("bodies", "grip", "com_m", 2), float("nan")),
            (("bodies", "grip", "inertia_kg_m2", 0, 0), 0.),
            (("bodies", "grip", "inertia_kg_m2", 0, 1), .1),
            (("bodies", "grip", "inertia_kg_m2", 1, 1), 1.),
            (("external", 0, "force_N"), [[0, 0, 0]]), (("external", 0, "frame"), "mixed"),
            (("external", 1, "body"), "world"), (("external", 1, "id"), "process"),
            (("axes", "feed", "coulomb"), -1), (("axes", "tilt", "candidates", 0, "id"), "heavy-24"),
            (("axes", "tilt", "candidates", 1, "efficiency"), 1.001),
            (("axes", "feed", "candidates", 0, "lead_m_per_rev"), 0),
            (("axes", "feed", "candidates", 0, "motor", "hold_Nm"), 100.),
            (("axes", "feed", "candidates", 0, "reducer", "peak_Nm"), float("inf")),
            (("axes", "feed", "candidates", 0, "ratio"), 10**400),
            (("loads",), []), (("bodies", "ghost"), {}), (("axes", "clamp"), {}),
        ]:
            with self.subTest(path=path):
                req = example()
                node = req
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = value
                with self.assertRaises(ValueError):
                    solve(req)
