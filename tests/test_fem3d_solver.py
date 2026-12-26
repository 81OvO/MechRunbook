"""Analytical solids, springs, open-side modes, cyclic bounds and negative tests."""

from copy import deepcopy
import json
from math import cos, pi, sqrt
import unittest

from mechrunbook.fem3d.life import evaluate
from mechrunbook.fem3d.solver import solve


try:
    import numpy as np
    import scipy
except ImportError:
    scipy = None


def single(*loads):
    # One free axial displacement. k = EV/L² = 1000 N/mm.
    return dict(nodes_mm=[[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
                tets=[[0, 1, 2, 3]], material=dict(E_MPa=6000, nu=0, density_kg_m3=1000),
                fixed=[[True]*3, [False, True, True], [True]*3, [True]*3],
                forces_N=[[[0]*3, [f, 0, 0], [0]*3, [0]*3] for f in loads],
                links=[], modes=0)


def spring(gap, other=None):
    return dict(node=1, other=other, direction=[1, 0, 0], k_N_mm=1000, gap_mm=gap)


@unittest.skipUnless(scipy, "requires NumPy and SciPy")
class Solids(unittest.TestCase):
    def test_one_dof(self):
        spec = single(1, -2, 0)
        spec["modes"] = 1
        saved = deepcopy(spec)
        report = solve(**spec)
        json.dumps(report, allow_nan=False)
        self.assertEqual(spec, saved)
        self.assertAlmostEqual(report["volume_mm3"], 1/6)
        self.assertAlmostEqual(report["mass_kg"]*1e6, 1/6)
        for f, step in zip((1, -2, 0), report["steps"]):
            self.assertAlmostEqual(step["displacements_mm"][1][0], f/1000)
            self.assertAlmostEqual(step["reactions_N"][0][0], -f)
            self.assertAlmostEqual(step["strain_energy_N_mm"], f*f/2000)
            self.assertAlmostEqual(step["max_displacement_gradient"], abs(f)/1000)
            np.testing.assert_allclose(step["stress_MPa"], [[6*f, 0, 0, 0, 0, 0]])
            self.assertAlmostEqual(step["peak_von_mises_MPa"], 6*abs(f))
            for check in ("force_residual", "moment_residual", "energy_residual", "free_residual"):
                self.assertLess(step[check], 1e-12)
        mode, = report["modes"]
        mass = 1e-6/6/10/1000  # kg per tet, diagonal of consistent M, N s²/mm
        self.assertAlmostEqual(mode["frequency_Hz"]/(sqrt(1000/mass)/(2*pi)), 1)
        self.assertAlmostEqual(mode["shape"][1][0]**2*mass, 1)

    def test_full_tensor_patch(self):
        # On the unit tet the equivalent nodal force at each positive axis
        # intercept is 1/6 of the corresponding column of Cauchy stress.
        spec = single(0)
        s = np.array([[12., 6., 3.], [6., -8., -2.], [3., -2., 4.]])
        spec["nodes_mm"] = np.asarray(spec["nodes_mm"]) + [1e6, -2e6, 3e6]
        spec["material"].update(E_MPa=12000, nu=.25)
        spec["fixed"] = [[True]*3, [False, True, True], [False, False, True], [False]*3]
        spec["forces_N"] = np.vstack((-s.sum(axis=0), s))[None, :, :]/6
        step, = solve(**spec)["steps"]
        np.testing.assert_allclose(step["stress_MPa"], [[12, -8, 4, 6, -2, 3]], rtol=1e-12)
        strain = (1.25*s - .25*np.trace(s)*np.eye(3))/12000
        u = np.vstack((np.zeros(3), np.tril(strain) + np.tril(strain, -1)))
        np.testing.assert_allclose(step["displacements_mm"], u, atol=1e-14)
        vm = sqrt((20**2 + 12**2 + 8**2)/2 + 3*(6**2 + (-2)**2 + 3**2))
        self.assertAlmostEqual(step["peak_von_mises_MPa"], vm)
        self.assertAlmostEqual(step["strain_energy_N_mm"], (strain*s).sum()/12)

    def test_repeated_modes_and_point_moment(self):
        spec = single(0)
        spec["fixed"][1] = [False]*3
        spec["forces_N"][0][1][2] = 3.
        spec["modes"] = 3
        report = solve(**spec)
        hz = [m["frequency_Hz"] for m in report["modes"]]
        np.testing.assert_allclose(hz, np.sqrt(np.array([500, 500, 1000])*6e10)/(2*pi))
        shape = np.array([m["shape"][1] for m in report["modes"]])
        np.testing.assert_allclose(shape @ shape.T/6e10, np.eye(3), atol=1e-12)
        step, = report["steps"]
        couple = np.cross(spec["nodes_mm"], step["reactions_N"]).sum(axis=0)
        np.testing.assert_allclose(couple, [0, 3., 0], atol=1e-12)
        self.assertLess(step["moment_residual"], 1e-12)

    def test_sparse_mode_chain(self):
        # A row of identical restrained tets coupled by axial springs has
        # the eigenvalues of a scaled path Laplacian plus foundation stiffness.
        n = 260
        model = single(1)
        nodes = np.vstack([np.array(model["nodes_mm"]) + [2*i, 0, 0] for i in range(n)])
        links = [dict(spring(None), node=i*4+1, other=i*4+5, k_N_mm=1e5)
                 for i in range(n-1)]
        model.update(nodes_mm=nodes, tets=np.arange(4*n).reshape(-1, 4),
                     fixed=model["fixed"]*n, forces_N=[model["forces_N"][0]*n],
                     links=links, modes=4)
        report = solve(**model)
        for i, mode in enumerate(report["modes"]):
            k = 1000 + 2e5*(1-cos(i*pi/n))
            self.assertAlmostEqual(mode["frequency_Hz"]/(sqrt(k*6e10)/(2*pi)), 1., places=8)
            self.assertLess(mode["relative_residual"], 1e-8)
        self.assertAlmostEqual(report["steps"][0]["peak_displacement_mm"], .001)

    def test_unilateral_open_close_and_reopen(self):
        spec = single(.2, 1., -.5, .2)
        spec.update(links=[spring(.0004)], modes=1)
        report = solve(**spec)
        self.assertEqual(report["modal_state"], "unloaded_open_contacts")
        self.assertAlmostEqual(report["modes"][0]["frequency_Hz"], sqrt(6e13)/(2*pi))
        steps = report["steps"]
        self.assertEqual([s["links"][0]["active"] for s in steps], [False, True, False, False])
        np.testing.assert_allclose([s["displacements_mm"][1][0] for s in steps],
                                   [.0002, .0007, -.0005, .0002])
        closed = steps[1]
        self.assertAlmostEqual(closed["fixed_reactions_N"][0][0], -.7)
        self.assertAlmostEqual(closed["ground_reactions_N"][1][0], -.3)
        self.assertAlmostEqual(closed["gap_work_N_mm"], .3*.0004)
        self.assertAlmostEqual(closed["link_energy_N_mm"], .3*.0003/2)
        self.assertLess(closed["energy_residual"], 1e-12)

    def test_coupled_contacts_change_active_set(self):
        spec = single(1.)
        spec["fixed"][1][1] = False
        spec["forces_N"][0][1][1] = .3
        spec["links"] = [spring(0), dict(spring(0), direction=[-1/sqrt(2), 1/sqrt(2), 0])]
        step, = solve(**spec)["steps"]
        # The active tangent is [[2500, -500], [-500, 1000]] N/mm.
        np.testing.assert_allclose(step["displacements_mm"][1],
                                   [1150/2250000, 1250/2250000, 0])
        self.assertEqual(step["iterations"][0]["active"], 1)
        self.assertEqual(step["iterations"][-1]["active"], 2)
        self.assertLess(step["iterations"][0]["step_fraction"], 1)

    def test_axial_pair_transfers_reaction(self):
        spec = single(-1.)
        spec.update(links=[spring(None, 0)], modes=1)
        report = solve(**spec)
        step, = report["steps"]
        self.assertAlmostEqual(step["displacements_mm"][1][0], -.0005)
        self.assertAlmostEqual(step["fixed_reactions_N"][0][0], 1.)
        self.assertAlmostEqual(step["links"][0]["force_on_node_N"][0], .5)
        self.assertAlmostEqual(report["modes"][0]["frequency_Hz"], sqrt(12e13)/(2*pi))

    def test_spring_supports_without_fixed_nodes(self):
        spec = single(1)
        spec["fixed"] = [[False]*3]*4
        spec["links"] = [dict(spring(None), node=i, direction=np.eye(3)[d].tolist())
                         for i in range(3) for d in range(i, 3)]
        step, = solve(**spec)["steps"]
        self.assertAlmostEqual(step["displacements_mm"][0][0], .001)
        self.assertAlmostEqual(step["displacements_mm"][1][0], .002)
        self.assertAlmostEqual(step["ground_reactions_N"][0][0], -1.)
        self.assertAlmostEqual(step["peak_von_mises_MPa"], 6.)

    def test_state_budgets_and_load_underflow(self):
        for frames, links in ((1001, 1000), (250001, 0)):
            spec = single(1)
            spec["forces_N"] = np.broadcast_to(spec["forces_N"], (frames, 4, 3))
            spec["links"] = [spring(None)]*links
            with self.assertRaisesRegex(ValueError, "node states"):
                solve(**spec)
        with self.assertRaisesRegex(ValueError, "underflow"):
            solve(**single(1e-190))

    def test_unresolved_stiff_gap_is_rejected(self):
        spec = single(1.)
        spec["links"] = [dict(spring(.0004), k_N_mm=1e15)]
        with self.assertRaisesRegex(ValueError, "converge"):
            solve(**spec)

    def test_mechanisms_at_zero_load(self):
        for fixed in ([[False]*3]*4, [[True]*3, [True]*3, [False]*3, [False]*3]):
            spec = single(0)
            # An open contact is never credited as a bilateral restraint.
            spec.update(fixed=fixed, links=[dict(spring(0), node=2, direction=[0, 0, 1])])
            with self.subTest(fixed=fixed), self.assertRaisesRegex(ValueError, "underconstrained"):
                solve(**spec)
        spec = single(0)
        spec["nodes_mm"].extend((np.array(spec["nodes_mm"]) + [2, 0, 0]).tolist())
        spec["tets"].append([4, 5, 6, 7])
        spec["forces_N"][0].extend([[0]*3]*4)
        spec["fixed"].extend([[False]*3]*4)
        with self.assertRaisesRegex(ValueError, "underconstrained"):
            solve(**spec)

    def test_bad_mesh_and_inputs(self):
        for mutate in (
            lambda s: s.update(tets=[[0, 2, 1, 3]]),
            lambda s: s.update(tets=[[0, 1, 2, 4]]),
            lambda s: s.update(tets=[[0, 1, 2, 3]]*2),
            lambda s: s.update(tets=[[0, True, 2, 3]]),
            lambda s: s["nodes_mm"][3].__setitem__(2, 1e-9),
            lambda s: s["nodes_mm"][3].__setitem__(2, 0),
            lambda s: s["nodes_mm"][1].__setitem__(0, float("nan")),
            lambda s: s["forces_N"][0][1].__setitem__(0, True),
            lambda s: s.update(modes=True),
            lambda s: s.update(modes=2),
            lambda s: s.update(fixed=[[1]*3]*4),
            lambda s: s["material"].update(nu=.5),
            lambda s: s["material"].update(density_kg_m3=-1),
            lambda s: s.update(links=[spring(-.01)]),
            lambda s: s.update(links=[spring(None, 1)]),
            lambda s: s.update(links=[spring(None, 2)]),
            lambda s: s.update(links=[dict(spring(0), direction=[0, 0, 0])]),
            lambda s: s.update(links=[dict(spring(0), k_N_mm=0)]),
        ):
            spec = single(1)
            mutate(spec)
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                solve(**spec)

    def test_two_elements_on_same_side_of_face(self):
        spec = single(1)
        spec["nodes_mm"].append([0, 0, 2])
        spec["tets"].append([0, 1, 2, 4])
        spec["fixed"].append([True]*3)
        spec["forces_N"][0].append([0]*3)
        with self.assertRaisesRegex(ValueError, "folded"):
            solve(**spec)


def record(*traces):
    return [dict(stress_MPa=[[x, 0, 0, 0, 0, 0] for x in row]) for row in zip(*traces)]


class Life(unittest.TestCase):
    material = dict(ultimate_MPa=300, sn=[[100, 100, 100], [10000, 10, 10], [1000000, 1, 1]])

    def test_fixed_points_and_variable_amplitude(self):
        # A larger steady stress is not a reversal at the other material point.
        steps = record([110]*5, [-30, 30, -10, 10, -30])
        result = evaluate(steps, self.material, 500)
        self.assertEqual(result["elements"], 2)
        self.assertEqual(result["reversal_decimals"], 9)
        for key in ("goodman", "max_mean"):
            damage = result[key]
            self.assertAlmostEqual(damage["lower"], .5)
            self.assertAlmostEqual(damage["upper"], .5)
            self.assertEqual(damage["upper_element"], 1)
            self.assertEqual(damage["upper_cycles"], 2)
            self.assertAlmostEqual(damage["life_blocks_lower"], 1000)
            self.assertAlmostEqual(damage["life_blocks_upper"], 1000)
            cycles = damage["upper_cycle_details"]
            self.assertEqual(sorted(c["amplitude_MPa"] for c in cycles), [10., 30.])
            self.assertAlmostEqual(sum(c["damage_upper"] for c in cycles), .001)

    def test_outside_table_does_not_erase_known_damage(self):
        result = evaluate(record([-30, 30, -30], [-1000, 1000, -1000]), self.material, 2000)
        damage = result["goodman"]
        self.assertEqual(damage["lower_element"], 0)
        self.assertEqual(damage["upper_element"], 1)
        self.assertAlmostEqual(damage["lower"], 1.8)
        self.assertIsNone(damage["upper"])
        self.assertEqual(damage["life_blocks_lower"], 0)
        self.assertAlmostEqual(damage["life_blocks_upper"], 1e6/900)

    def test_mean_stress_and_plateau_resolution(self):
        result = evaluate(record([-5, 35, 35-1e-12, 35, -5]), self.material, 100)
        self.assertEqual(result["goodman"]["upper_cycles"], 1)
        self.assertAlmostEqual(result["goodman"]["upper"], 100*(20/.95)**2/1e6)
        self.assertAlmostEqual(result["max_mean"]["upper"], .04)
        low = evaluate(record([-.5, .5, -.5]), self.material, 100)["goodman"]
        self.assertEqual(low["lower"], 0)
        self.assertAlmostEqual(low["life_blocks_lower"], 1e6)
        self.assertIsNone(low["life_blocks_upper"])

    def test_history_must_close_at_every_element(self):
        for steps in (record([0, 1, 0], [0, 1, 2]), record([0, 0]), []):
            with self.assertRaises(ValueError):
                evaluate(steps, self.material, 1)
        with self.assertRaises(ValueError):
            evaluate(record([-1, 1, -1]), self.material, True)
