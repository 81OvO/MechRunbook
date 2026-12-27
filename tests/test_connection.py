"""Independent interface reconstruction, cyclic screens and replay invariants."""

import argparse
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import hypot
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import connection
from mechrunbook.connection import cli


EXAMPLES = Path(__file__).resolve().parents[1]/"examples"/"connection"
AVAILABLE = find_spec("numpy") is not None and find_spec("scipy") is not None


def model(case="clamped", level=2):
    return dict(json.loads((EXAMPLES/(case+".json")).read_bytes()), levels=[level])


def command(*args):
    parser = argparse.ArgumentParser()
    cli.register(parser.add_subparsers())
    return cli.dispatch(parser.parse_args(["connection", *map(str, args)]))


class Contract(unittest.TestCase):
    def test_tools(self):
        out = command("tools")
        self.assertEqual(out["status"], "OK")
        for key in ("example", "negative", "guide"):
            self.assertTrue((EXAMPLES.parents[1]/out[key]).is_file())
        self.assertFalse(out["engineering_release"])

    def test_refinement_budget(self):
        from mechrunbook.connection.study import validate
        new=model()
        new["levels"]=[3,4,5,6,7]
        new["cycle"].update(increments=2,blocks=20)
        validate(new)
        for levels in ([8],[2,3,4,5,6,7],[5,5,7]):
            with self.assertRaises(ValueError):
                validate(dict(new,levels=levels))
        new["cycle"]["blocks"]=25
        with self.assertRaises(ValueError):
            validate(new)

    def test_invalid(self):
        for key, value in (
            ("schema", True), ("frame", "body"), ("units.force", "kg"), ("base", "free"),
            ("materials.plate.nu", .5), ("geometry.thickness_mm", 0), ("joint.kind", "tied"),
            ("joint.normal_N_mm3", False), ("joint.friction", -.05), ("joint.shear_N_mm3", 0),
            ("bolt.anchor_depth_mm", 22), ("bolt.head_depth_mm", 23), ("bolt.area_mm2", 0),
            ("bolt.pad_mm", 50), ("load.down_N", 0), ("load.center_of_pressure_mm", [14, 0]),
            ("load.shear_N", [0]), ("cycle.increments", 1.5), ("cycle.max_iterations", 0),
            ("cycle.blocks", 100), ("levels", [2, 1]), ("levels", [2, 2]), ("levels", [True]),
            ("fatigue.repeats", False), ("fatigue.bolt.ultimate_MPa", 200), ("fatigue.plate.slope", 0),
            ("limits.damage", 1.1), ("limits.slip_mm", -1), ("limits.relative_change", .8),
            ("bolts", []), ("bolt", None), ("load", None), ("cycle", []), ("fatigue", {})):
            req = model()
            target = req
            parts = key.split(".")
            for name in parts[:-1]:
                target = target[name]
            target[parts[-1]] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                connection.solve(req)

    def test_invalid_pads_or_preload(self):
        for item in (dict(xy_mm=[0, 0]), dict(xy_mm=[-51.5, 12]), dict(preload_N=-1),
                     dict(preload_N=True), dict(unexpected=True)):
            req = model()
            req["bolts"][0].update(item)
            with self.subTest(item=item), self.assertRaises(ValueError):
                connection.solve(req)
        req = model()
        for bolt in req["bolts"]:
            bolt["preload_N"] = 0.
        with self.assertRaises(ValueError):
            connection.solve(req)

    def test_strict_transport(self):
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":1e999}', b'{}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                cli._compute(raw, None, False)
        with self.assertRaises(ValueError):
            cli._compute((EXAMPLES/"clamped.json").read_bytes(), "0"*64, False)


