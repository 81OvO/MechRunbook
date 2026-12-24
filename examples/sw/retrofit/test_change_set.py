"""Pure Python negative tests. No vendor application or STEP dependency."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import change_set as ch


class TestApproval(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.a = SimpleNamespace(axis="retrofit", controlled_local=True, source=None, intake=None,
                                 drawings_from=None, change_set=root/"pkg", manifest=root/"index.json",
                                 out=root/"run", lead_mm=4.)
        self.a.change_set.mkdir()
        for name in ch.INPUTS[self.a.axis]:
            (self.a.change_set/name).write_text(name)
        self.files = ch.scan(self.a.change_set, ch.INPUTS[self.a.axis])
        self.a.manifest.write_bytes(ch.encoded(self.a.axis, self.a.lead_mm, self.files))
        self.a.expect_sha256 = ch.digest(self.a.manifest)

    def test_isolation(self):
        a = self.a
        before = ch.approval(a)[1]
        a.out.mkdir()
        ch.isolate(a, a.out, before)
        (a.out/"reviewed-copy"/"housing.step").write_bytes(b"edited")
        checks = ch.checks(a, a.out, before)
        self.assertFalse(checks["copy_unchanged"])
        self.assertTrue(checks["source_unchanged"])

    def test_mixed_modes(self):
        for attr, bad in (("axis","verify"), ("axis","retrofit-verify"), ("axis","retrofit-draw"),
                          ("controlled_local",False), ("lead_mm", 5.), ("lead_mm",float("nan")),
                          ("source",Path(".")), ("intake",Path(".")), ("drawings_from", Path(".")),
                          ("out",self.a.change_set/"new"), ("expect_sha256", "0"*64)):
            with self.subTest(field=attr, value=bad), self.assertRaises(ValueError):
                ch.approval(SimpleNamespace(**dict(vars(self.a), **{attr:bad})))

    def test_index_and_files(self):
        for f in [self.a.manifest, *(self.a.change_set/name for name in self.files)]:
            initial = f.read_bytes()
            f.write_bytes(initial+b"x")
            with self.subTest(name=f.name), self.assertRaises(ValueError):
                ch.approval(self.a)
            f.write_bytes(initial)
        (self.a.change_set/"unexpected.txt").write_text("extra")
        with self.assertRaises(ValueError):
            ch.approval(self.a)

    def test_foreign_hard_link(self):
        f = self.a.change_set/"fit.json"
        (self.a.change_set.parent/"extra.json").hardlink_to(f)
        with self.assertRaises(ValueError):
            ch.approval(self.a)


if __name__ == "__main__":
    unittest.main()
