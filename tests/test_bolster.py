"""Synthetic three-body pressure studies and hostile replay inputs."""

from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import pi
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import api, bolster


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT/"examples"/"bolster"
NUMERICS = find_spec("numpy") is not None and find_spec("scipy") is not None


def model(levels=(1,)):
    return dict(json.loads((EXAMPLES/"bridge.json").read_bytes()), levels=list(levels))


def cli(test, code, *args, raw=None, minimal=False):
    prefix = [sys.executable, "-B"] + (["-S"] if minimal else [])
    p = subprocess.run([*prefix, "-m", "mechrunbook", "bolster", *args],
                       cwd=ROOT, input=raw, capture_output=True, timeout=120)
    test.assertEqual((p.returncode, p.stderr), (code, b""), p.stdout[:800])
    return json.loads(p.stdout)


class Discovery(unittest.TestCase):
    def test_minimal(self):
        self.assertIn("bolster", api.tools()["tools"])
        reply = cli(self, 0, "tools", minimal=True)
        for key in ("guide", "example", "negative"):
            self.assertTrue((ROOT/reply[key]).is_file())
        self.assertFalse(reply["engineering_release"])

    def test_malformed(self):
        for raw in (b'{"name":1,"name":2}', b'{"schema":NaN}', b'{"force":1e999}', b''):
            self.assertEqual(cli(self, 2, "solve", "-", raw=raw)["status"], "ERROR")
        cli(self, 2, "solve", "-", "--expect-sha256", "0"*64, raw=b"{}")

    def test_rejected_models(self):
        for path, value in (("schema", True), ("frame", "part"), ("base", "free"),
                            ("units.length", "m"), ("materials.plate.nu", .5),
                            ("materials.support.density_kg_m3", 0), ("geometry.hole_diameter_mm", 30),
                            ("geometry.support_length_mm", 55), ("load.outer_diameter_mm", 90),
                            ("load.down_N", -1), ("load.center_of_pressure_mm", [12, 0]),
                            ("levels", [True]), ("levels", [4, 3, 5]), ("levels", [2, 2]),
                            ("levels", [6]), ("limits.relative_change", .9), ("joint.kind", "open"),
                            ("joint", dict(kind="elastic", normal_N_mm3=10, shear_N_mm3=0))):
            req = model()
            parent = req
            keys = path.split(".")
            for k in keys[:-1]:
                parent = parent[k]
            parent[keys[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                bolster.solve(req)


@unittest.skipUnless(NUMERICS, "bolster solves need NumPy and SciPy")
class Solids(unittest.TestCase):
    def test_uniform_strain_and_rigid_motion(self):
        import numpy as np
        from mechrunbook.bolster.mesh import mesh
        from mechrunbook.bolster.solid import Assembly

        req = model()
        mat = dict(E_MPa=100000., nu=.25, density_kg_m3=1000.)
        solid = Assembly(mesh(req, 1), dict(plate=mat, support=mat), req["joint"])
        # Uniform stretching in X plus pure XY shear, translation and rigid rotation.
        gradient = np.array([[.001, .003, 0.], [-.001, 0., 0.], [0., 0., 0.]])
        u = solid.x @ gradient.T + [.1, .2, -.1]
        recovered = solid.recover(u)
        expected = [120., 40., 40., 80., 0., 0.]
        self.assertLess(abs(recovered["sigma"]-expected).max(), 1e-8)
        self.assertAlmostEqual(recovered["energy"].sum()/solid.volumes.sum(), .14)
        self.assertAlmostEqual(solid.m.sum()*1000/3, solid.mass_kg.sum())

    def test_bad_mesh(self):
        req = model()
        req["geometry"]["thickness_mm"] = .01
        with self.assertRaisesRegex(ValueError, "quality"):
            bolster.solve(req)

    def test_dense_modes_and_statics(self):
        import numpy as np
        from scipy.linalg import eigh
        from mechrunbook.bolster.mesh import mesh
        from mechrunbook.bolster.solid import Assembly

        req = model()
        data = bolster.solve(req)["fields"][0]
        solid = Assembly(mesh(req, 1), req["materials"], req["joint"])
        ids = np.repeat(solid.x[:, 2] > 0, 3)
        k = solid.k[ids][:, ids].toarray()
        m = solid.m[ids][:, ids].toarray()
        shape = np.array([v["shape"] for v in data["modes"]]).reshape(2, -1)[:, ids]
        hz = np.sqrt(eigh(k, m, eigvals_only=True, subset_by_index=(0, 1)))/(2*pi)
        np.testing.assert_allclose(hz, [v["frequency_Hz"] for v in data["modes"]], rtol=1e-8)
        np.testing.assert_allclose(shape @ m @ shape.T, np.eye(2), atol=1e-8)
        u = np.linalg.solve(k, np.ravel(data["forces_N"])[ids])
        np.testing.assert_allclose(u, np.ravel(data["displacements_mm"])[ids], atol=1e-12)

    def test_offset_and_joint_forces(self):
        import numpy as np

        req = model((2,))
        original = deepcopy(req)
        result = bolster.solve(req)
        self.assertEqual(req, original)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["pending"], ["mesh_convergence"])
        self.assertTrue(result["tensile_transfer_required"])
        field, row = result["fields"][0], result["levels"][0]
        x = np.array(field["nodes_mm"])
        f = np.array(field["forces_N"])
        r = np.array(field["base_reactions_N"])
        np.testing.assert_allclose(np.cross(x, f).sum(axis=0), [800, 1600, 0], atol=1e-8)
        np.testing.assert_allclose((r+f).sum(axis=0), 0., atol=1e-8)
        np.testing.assert_allclose(np.cross(x, r+f).sum(axis=0), 0., atol=1e-7)
        self.assertGreater(row["bases"][1]["force_N"][2], row["bases"][0]["force_N"][2])
        for joint in row["interfaces"]:
            self.assertAlmostEqual(joint["compression_N"]-joint["tension_N"], joint["force_on_plate_N"][2])
            self.assertEqual(joint["max_abs_normal_jump_mm"], 0.)
        self.assertLess(row["checks"]["max_relative_residual"], 1e-8)

    def test_elastic_layer(self):
        req = model((2,))
        tied = bolster.solve(req)["levels"][0]
        req["joint"] = dict(kind="elastic", normal_N_mm3=6000, shear_N_mm3=3000)
        row = bolster.solve(req)["levels"][0]
        self.assertGreater(row["values"]["load_displacement_mm"], tied["values"]["load_displacement_mm"])
        self.assertLess(row["values"]["mode_1_Hz"], tied["values"]["mode_1_Hz"])
        self.assertGreater(row["checks"]["joint_energy_N_mm"], 0.)
        self.assertLess(row["checks"]["energy_residual"], 1e-8)
        self.assertGreater(row["interfaces"][0]["max_abs_normal_jump_mm"], 0.)

    def test_scaling_and_failures(self):
        req = model()
        req["load"]["center_of_pressure_mm"] = [0, 0]
        row = bolster.solve(req)["levels"][0]
        self.assertAlmostEqual(row["interfaces"][0]["force_on_plate_N"][2], 400.)
        req["load"]["down_N"] *= 3
        req["limits"]["minimum_frequency_Hz"] = 1e6
        req["limits"]["hole_stress_MPa"] = .01
        result = bolster.solve(req)
        self.assertEqual(result["status"], "FAIL")
        self.assertIn("level_1.minimum_frequency_Hz", result["failed"])
        self.assertIn("level_1.hole_stress_MPa", result["failed"])
        self.assertIn("mesh_convergence", result["pending"])
        other = result["levels"][0]["values"]
        for key in ("hole_stress_MPa", "displacement_mm"):
            self.assertAlmostEqual(row["values"][key]*3, other[key])
        self.assertEqual(row["values"]["mode_1_Hz"], other["mode_1_Hz"])

    def test_examples(self):
        good = cli(self, 0, "solve", EXAMPLES/"bridge.json")
        self.assertEqual(good["status"], "SOLVED")
        self.assertEqual(good["joint_status"], "UNVERIFIED")
        self.assertTrue(all(x["stable"] for x in good["convergence"]))
        self.assertFalse(good["safety_release"])
        bad = cli(self, 1, "solve", EXAMPLES/"overload.json")
        self.assertIn("level_4.displacement_mm", bad["failed"])
        self.assertIn("level_4.hole_stress_MPa", bad["failed"])

    def test_export_replay_and_forgery(self):
        from mechrunbook.fem3d.study import encoded

        raw = encoded(model())
        pin = sha256(raw).hexdigest()
        with TemporaryDirectory() as folder:
            path = Path(folder)/"solved"
            result = cli(self, 3, "solve", "-", "--out", path, "--expect-sha256", pin, raw=raw)
            cli(self, 2, "solve", "-", "--out", path, raw=raw)
            args = ("verify", path, "--expect-sha256", pin)
            good = cli(self, 3, *args, "--expect-manifest-sha256", result["manifest_sha256"])
            self.assertEqual(good["replay"], "MATCH")
            cli(self, 2, "verify", path, "--expect-sha256", "0"*64)
            cli(self, 2, *args, "--expect-manifest-sha256", "0"*64)
            field = path/"fields.json"
            data = json.loads(field.read_bytes())
            data[0]["displacements_mm"][0][2] = 0.
            field.write_bytes(encoded(data))
            manifest = path/"manifest.json"
            forged = json.loads(manifest.read_bytes())
            forged["files"]["fields.json"] = sha256(field.read_bytes()).hexdigest()
            manifest.write_bytes(encoded(forged))
            reply = cli(self, 2, *args, "--expect-manifest-sha256", sha256(manifest.read_bytes()).hexdigest())
            self.assertIn("fields.json", reply["error"]["message"])
            (path/"extra").write_bytes(b"")
            cli(self, 2, *args)