@unittest.skipUnless(AVAILABLE, "connection studies require NumPy and SciPy")
class Connection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = model("overload")
        cls.a = connection.solve(deepcopy(cls.r))
        cls.row = cls.a["levels"][0]
        cls.mesh = cls.a["fields"][0]

    def test_preload_and_history(self):
        self.assertEqual(self.a["status"], "FAIL")
        self.assertIn("level_2.slip_mm", self.a["failed"])
        self.assertIn("level_2.minimum_bolt_N", self.a["failed"])
        self.assertTrue(self.row["converged"])
        self.assertEqual(self.row["steps"][0]["bolt_N"], [450.]*4)
        self.assertEqual([s["fraction"] for s in self.row["steps"]], [0, .5, 1., .5, 0, .5, 1., .5, 0])
        self.assertGreater(self.row["values"]["max_opening_mm"], 0.)
        self.assertGreater(self.row["values"]["max_slip_mm"], .005)
        self.assertGreater(self.row["block_history"][0]["friction_work_N_mm"], 0.)
        self.assertEqual(self.row["fatigue"]["status"], "TRIAL_ONLY")
        self.assertFalse(self.row["closure"]["stable"])
        self.assertFalse(self.a["engineering_release"])

    def test_return_map_tangent(self):
        import numpy as np
        from mechrunbook.connection.law import contact

        gap = np.array([[.02, .03, -.1], [.3, -.2, -.1], [.5, .2, .1]])
        memory = np.zeros((3, 2))
        args = memory, np.full(3, 10.), np.full(3, 5.), .3
        f, d, active, slide = contact(gap, *args, tangent=True)
        self.assertEqual(slide.tolist(), [False, True, False])
        self.assertEqual(active.tolist(), [True, True, False])
        self.assertAlmostEqual(hypot(*f[1, :2]), .3)
        for axis in range(3):
            h = np.eye(3)[axis]*1e-7
            diff = (contact(gap+h, *args)-contact(gap-h, *args))/(2e-7)
            np.testing.assert_allclose(d[:, :, axis], diff, atol=1e-8)

    def test_all_contact_forces_and_slip(self):
        import numpy as np

        props = self.r["joint"]
        areas = np.concatenate([p["area"] for p in self.mesh["interfaces"]])
        memory = np.zeros((len(areas), 2))
        for step in self.mesh["steps"]:
            gap = np.array(step["jump_mm"])
            tr = np.array(step["force_on_plate_N"])
            pressure = np.maximum(-gap[:, 2], 0.)*props["normal_N_mm3"]*areas
            np.testing.assert_allclose(tr[:, 2], pressure, atol=1e-9)
            trial = (memory-gap[:, :2])*(props["shear_N_mm3"]*areas[:, None])
            bound = props["friction"]*pressure
            mag = np.linalg.norm(trial, axis=1)
            cap = np.minimum(1., bound/np.maximum(mag, 1e-30))
            np.testing.assert_allclose(tr[:, :2], cap[:, None]*trial, atol=1e-8)
            new = gap[:, :2]+tr[:, :2]/(props["shear_N_mm3"]*areas[:, None])
            slip = np.where(pressure > 0., np.linalg.norm(new-memory, axis=1), 0.)
            np.testing.assert_allclose(step["sliding_increment_mm"], slip, atol=1e-12)
            memory = new

    def test_independent_bolt_and_wrench_recovery(self):
        import numpy as np

        x = np.array(self.mesh["nodes_mm"])
        f = np.array(self.mesh["peak_forces_N"])
        g, b = self.r["geometry"], self.r["bolt"]
        grip = g["thickness_mm"]+b["anchor_depth_mm"]-b["head_depth_mm"]
        k = b["area_mm2"]*b["E_MPa"]/grip
        base = np.concatenate([i["base"] for i in self.mesh["interfaces"]])
        for step in self.mesh["steps"]:
            loads = f*step["fraction"]
            loads[base] += step["base_reactions_N"]
            np.testing.assert_allclose(loads.sum(axis=0), 0., atol=1e-6)
            np.testing.assert_allclose(np.cross(x, loads).sum(axis=0), 0., atol=1e-4)
            u = np.array(step["displacements_mm"])
            for i, bolt in enumerate(self.mesh["bolts"]):
                ids, w = bolt["nodes"], np.array(bolt["z_weights"])
                np.testing.assert_allclose(w @ x[ids], [0, 0, grip], atol=1e-10)
                z = grip + w @ u[ids, 2]
                free = self.mesh["effective_free_lengths_mm"][i]
                self.assertAlmostEqual(step["bolt_N"][i], max(0., k*(z-free)), places=7)

    def test_recover_nodal_equilibrium(self):
        import numpy as np
        from mechrunbook.bolster.solid import Assembly

        x = np.array(self.mesh["nodes_mm"])
        m = dict(nodes=x, elements=np.array(self.mesh["hex8"]),
                 sizes=[p["elements"] for p in self.row["parts"]])
        body = Assembly(m, self.r["materials"], self.r["joint"])
        for step in self.mesh["steps"]:
            u = np.array(step["displacements_mm"])
            expected = np.array(self.mesh["peak_forces_N"])*step["fraction"]
            for bolt, f in zip(self.mesh["bolts"], step["bolt_N"], strict=True):
                np.add.at(expected[:, 2], bolt["nodes"], -f*np.array(bolt["z_weights"]))
            for name, sign in (("plate", 1), ("support", -1)):
                ids = np.concatenate([pair[name] for pair in self.mesh["interfaces"]])
                expected[ids] += sign*np.array(step["force_on_plate_N"])
            ids = np.concatenate([p["base"] for p in self.mesh["interfaces"]])
            expected[ids] += step["base_reactions_N"]
            np.testing.assert_allclose(body.k @ u.ravel(), expected.ravel(), atol=1e-5)
            if step["step"] == self.mesh["peak_step"]:
                np.testing.assert_allclose(body.recover(u)["sigma"], self.mesh["stress_Gauss_MPa"])

    def test_sticking_matches_direct_full_system(self):
        import numpy as np
        from scipy.sparse import coo_matrix, diags
        from scipy.sparse.linalg import spsolve
        from mechrunbook.bolster.solid import Assembly

        req = model()
        result = connection.solve(req)
        mesh, row = result["fields"][0], result["levels"][0]
        self.assertTrue(row["closure"]["stable"])
        self.assertEqual(row["values"]["max_opening_mm"], 0.)
        self.assertEqual(row["values"]["max_slip_mm"], 0.)
        x = np.array(mesh["nodes_mm"])
        m = dict(nodes=x, elements=np.array(mesh["hex8"]), sizes=[p["elements"] for p in row["parts"]])
        layer = dict(kind="elastic", normal_N_mm3=req["joint"]["normal_N_mm3"],
                     shear_N_mm3=req["joint"]["shear_N_mm3"])
        m["interfaces"] = [{k: np.array(v) for k, v in side.items()} for side in mesh["interfaces"]]
        body = Assembly(m, req["materials"], layer)
        base = np.concatenate([p["base"] for p in m["interfaces"]])
        free = np.flatnonzero(np.repeat(~np.isin(np.arange(len(x)), base), 3))
        # Independently solve the all-stick linearized increment with a
        # bilateral layer plus locked springs in the full sparse system.
        cols, rows, weights = [], [], []
        for i, bolt in enumerate(mesh["bolts"]):
            cols.extend([3*n+2 for n in bolt["nodes"]])
            rows.extend([i]*len(bolt["nodes"]))
            weights.extend(bolt["z_weights"])
        b = coo_matrix((weights, (rows, cols)), shape=(len(mesh["bolts"]), x.size)).tocsr()
        k = body.k+b.T @ diags([item["k_N_mm"] for item in mesh["bolts"]]) @ b
        f = np.array(mesh["peak_forces_N"]).ravel()
        u = spsolve(k[free][:, free], f[free])
        displacements = [np.array(s["displacements_mm"]).ravel() for s in mesh["steps"]]
        np.testing.assert_allclose(u, (displacements[2]-displacements[0])[free], atol=1e-11)

    def test_multiblock_storage_and_assembly_symmetry(self):
        req = model()
        req["cycle"]["blocks"] = 4
        req["load"].update(center_of_pressure_mm=[0, 0], shear_N=[0, 0])
        a = connection.solve(req)
        row, mesh = a["levels"][0], a["fields"][0]
        self.assertEqual(len(row["block_history"]), 4)
        self.assertIsNone(mesh["steps"][6]["displacements_mm"])
        self.assertIsNotNone(mesh["steps"][12]["displacements_mm"])
        self.assertIsNotNone(mesh["steps"][-1]["displacements_mm"])
        for step in row["steps"]:
            self.assertLess(max(step["bolt_N"])-min(step["bolt_N"]), 1e-7)
            for base in step["bases"]:
                self.assertAlmostEqual(base["force_N"][2], step["fraction"]*180, places=7)

    def test_rainflow_and_goodman(self):
        import numpy as np
        from mechrunbook.connection.life import _cycles

        series = np.array([[0.], [100.], [25.], [50.], [0.]])
        mat = dict(ultimate_MPa=500, slope=3, amplitude_at_1e6_MPa=90)
        result = _cycles(series, mat, 2000000)
        expected = 2*((50/.9/90)**3+(12.5/.925/90)**3)
        self.assertAlmostEqual(result["damage"], expected, places=12)
        self.assertEqual(len(result["cycles"]), 2)
        self.assertIsNone(_cycles(series+500, mat, 1)["damage"])

    def test_life_and_bolt_overload(self):
        req = model()
        req["fatigue"]["repeats"] = 10**12
        a = connection.solve(req)
        self.assertTrue(a["levels"][0]["closure"]["stable"])
        self.assertIn("level_2.damage", a["failed"])
        req = model()
        req["bolt"]["elastic_MPa"] = 100
        a = connection.solve(req)
        self.assertIn("level_2.bolt.elastic_limit", a["failed"])

    def test_zero_friction_and_exhaustion(self):
        req = model()
        req["joint"]["friction"] = 0.
        a = connection.solve(req)
        self.assertIn("level_2.singular_contact_tangent", a["pending"])
        self.assertFalse(a["levels"][0]["converged"])
        self.assertEqual(a["status"], "UNVERIFIED")
        req = model("overload")
        req["cycle"]["max_iterations"] = 1
        a = connection.solve(req)
        self.assertIn("level_2.iteration_limit", a["pending"])
        self.assertIsNone(a["levels"][0]["fatigue"])
        self.assertNotEqual(a["status"], "SOLVED")

    def test_missing_and_mutation(self):
        req = model()
        req["fatigue"] = None
        req["limits"]["opening_mm"] = None
        original = deepcopy(req)
        a = connection.solve(req)
        self.assertEqual(req, original)
        self.assertEqual(a["status"], "UNVERIFIED")
        self.assertIn("missing_fatigue", a["pending"])
        self.assertIn("missing_limit.opening_mm", a["pending"])
        self.assertIn("mesh_convergence", a["pending"])
        self.assertIsNone(a["levels"][0]["values"]["fatigue_damage"])

    def test_replay_and_edit(self):
        with TemporaryDirectory() as folder:
            src = Path(folder)/"case.json"
            out = Path(folder)/"new"
            src.write_bytes(json.dumps(model(level=1)).encode())
            pin = sha256(src.read_bytes()).hexdigest()
            a = command("solve", src, "--out", out, "--expect-sha256", pin)
            args = "verify", out, "--expect-sha256", pin, "--expect-manifest-sha256", a["manifest_sha256"]
            self.assertEqual(command(*args)["replay"], "MATCH")
            self.assertNotIn("fields", a)
            with self.assertRaises(ValueError):
                command("solve", src, "--out", out)
            with self.assertRaises(ValueError):
                command(*args[:-1], "0"*64)
            (out/"fields.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                command(*args)
