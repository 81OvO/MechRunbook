"""Exercise the opt-in Simulation entry points without any host or interop."""
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

SW = Path(__file__).resolve().parents[1]/"examples/sw"
runner = runpy.run_path(str(SW/"advanced/run.py"))
review = runpy.run_path(str(SW/"simulation/audit.py"))


class SimulationTests(unittest.TestCase):
    def test_isolated_modes_only(self):
        for mode in runner["SIMULATION"]:
            request = dict(controlled_local=True, axis=mode)
            args = runner["axis_args"]
            self.assertEqual(args(SimpleNamespace(**request)), (["--axis", mode], {}))
            for name in ("source", "lead_mm", "intake", "manifest", "change_set", "expect_sha256", "drawings_from"):
                with self.subTest(mode=mode, name=name), self.assertRaises(ValueError):
                    args(SimpleNamespace(**request, **{name: "external"}))
            with self.assertRaises(ValueError):
                args(SimpleNamespace(controlled_local=False, axis=mode))

    def test_missing_site(self):
        with TemporaryDirectory() as d:
            for flag in (False, True):
                with self.assertRaises(OSError):
                    review["audit"](Path(d).resolve(), flag)

    def test_unexpected_models(self):
        with TemporaryDirectory() as d:
            root = Path(d).resolve()
            inspect = review["Session"].output
            (root/review["PART"]).write_bytes(b"x"*5120)
            self.assertEqual(set(inspect("simulation-probe", root)), {review["PART"]})
            (root/"unrelated.txt").touch()
            with self.assertRaises(ValueError):
                inspect("simulation-solve", root)

    def test_no_external_study(self):
        with self.assertRaises(ValueError):
            review["Session"].inputs(None, {}, dict(source_sha256={"user": "file"}, paired_parents={}), {}, None)

