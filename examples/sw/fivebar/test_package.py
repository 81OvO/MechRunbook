"""Offline regression for the five-bar project intake and copy boundary."""
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

p = runpy.run_path(str(Path(__file__).resolve().with_name("package.py")))
build, draw, verify = p["MODES"]


class TestProject(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root = Path(d.name).resolve()
        self.args = SimpleNamespace(controlled_local=True, axis=draw, lead_mm=None,
                                    intake=None, source=None, drawings_from=None,
                                    change_set=root/"model", manifest=root/"mr.json", out=root/"site")
        a = self.args
        a.change_set.mkdir()
        for name in p["MODELS"]:
            (a.change_set/name).write_bytes(name.encode())
        self.files = p["scan"](a.change_set, p["MODELS"])
        a.manifest.write_bytes(p["encoded"](draw, self.files))
        a.expect_sha256 = p["digest"](a.manifest)

    def test_explicit_fresh_build(self):
        self.args.axis = build
        with self.assertRaises(ValueError):
            p["approval"](self.args)
        self.args.change_set = self.args.manifest = self.args.expect_sha256 = None
        self.assertEqual(p["approval"](self.args), (["--axis", build], {}))

    def test_input_and_copy_are_independent(self):
        a = self.args
        self.assertEqual(p["approval"](a)[1], self.files)
        a.out.mkdir()
        p["isolate"](a, a.out, self.files)
        self.assertTrue(all(p["checks"](a,a.out,self.files).values()))
        (a.out/"reviewed-copy/FiveBar.SLDASM").write_bytes(b"modified")
        r = p["checks"](a,a.out,self.files)
        self.assertTrue(r["source_unchanged"] and not r["copy_unchanged"])

    def test_extra_source(self):
        (self.args.change_set/"extra").write_bytes(b"x")
        with self.assertRaises(ValueError):
            p["approval"](self.args)

    def test_mixed_arguments(self):
        for name, value in (("controlled_local", False), ("intake", self.args.change_set),
                            ("lead_mm", 4), ("source", self.args.out), ("drawings_from", self.args.manifest),
                            ("expect_sha256", "0"*64), ("out", self.args.change_set/"out"), ("axis", verify)):
            a = SimpleNamespace(**{**vars(self.args), name:value})
            with self.subTest(name=name), self.assertRaises(ValueError):
                p["approval"](a)

    def test_edited_parent(self):
        (self.args.change_set/"CrankR.SLDPRT").write_bytes(b"modified")
        with self.assertRaises(ValueError):
            p["approval"](self.args)

    def test_stage_binding(self):
        new = {**self.files, "FiveBar.pdf":"a", "FiveBar.SLDDRW":"b"}
        p["check_output"](draw, new, self.files)
        p["check_output"](verify, new, new)
        for name in new:
            with self.subTest(name=name), self.assertRaises(ValueError):
                p["check_output"](verify, {**new, name:"changed"}, new)


if __name__ == "__main__":
    unittest.main()
