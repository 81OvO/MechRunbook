"""Offline dimension and project boundary tests. No CAD required."""
import json
import math
from pathlib import Path
import runpy
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest

here = Path(__file__).resolve().parent
p = runpy.run_path(str(here / "package.py"))


class TestForms(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.args = a = SimpleNamespace(controlled_local=True, axis=p["BUILD"], lead_mm=None,
                                        intake=None, source=None, drawings_from=None,
                                        change_set=root/"model", manifest=root/"approval.json", out=root/"site")
        a.change_set.mkdir()
        self.file = a.change_set / p["SPEC"]
        self.file.write_bytes((here / "nominal.json").read_bytes())
        self.q = p["dimensions"](self.file)
        self.hashes = p["scan"](a.change_set, {p["SPEC"]})
        a.manifest.write_bytes(p["encoded"](a.axis, self.hashes))
        a.expect_sha256 = p["digest"](a.manifest)

    def test_prediction(self):
        result = p["predict"](self.q)
        self.assertAlmostEqual(result["bend_volume_mm3"], 25*math.pi*(84+12*math.pi))
        self.assertEqual(result["bend_span_mm"], [77, 65, 10])
        self.assertAlmostEqual(result["ideal_thread_root_mm"], 17.6)
        self.assertEqual(result["thread_length_mm"], 24)
        self.assertEqual(result["skin_stations_mm"], [0, 45, 90])

    def test_each_limit(self):
        for key, (low, high) in p["LIMITS"].items():
            for value in (low, high, low+.1):
                self.file.write_text(json.dumps({**self.q, key:value}))
                self.assertEqual(p["dimensions"](self.file)[key], value)
            for bad in (0, low-.1, high+.1, low+.01, True, None, "10", float("inf")):
                self.file.write_text(json.dumps({**self.q, key:bad}))
                with self.assertRaises(ValueError):
                    p["dimensions"](self.file)

    def test_bad_shape(self):
        for bad in [b"{}", b"[]", b'{"x":1,"x":2}', b' ' * 2049,
                    json.dumps({**self.q, "mm":0}).encode()]:
            self.file.write_bytes(bad)
            with self.assertRaises(ValueError):
                p["dimensions"](self.file)

    def test_invalid_even_if_pinned(self):
        a = self.args
        self.file.write_text(json.dumps({**self.q, "bend_radius":1}))
        a.manifest.write_bytes(p["encoded"](a.axis, p["scan"](a.change_set, {p["SPEC"]})))
        a.expect_sha256 = p["digest"](a.manifest)
        with self.assertRaises(ValueError):
            p["approval"](a)

    def test_change_after_approval(self):
        self.file.write_bytes(self.file.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            p["approval"](self.args)

    def test_input_copy(self):
        a = self.args
        args, files = p["approval"](a)
        self.assertEqual(args, ["--axis", "form-build", "--source", str(a.out/"reviewed-copy")])
        a.out.mkdir()
        p["isolate"](a, a.out, files)
        self.assertTrue(all(p["checks"](a, a.out, files).values()))
        (a.out/"reviewed-copy"/p["SPEC"]).write_bytes(b"changed")
        checks = p["checks"](a, a.out, files)
        self.assertTrue(checks["source_unchanged"] and not checks["copy_unchanged"])

    def test_mode_cannot_change(self):
        self.args.axis = p["VERIFY"]
        with self.assertRaises(ValueError):
            p["approval"](self.args)

    def test_extra_input(self):
        (self.file.parent/"another").write_text("x")
        with self.assertRaises(ValueError):
            p["approval"](self.args)

    def test_conflicting_options(self):
        a = self.args
        for key, value in dict(controlled_local=False, source=a.change_set,
                               lead_mm=3, intake=a.out, drawings_from=a.change_set, out=a.change_set).items():
            with self.assertRaises(ValueError):
                p["approval"](SimpleNamespace(**{**vars(a), key:value}))

    def test_retained_bytes(self):
        for mode in p["MODES"]:
            files = dict.fromkeys(p["OUTPUTS"][mode], "hash")
            old = dict.fromkeys(p["INPUTS"][mode], "hash")
            p["check_output"](mode, files, old)
            for key in old:
                with self.assertRaises(ValueError):
                    p["check_output"](mode, dict(files, **{key:"different"}), old)


if __name__ == "__main__":
    unittest.main()
