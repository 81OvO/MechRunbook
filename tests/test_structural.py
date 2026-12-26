"""Closed-form witnesses, coverage gaps, history and physical input checks."""

from copy import deepcopy
import json
from math import pi, sqrt
from pathlib import Path
import random
import unittest

from mechrunbook.structural import binding, review
from mechrunbook.structural.fatigue import _closed_pairs, estimate


EXAMPLE = Path(__file__).resolve().parents[1]/"examples"/"structural"


def fixture(name="press"):
    return json.loads((EXAMPLE/(name+".json")).read_bytes())


def rebound(request):
    previous = request["history"][-1] if request["history"] else None
    request["evidence"]["binding"] = binding(request["plan"], previous)
    return review(request)


def transfer(req):
    return req["evidence"]["cases"]["transfer"]


def local(req):
    return transfer(req)["regions"]["corner"]


def stress_result(out):
    return out["cases"]["transfer"]["regions"]["corner"]["candidates"]["cell1-g1"]


class Structural(unittest.TestCase):
    def test_press(self):
        req = fixture()
        saved = deepcopy(req)
        out = review(req)
        self.assertEqual(req, saved)
        self.assertEqual(out["status"], "PASS")
        self.assertAlmostEqual(out["mass"]["installed_kg"], 4.85)
        self.assertAlmostEqual(out["mass"]["gross_if_loaded_kg"], 7.85)
        self.assertAlmostEqual(out["mass"]["attached_if_loaded_kg"], 3.85)
        self.assertAlmostEqual(out["mass"]["terminal_if_loaded_weight_N"], 36)
        case = out["cases"]["transfer"]
        self.assertAlmostEqual(case["peak_mm"], .5)
        self.assertAlmostEqual(case["mode"]["rayleigh_Hz"], 60/sqrt(1.5))
        self.assertEqual(case["loaded_ranges_inclusive"], [[1, 2]])
        self.assertEqual(case["repeats"], 1620000)
        item = stress_result(out)
        self.assertAlmostEqual(item["element"]["error_MPa"], 0)
        self.assertAlmostEqual(item["damage"]["goodman"]["upper"], .0162)
        self.assertEqual(item["damage"]["max_mean"]["lower"], 0)
        self.assertFalse(out["engineering_release"])

    def test_local_failure_survives_missing_other_evidence(self):
        req = fixture("notch")
        transfer(req)["mode"] = None
        out = review(req)
        self.assertEqual(out["status"], "FAIL")
        self.assertAlmostEqual(stress_result(out)["damage"]["goodman"]["lower"], 1.62)
        self.assertIn("transfer.corner.mesh.not_stable", out["pending"])
        self.assertIn("transfer.modal.no_witness", out["pending"])
        self.assertTrue(any("max_mean.damage" in v for v in out["failed"]))

    def test_input_errors(self):
        for mutate in (
                lambda d: d.update(schema=True),
                lambda d: d["evidence"].update(status="PASS"),
                lambda d: d["plan"]["loads"]["items"].append(["carrier", "tool", .25]),
                lambda d: d["plan"]["loads"]["items"].pop(),
                lambda d: d["plan"]["spectrum"]["transfer"]["path"][1].__setitem__(0, 0),
                lambda d: d["plan"]["spectrum"]["transfer"]["path"][-1].__setitem__(1, True),
                lambda d: d["plan"]["material"]["sn"].__setitem__(1, [1000, 250, 190]),
                lambda d: transfer(d)["response"][0][3].__setitem__(0, float("inf")),
                lambda d: transfer(d)["response"][0].__setitem__(1, False),
                lambda d: transfer(d)["response"][0].__setitem__(4, [10, 9]),
                lambda d: local(d)["samples"][0].update(stress_MPa=[[3]]),
                lambda d: local(d)["samples"][0].update(extra_directions=[[0, 0, 0]]),
                lambda d: local(d)["samples"][0]["element"].update(barycentric=[0, 0, 0, 0]),
                lambda d: local(d)["refinement"].append([512, 5])):
            req = fixture()
            mutate(req)
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                review(req)

    def test_unknown_targets_and_other_sources(self):
        for source in ("beam", "rigid", "measurement"):
            req = fixture()
            req["evidence"]["source"] = source
            self.assertEqual(review(req)["status"], "UNVERIFIED")
        req = fixture()
        req["plan"]["limits"].update(displacement_mm=None, first_Hz=None)
        out = rebound(req)
        self.assertIn("transfer.displacement.no_limit", out["pending"])
        self.assertIn("transfer.modal.no_limit", out["pending"])
        req["plan"]["material"]["sn"] = None
        out = rebound(req)
        self.assertIn("transfer.corner.cell1-g1.no_curve", out["pending"])
        self.assertNotIn("damage", stress_result(out))

    def test_terminal_force_and_payload(self):
        req = fixture()
        # Classifying the carrier on the wrong side of the force cut adds 2.5 N.
        req["plan"]["loads"]["items"][1][1] = "tool"
        out = rebound(req)
        self.assertAlmostEqual(out["cases"]["transfer"]["force_error_N"], 2.5)
        self.assertEqual(out["status"], "FAIL")
        req = fixture()
        transfer(req)["response"][1][1] = 0
        self.assertIn("transfer.response.time_or_payload[1]", review(req)["failed"])
        req["plan"]["spectrum"]["transfer"]["path"][2][4][0] = 5
        self.assertAlmostEqual(rebound(req)["cases"]["transfer"]["force_error_N"], 15)

    def test_empty_cycle_cannot_qualify_payload(self):
        req = fixture()
        for row in req["plan"]["spectrum"]["transfer"]["path"]:
            row[1] = False
        for row in transfer(req)["response"]:
            row[1] = 0
            row[2] = [0, 0, -6]
        self.assertIn("payload.unexercised", rebound(req)["pending"])

    def test_vector_peak_and_frequency_limits(self):
        req = fixture()
        transfer(req)["response"][2][3] = [.4, .4, .4]
        req["plan"]["limits"].update(displacement_mm=.6, first_Hz=55)
        out = rebound(req)
        self.assertAlmostEqual(out["cases"]["transfer"]["peak_mm"], .4*sqrt(3))
        self.assertIn("transfer.displacement.over_limit", out["failed"])
        self.assertIn("transfer.modal.below_limit", out["failed"])

    def test_eigenvectors_and_skipped_first_mode(self):
        req = fixture()
        mode = transfer(req)["mode"]
        mode["shape"] = [1, 1]
        self.assertIn("transfer.modal.eigenpair", review(req)["failed"])
        mode["shape"] = [0, -1]
        for row in transfer(req)["response"]:
            row[4] = [90]
        witness = review(req)["cases"]["transfer"]["mode"]
        self.assertTrue(witness["matches_history"])
        self.assertAlmostEqual(witness["residual"], 0)
        self.assertFalse(witness["first"])
        mode["M"][0][1] = 2
        with self.assertRaises(ValueError):
            review(req)
        mode["M"][1][0] = 2
        with self.assertRaises(ValueError):
            review(req)

    def test_known_modal_failure_with_missing_frames(self):
        for missing in (0, 1, 3, 4):
            req = fixture()
            rows = transfer(req)["response"]
            rows[2][4][0] = 3
            rows[missing][4] = []
            out = review(req)
            case = out["cases"]["transfer"]
            self.assertEqual(out["status"], "FAIL")
            self.assertIn("transfer.modal.below_limit", out["failed"])
            self.assertIn("transfer.modal.incomplete", out["pending"])
            self.assertEqual((case["frequency_frame"], case["min_first_Hz"]), (2, 3))
            self.assertEqual(case["mode"]["frame"], 1)
            self.assertIs(case["mode"]["matches_history"], None if missing == 1 else True)

    def test_modal_witness_survives_missing_history(self):
        req = fixture()
        run = transfer(req)
        run["response"][3][4] = []
        run["mode"]["shape"] = [1, 1]
        self.assertIn("transfer.modal.eigenpair", review(req)["failed"])
        run["response"] = []
        run["mode"]["shape"] = [1, 0]
        run["mode"]["K"][0][0] = 1.5*(2*pi*3)**2
        out = review(req)
        self.assertIn("transfer.modal.below_limit", out["failed"])
        self.assertIn("transfer.modal.witness_frame_missing", out["pending"])
        self.assertAlmostEqual(out["cases"]["transfer"]["mode"]["rayleigh_Hz"], 3)
        self.assertNotIn("min_first_Hz", out["cases"]["transfer"])

    def test_stress_and_mesh_checks_survive_partial_evidence(self):
        req = fixture()
        point = local(req)["samples"][0]
        point["stress_MPa"] = [[0]*6]
        out = review(req)
        self.assertEqual(out["status"], "UNVERIFIED")
        self.assertIn("transfer.corner.cell1-g1.element_frame_missing", out["pending"])
        point["stress_MPa"][0][0] = 250
        out = review(req)
        self.assertIn("transfer.corner.cell1-g1.elastic_limit", out["failed"])
        self.assertIn("transfer.corner.cell1-g1.incomplete_tensor_history", out["pending"])
        point["stress_MPa"] = []
        point["element"]["u_mm"][1][0] *= 20
        out = review(req)
        self.assertIn("transfer.corner.cell1-g1.elastic_limit", out["failed"])
        self.assertIsNone(stress_result(out)["element"]["matches"])
        local(req)["samples"] = []
        local(req)["refinement"][-1][1] = 260
        self.assertIn("transfer.corner.mesh.elastic_limit", review(req)["failed"])

    def test_coupled_mode(self):
        req = fixture()
        mode = transfer(req)["mode"]
        # (1,1) has unit generalized eigenvalue before scaling K by omega squared.
        w = 2*pi*60/sqrt(1.5)
        mode.update(shape=[2, 2], M=[[2, 1], [1, 2]],
                    K=[[4*w*w, -w*w], [-w*w, 4*w*w]])
        self.assertEqual(review(req)["status"], "PASS")

    def test_static_and_stroke_not_counted_as_cycles(self):
        req = fixture()
        schedule = req["plan"]["spectrum"]["transfer"]
        schedule.update(kind="stroke", hours=0)
        out = rebound(req)
        self.assertNotIn("damage", stress_result(out))
        self.assertIsNone(out["cases"]["transfer"]["repeats"])
        schedule.update(kind="static", path=[schedule["path"][1]])
        run = transfer(req)
        run["mode"]["frame"] = 0
        run["response"] = [run["response"][1]]
        for rg in run["regions"].values():
            p = rg["samples"][0]
            p["element"]["frame"] = 0
            p["stress_MPa"] = [p["stress_MPa"][1]]
        out = rebound(req)
        self.assertEqual(out["status"], "PASS")
        self.assertNotIn("damage", stress_result(out))
        schedule["hours"] = 1
        with self.assertRaises(ValueError):
            rebound(req)

    def test_missing_or_open_evidence(self):
        for edit in (lambda d: transfer(d)["response"].pop(),
                     lambda d: transfer(d)["response"][0].__setitem__(4, []),
                     lambda d: transfer(d)["regions"].pop("corner"),
                     lambda d: local(d).update(samples=[]),
                     lambda d: local(d)["samples"][0]["stress_MPa"].pop(),
                     lambda d: local(d)["samples"][0]["stress_MPa"][-1].__setitem__(0, .1),
                     lambda d: d["evidence"]["pressure"].clear(),
                     lambda d: d["evidence"]["pressure"]["rail"].append([80, 6])):
            req = fixture()
            edit(req)
            self.assertEqual(review(req)["status"], "UNVERIFIED")
        req = fixture()
        del req["plan"]["regions"]["corner"]
        del transfer(req)["regions"]["corner"]
        self.assertIn("missing.local", rebound(req)["pending"])

    def test_tet10_and_shear(self):
        req = fixture()
        p = local(req)["samples"][0]
        elem = p["element"]
        # Pure xy shear. A quadratic term is differentiated at a non-central point.
        nodes = elem["nodes_mm"]
        for i, j in ((0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3)):
            nodes.append([(x+y)/2 for x, y in zip(nodes[i], nodes[j])])
        elem["barycentric"] = [.1, .2, .3, .4]
        elem["u_mm"] = [[y*y/48000, 0, 0] for x, y, z in nodes]
        # y=3, tau=G*2*y/48000=10 MPa.
        p["stress_MPa"] = [[0, 0, 0, t, 0, 0] for t in [0, 10, 0, -10, 0]]
        local(req)["refinement"] = [[n, 10*sqrt(3)] for n in (1, 8, 64)]
        out = review(req)
        self.assertEqual(out["status"], "PASS")
        item = stress_result(out)
        self.assertAlmostEqual(item["element"]["stress_MPa"][3], 10)
        self.assertAlmostEqual(item["damage"]["goodman"]["peak_amplitude_MPa"], sqrt(3)*10)
        elem["u_mm"][2][0] *= 1.2
        self.assertIn("transfer.corner.cell1-g1.tensor_mismatch", review(req)["failed"])
        nodes[4][0] = 4.9
        with self.assertRaises(ValueError):
            review(req)

    def test_bound_is_separate_from_candidates(self):
        req = fixture()
        req["plan"]["regions"]["corner"]["points"] = 20
        local(req)["bounds"] = dict(points=20, goodman_MPa=22, raw_MPa=22)
        out = rebound(req)
        self.assertEqual(out["status"], "UNVERIFIED")
        region = out["cases"]["transfer"]["regions"]["corner"]
        self.assertAlmostEqual(region["bounds"]["conditional_upper"], 2*.0162)
        self.assertAlmostEqual(stress_result(out)["damage"]["goodman"]["upper"], .0162)
        local(req)["bounds"]["raw_MPa"] = 15
        self.assertEqual(review(req)["status"], "FAIL")

    def test_damage_intervals_and_no_double_mean_correction(self):
        mat = fixture()["plan"]["material"]
        def calc(values, reps=1):
            seq = [[x, 0, 0, 0, 0, 0] for x in values]
            return estimate(seq, mat, reps, [])
        out = calc([120, -40, 120])
        self.assertAlmostEqual(out["goodman"]["peak_amplitude_MPa"], 80/(1-40/450))
        self.assertAlmostEqual(out["max_mean"]["peak_amplitude_MPa"], 80)
        self.assertAlmostEqual(out["max_mean"]["upper"], 1e-6)
        out = calc([120, -40, 120], 1e6)
        self.assertAlmostEqual(out["max_mean"]["lower"], 1)
        self.assertLess(out["goodman"]["upper"], 1)
        self.assertIsNone(calc([230, -230, 230])["goodman"]["upper"])
        self.assertIsNone(calc([500, 450, 500])["goodman"]["upper"])
        req = fixture()
        req["plan"]["spectrum"]["transfer"]["hours"] = 150000
        out = rebound(req)
        self.assertEqual(out["status"], "UNVERIFIED")
        self.assertLess(stress_result(out)["damage"]["goodman"]["lower"], 1)

    def test_reversals_and_period_boundary(self):
        mat = fixture()["plan"]["material"]
        for offset in range(6):
            values = [0, 100, 50, 90, -100, -100]
            values = values[offset:]+values[:offset]
            seq = [[v, 0, 0, 0, 0, 0] for v in values+[values[0]]]
            damage = estimate(seq, mat, 1e6, [[-3, 0, 0]])["goodman"]
            self.assertAlmostEqual(damage["lower"], 1)
            self.assertAlmostEqual(damage["upper"], 1.01)
        rng = random.Random(41)
        for _ in range(250):
            seq = [rng.randrange(-5, 6) for i in range(rng.randrange(2, 70))]
            # Conservation of closed path variation for full cycles.
            self.assertEqual(2*sum(abs(seq[i]-seq[j]) for i, j in _closed_pairs(seq)),
                             sum(abs(v-seq[i-1]) for i, v in enumerate(seq)))

    def test_dependency_invalidation_and_history(self):
        for key, change in (("revision", lambda p: p.update(revision="P3")),
                            ("geometry", lambda p: p["geometry"].update(slide="e"*64)),
                            ("boundary", lambda p: p.update(boundary="spring")),
                            ("solver", lambda p: p.update(solver="new")),
                            ("material", lambda p: p["material"].update(nu=.27)),
                            ("loads", lambda p: p["loads"].update(payload_kg=8)),
                            ("spectrum", lambda p: p["spectrum"]["transfer"].update(hours=2400))):
            req = fixture()
            change(req["plan"])
            out = review(req)
            self.assertEqual(out["stale"], [key])
            self.assertFalse(out["cases"])
            self.assertEqual(out["status"], "UNVERIFIED")
        req, old = fixture(), fixture("notch")
        req["history"].append(dict(plan=old["plan"], evidence=old["evidence"]))
        out = rebound(req)
        self.assertEqual(out["status"], "PASS")
        self.assertEqual(out["history"][0]["status"], "FAIL")
        req["history"].clear()
        self.assertEqual(review(req)["stale"], ["previous"])
