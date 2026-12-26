"""Full study, revision and replay tests using only synthetic inputs."""

from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import api, fem3d


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT/"examples"/"fem3d"
NUMERICS = find_spec("numpy") is not None and find_spec("scipy") is not None


def study(name="axial"):
    return json.loads((EXAMPLES/(name+".json")).read_bytes())


def small():
    request = study()
    request["meshes"] = [dict(divisions=[n, 1, 1]) for n in (4, 8, 12)]
    request["modes"] = 0
    request["limits"]["minimum_frequency_Hz"] = None
    return request


def cli(test, code, *args, raw=None, minimal=False):
    command = [sys.executable, "-B"] + (["-S"] if minimal else [])
    result = subprocess.run([*command, "-m", "mechrunbook", "fem3d", *args],
                            cwd=ROOT, input=raw, capture_output=True, timeout=90)
    test.assertEqual((result.returncode, result.stderr), (code, b""), result.stdout[:800])
    return json.loads(result.stdout)


class Discovery(unittest.TestCase):
    def test_without_numerics(self):
        self.assertIn("fem3d", api.tools()["tools"])
        desc = cli(self, 0, "tools", minimal=True)
        self.assertTrue((ROOT/desc["example"]).is_file())
        self.assertTrue((ROOT/desc["guide"]).is_file())
        self.assertFalse(desc["safety_release"])

    def test_input_boundary(self):
        for raw in (b'{"a":1,"a":2}', b'{"s":NaN}', b'{"s":1e999}', b''):
            self.assertEqual(cli(self, 2, "solve", "-", raw=raw)["status"], "ERROR")
        cli(self, 2, "solve", "-", "--expect-sha256", "0"*64, raw=b"{}")


