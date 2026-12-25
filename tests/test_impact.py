"""Closed-form limiting cases and explicit non-completion of a single stroke."""
from copy import deepcopy
import json
from math import atan, exp, pi, sqrt
from pathlib import Path
import unittest

from mechrunbook.impact import solve, tools


EXAMPLE = Path(__file__).resolve().parents[1]/"examples/impact/stop.json"


def stop(**changes):
    return dict(json.loads(EXAMPLE.read_bytes()), **changes)


def ideal(**changes):
    q = stop(drive_N=0, gap_mm=0, normal_N=0, viscous_Ns_m=0, damper_Ns_m=0)
    q.update(changes)
    return q


class Impact(unittest.TestCase):
    def test_lossless_strike(self):
        req = ideal()
        result = solve(req)
        self.assertFalse(tools()["engineering_release"])
        self.assertTrue(result["convergence"]["passed"])
        self.assertEqual(result["screening_status"], "PASS")
        self.assertEqual(result["status"], "UNVERIFIED")
        k = 206000*24*4**3/(4*80**3)*1000
        omega = sqrt(k/3)
        expected = .2*sqrt(k*3)
        self.assertAlmostEqual(result["events"]["separation_s"], pi/omega, places=10)
        self.assertAlmostEqual(result["events"]["peak_compression_s"], pi/(2*omega), places=10)
        self.assertAlmostEqual(result["peaks"]["reaction_N"], expected, places=7)
        self.assertAlmostEqual(result["peaks"]["stress_MPa"], 6*expected*80/(24*16), places=7)
        self.assertAlmostEqual(result["peaks"]["compression_mm"], 200/omega, places=8)
        self.assertAlmostEqual(result["peaks"]["rebound_mm_s"], 200, places=7)
        self.assertLess(result["analytic"]["maximum"], 1e-8)
        self.assertAlmostEqual(result["energy"]["kinetic_J"], .06, places=11)

    def test_damped_loading_then_undamped_unloading(self):
        req = ideal(damper_Ns_m=350)
        result = solve(req)
        # Exact velocity zero for x = (v0/wd) exp(-alpha t) sin(wd t).
        w = sqrt(154500/3)
        alpha = 350/6
        wd = sqrt(w*w-alpha*alpha)
        tm = atan(wd/alpha)/wd
        ratio = exp(-alpha*tm)
        self.assertAlmostEqual(result["events"]["contact_duration_s"], tm+pi/(2*w), places=10)
        self.assertAlmostEqual(result["peaks"]["compression_mm"], 200*ratio/w, places=8)
        self.assertAlmostEqual(result["peaks"]["rebound_mm_s"], 200*ratio, places=7)
        self.assertAlmostEqual(result["energy"]["damper_loss_J"], .06*(1-ratio*ratio), places=9)
        self.assertGreater(result["peaks"]["reaction_N"], result["peaks"]["spring_N"])
        unloading = [s for s in result["history"] if s["phase"] == "rebound"]
        self.assertTrue(unloading and all(s["damper_N"] == 0 for s in unloading))
        self.assertTrue(all(s["reaction_N"] >= 0 for s in result["history"]))

    def test_dry_friction_work_on_both_legs(self):
        result = solve(ideal(gap_mm=1, normal_N=40, mu_k=.1, mu_s=.15))
        k, friction = 154500, 4
        impact_energy = .06-friction*.001
        x = (sqrt(friction**2+2*k*impact_energy)-friction)/k
        exit_energy = impact_energy - 2*friction*x
        self.assertAlmostEqual(result["peaks"]["compression_mm"], 1000*x, places=8)
        self.assertAlmostEqual(result["energy"]["friction_loss_J"], .06-exit_energy, places=9)
        self.assertAlmostEqual(result["peaks"]["rebound_mm_s"], 1000*sqrt(2*exit_energy/3), places=7)
        for row in result["history"]:
            self.assertLessEqual(row["dry_friction_N"]*row["velocity_mm_s"], 0)

    def test_complete_balance_and_damage(self):
        req = stop()
        original = deepcopy(req)
        result = solve(req)
        self.assertEqual(req, original)
        events = result["events"]
        self.assertEqual(events["ending"], "SEPARATED")
        self.assertLess(events["contact_s"], events["peak_compression_s"])
        self.assertLess(events["peak_compression_s"], events["separation_s"])
        energy = result["energy"]
        losses = sum(energy[k] for k in ("friction_loss_J", "viscous_loss_J", "damper_loss_J"))
        self.assertAlmostEqual(energy["kinetic_J"]+energy["elastic_J"]+losses, .062, places=10)
        self.assertLess(energy["max_relative_residual"], 1e-8)
        stress = result["peaks"]["stress_MPa"]
        amplitude = stress*600/(1200-stress)
        self.assertAlmostEqual(result["fatigue"]["equivalent_MPa"], amplitude)
        self.assertAlmostEqual(result["fatigue"]["damage"], (amplitude/140)**5)
        t = [s["t_s"] for s in result["history"]]
        self.assertEqual(t, sorted(t))
        self.assertAlmostEqual(t[-1], events["separation_s"])

    def test_coupled_stiffness_deflection_and_root_stress(self):
        a = solve(ideal())
        req = ideal()
        req["beam"]["thickness_mm"] = 8
        b = solve(req)
        self.assertAlmostEqual(b["stiffness_N_mm"]/a["stiffness_N_mm"], 8)
        self.assertAlmostEqual(a["peaks"]["compression_mm"]/b["peaks"]["compression_mm"], sqrt(8))
        self.assertAlmostEqual(a["peaks"]["stress_MPa"]/b["peaks"]["stress_MPa"], sqrt(2))

    def test_incomplete_contact_does_not_pass(self):
        for case, ending in ((stop(drive_N=-100), "NO_CONTACT"),
                             (stop(normal_N=500, mu_k=.01, mu_s=.5), "STUCK"),
                             (ideal(gap_mm=0, drive_N=100, damper_Ns_m=600), "NO_RELEASE")):
            with self.subTest(ending=ending):
                result = solve(case)
                self.assertEqual(result["events"]["ending"], ending)
                self.assertEqual(result["status"], "FAIL")
                self.assertIn("event."+ending, result["failed"])
                self.assertIsNone(result["fatigue"])

    def test_truncation_before_and_after_first_contact(self):
        for horizon in (.002, .009, .014):
            req = stop()
            req["integration"]["horizon_s"] = horizon
            result = solve(req)
            self.assertEqual(result["events"]["ending"], "HORIZON")
            self.assertIn("integration.truncated", result["pending"])
            self.assertEqual(result["screening_status"], "UNVERIFIED")
            self.assertIsNone(result["fatigue"])

    def test_numerical_gates(self):
        req = stop()
        req["integration"].update(step_s=.0016, relative_tol=1e-9, energy_tol=1e-9)
        result = solve(req)
        self.assertFalse(result["convergence"]["passed"])
        self.assertIn("integration.energy", result["pending"])
        self.assertIn("integration.refinement", result["pending"])
        self.assertEqual(result["screening_status"], "UNVERIFIED")
        self.assertIsNone(result["fatigue"])
        req["integration"]["step_s"] = .003
        result = solve(req)
        self.assertIn("integration.step_too_large", result["pending"])
        self.assertFalse(result["history"])

    def test_duty_and_material_evidence(self):
        req = stop(basis="documented")
        self.assertEqual(solve(req)["status"], "UNVERIFIED")
        req["fatigue"]["basis"] = "documented"
        result = solve(req)
        self.assertEqual(result["status"], "PASS")
        self.assertFalse(result["engineering_release"])
        req["fatigue"]["min_amplitude_MPa"] = 110
        result = solve(req)
        self.assertIn("fatigue.outside_curve", result["pending"])
        self.assertIsNone(result["fatigue"]["life_cycles"])
        result = solve(stop(fatigue=None))
        self.assertIn("fatigue.missing_curve", result["pending"])
        self.assertIsNone(result["fatigue"])

    def test_fatigue_failure_and_unmodelled_yield(self):
        result = solve(stop(cycles=10**7))
        self.assertEqual(result["failed"], ["damage"])
        self.assertEqual(result["status"], "FAIL")
        result = solve(stop(speed_mm_s=550))
        self.assertIn("stress_MPa", result["failed"])
        self.assertIn("beam.yield_reached", result["pending"])
        self.assertIsNone(result["fatigue"])

    def test_invalid_inputs(self):
        for changes in (dict(mass_kg=True), dict(mu_s=.01), dict(drive_N=float("nan")),
                        dict(speed_mm_s=-1), dict(cycles=1.5), dict(unknown=7)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                solve(stop(**changes))
        req = stop()
        req["integration"]["step_s"] = 1e-9
        with self.assertRaisesRegex(ValueError, "coarse steps"):
            solve(req)