@unittest.skipUnless(NUMERICS, "solid solves need NumPy and SciPy")
class Study(unittest.TestCase):
    def test_solved_history(self):
        model = study()
        original = deepcopy(model)
        out = fem3d.solve(model)
        self.assertEqual(model, original)
        self.assertEqual(out["status"], "SOLVED")
        self.assertFalse(out["safety_release"])
        self.assertEqual(len(out["convergence"]), 2)
        for row, field in zip(out["levels"], out["fields"], strict=True):
            self.assertAlmostEqual(row["mass_kg"], .02496)
            self.assertAlmostEqual(row["values"]["displacement_mm"], .002)
            self.assertAlmostEqual(row["values"]["stress_MPa"], 10)
            self.assertAlmostEqual(row["values"]["local_stress_MPa"], 10)
            self.assertEqual(row["fatigue"]["goodman"]["lower_cycles"], 2)
            self.assertAlmostEqual(row["fatigue"]["goodman"]["lower"], .0125)
            self.assertAlmostEqual(row["fatigue"]["max_mean"]["upper"], .01953125)
            self.assertAlmostEqual(row["fatigue"]["goodman"]["life_blocks_lower"], 80000, places=6)
            self.assertEqual(row["fatigue"]["elements"], row["elements"])
            self.assertGreater(row["watch"]["elements"], 0)
            self.assertEqual(len(field["solution"]["modes"]), 2)
            for f, load in zip(row["frames"], model["loads"], strict=True):
                self.assertAlmostEqual(f["reaction_N"][0], -load["force_N"][0])
                self.assertLess(max(f["residuals"].values()), 1e-7)
        json.dumps(out, allow_nan=False)

    def test_compliant_stop(self):
        row = fem3d.solve(study("stop"))["levels"][-1]
        for f, u, contact in zip(row["frames"], [.002, .0005, .0015], [0, 0, 200], strict=True):
            self.assertAlmostEqual(f["displacement_mm"], u)
            self.assertAlmostEqual(f["connections"][0]["axial_N"], contact)
            self.assertAlmostEqual(f["connections"][0]["peak_axial_traction_MPa"], contact/80)

    def test_missing_evidence_and_failures(self):
        m = small()
        m["meshes"] = m["meshes"][:1]
        self.assertEqual(fem3d.solve(m)["status"], "UNVERIFIED")
        m["repeats"] = 100000
        failed = fem3d.solve(m)
        self.assertEqual(failed["status"], "FAIL")
        self.assertIn("mesh_convergence", failed["pending"])
        self.assertIn("level_0.goodman", failed["failed"])
        m = small()
        m["limits"]["stress_MPa"] = None
        self.assertEqual(fem3d.solve(m)["status"], "UNVERIFIED")
        m = small()
        m["interfaces"][0]["patch"]["face"] = "x_min"
        self.assertIn("level_2.load_bypasses_solid", fem3d.solve(m)["pending"])

    def test_strict_validation_and_stale_loads(self):
        m = small()
        pin = "f"*64
        for load in m["loads"]:
            load["input_sha256"] = pin
        m["motion_input_sha256"] = pin
        self.assertEqual(fem3d.solve(m)["motion_input_sha256"], pin)
        for patch in (dict(schema=True), dict(revision=""), dict(modes=True), dict(repeats=1.5),
                      dict(motion_input_sha256="1"*64), dict(units={}), dict(solver="other"),
                      dict(watch_mm=[[100, 0, 0], [102, 10, 8]]), dict(unknown=1),
                      dict(loads=m["loads"][:-1]), dict(meshes=[m["meshes"][0]]*2),
                      dict(meshes=[dict(divisions=[5, 1, 1]), dict(divisions=[4, 3, 1])])):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                fem3d.solve(dict(m, **patch))
        for bad in (study("unrestrained"), study("inverted")):
            with self.assertRaises(ValueError):
                fem3d.solve(bad)
        with self.assertRaises(ValueError):
            fem3d.solve(m, step_bytes=b"unexpected")

    def test_replay_comparison_and_modified_evidence(self):
        with TemporaryDirectory() as tmp:
            def save(name, spec, code):
                folder = Path(tmp)/name
                raw = json.dumps(spec, indent=2).encode()
                pin = sha256(raw).hexdigest()
                result = cli(self, code, "solve", "-", "--out", folder, "--expect-sha256", pin, raw=raw)
                self.assertEqual(result["request_sha256"], pin)
                self.assertEqual((folder/"input.json").read_bytes(), raw)
                return folder, pin, result["manifest_sha256"]

            model = small()
            earlier = dict(model, geometry=study("thin")["geometry"], revision="earlier")
            a, old, _ = save("a", earlier, 1)
            b, new, manifest = save("b", model, 0)
            replay = cli(self, 0, "verify", b, "--expect-sha256", new, "--expect-manifest-sha256", manifest)
            self.assertEqual(replay["replay"], "MATCH")
            diff = cli(self, 0, "compare", a, b, "--old-sha256", old, "--new-sha256", new)
            self.assertEqual(diff["previous"]["status"], "FAIL")
            self.assertAlmostEqual(diff["mass_change_kg"], .01248)
            self.assertAlmostEqual(diff["change_in_finest_values"]["stress_MPa"], -10)
            cli(self, 2, "verify", b, "--expect-sha256", old)
            cli(self, 2, "verify", b, "--expect-sha256", new, "--expect-manifest-sha256", "0"*64)
            cli(self, 2, "solve", "-", "--out", b, raw=json.dumps(model).encode())
            altered = deepcopy(model)
            altered["limits"]["stress_MPa"] = 24.
            c, other, _ = save("c", altered, 0)
            cli(self, 2, "compare", a, c, "--old-sha256", old, "--new-sha256", other)
            equivalent = deepcopy(model)
            equivalent["revision"] = "same-shape"
            equivalent["geometry"]["size_mm"][0] = 40.0
            d, same, _ = save("d", equivalent, 0)
            cli(self, 2, "compare", b, d, "--old-sha256", new, "--new-sha256", same)
            equivalent["geometry"]["size_mm"][0] = 40.00000000001
            e, tiny, _ = save("e", equivalent, 0)
            cli(self, 2, "compare", b, e, "--old-sha256", new, "--new-sha256", tiny)
            (b/"fields.json").write_bytes(b"[]")
            cli(self, 2, "verify", b, "--expect-sha256", new)
            (a/"input.json").write_bytes((b/"input.json").read_bytes())
            cli(self, 2, "verify", a, "--expect-sha256", new)
