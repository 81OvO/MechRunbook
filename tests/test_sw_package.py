"""Offline fixtures exercise declared references. No SOLIDWORKS session is needed."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory

from mechrunbook import sw

ROOT = Path(__file__).resolve().parents[1]


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.folder = self.base/"models"
        self.out = self.base/"index.json"
        self.graph = json.loads((ROOT/"examples/sw/package/graph.json").read_bytes())
        for name in ("Drive.SLDASM", "frame/Frame.SLDASM", "frame/座.SLDPRT",
                     "Spindle.SLDPRT", "views/Frame.SLDDRW"):
            file = self.folder/name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(name.encode())

    def cli(self, *args, code=0):
        p = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "sw", *args],
                           cwd=ROOT, input=json.dumps(self.graph).encode(), capture_output=True, timeout=20)
        self.assertEqual(p.returncode, code, p.stdout+p.stderr)
        value = json.loads(p.stdout)
        self.assertEqual(value["native_status"], "NOT_RUN")
        return value

    def index(self):
        return sw.package_index(self.graph, self.folder, self.out)

    def test_relocate_and_compare(self):
        result = self.cli("package-index", "-", "--folder", self.folder, "--out", self.out)
        self.assertEqual(result["summary"]["parts"], {"frame/座.SLDPRT":4, "Spindle.SLDPRT":1})
        self.assertEqual(result["summary"]["assemblies"]["frame/Frame.SLDASM"], 2)
        self.assertEqual(result["summary"]["depth"], 2)
        copy = shutil.copytree(self.folder, self.base/"new")
        shutil.rmtree(self.folder)
        check = ("package-check", self.out, "--folder", copy)
        self.assertEqual(self.cli(*check)["index_sha256"], result["index_sha256"])
        (copy/"frame/座.SLDPRT").unlink()
        (copy/"views/Frame.SLDDRW").write_bytes(b"replaced")
        (copy/"extra.sldasm").write_bytes(b"extra")
        issues = self.cli(*check, code=1)["issues"]
        self.assertEqual({i["issue"] for i in issues}, {"changed", "missing", "unexpected"})

    def test_no_overwrite_missing_and_bad_index(self):
        self.index()
        with self.assertRaises(FileExistsError):
            self.index()
        index = json.loads(self.out.read_bytes())
        index["graph"]["assemblies"]["Drive.SLDASM"]["Extra"] = "Spindle.SLDPRT"
        with self.assertRaisesRegex(ValueError, "checksum"):
            sw.package_check(index, self.folder)
        self.out.unlink()
        (self.folder/"Drive.SLDASM").unlink()
        self.assertEqual(self.index()["status"], "FAIL")
        self.assertFalse(self.out.exists())

    def test_reject_invalid_references(self):
        for bad in ("../seat.SLDPRT", "/seat.SLDPRT", "parts//seat.SLDPRT", "Z:/seat.SLDPRT",
                    r"parts\seat.SLDPRT", "aux.sldprt", "a/座.sldprt", "Drive.SLDASM",
                    "unlisted.SLDASM", "views/Frame.SLDDRW", 1):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                self.graph["assemblies"]["Drive.SLDASM"]["Bad"] = bad
                self.index()
        self.graph["assemblies"]["Drive.SLDASM"].pop("Bad")
        self.graph["drawings"]["views/Frame.SLDDRW"] = ["x.SLDPRT"]
        with self.assertRaises(ValueError):
            self.index()

    def test_cycles_orphans_duplicates_and_expansion(self):
        defs = self.graph["assemblies"]
        for path, children in (("frame/Frame.SLDASM", {"loop":"frame/Frame.SLDASM"}),
                               ("Orphan.SLDASM", {"seat":"Spindle.SLDPRT"}),
                               ("frame/Frame.SLDASM", {"Seat":"Spindle.SLDPRT", "seat":"Spindle.SLDPRT"})):
            original = dict(defs)
            defs[path] = children
            with self.assertRaises(ValueError):
                self.index()
            defs.clear()
            defs.update(original)
        defs["Drive.SLDASM"] = {f"f{n}":"frame/Frame.SLDASM" for n in range(400)}
        defs["frame/Frame.SLDASM"] = {f"b{n}":"frame/座.SLDPRT" for n in range(400)}
        with self.assertRaisesRegex(ValueError, "expanded"):
            self.index()

    def test_multiple_roots_and_shared_children(self):
        self.graph["roots"].append("Other.SLDASM")
        self.graph["assemblies"]["Other.SLDASM"] = {"frame":"frame/Frame.SLDASM"}
        (self.folder/"Other.SLDASM").write_bytes(b"other")
        self.assertEqual(self.index()["summary"]["parts"]["frame/座.SLDPRT"], 6)

    def test_no_links(self):
        link = self.folder/"linked"
        try:
            link.symlink_to(self.folder/"frame", target_is_directory=True)
        except OSError:
            if sys.platform != "win32":
                raise
            import _winapi
            _winapi.CreateJunction(str(self.folder/"frame"), str(link))
        try:
            with self.assertRaisesRegex(ValueError, "reparse point"):
                self.index()
        finally:
            if link.is_symlink():
                link.unlink()
            else:
                link.rmdir()

    def test_shared_graph_depth_and_invalid_names(self):
        defs = self.graph["assemblies"]
        for i in range(33):
            defs[f"S{i}.SLDASM"] = {"part": f"S{i-1}.SLDASM" if i else "Spindle.SLDPRT"}
        defs["Drive.SLDASM"].update({f"node{i}": f"S{i}.SLDASM" for i in range(33)})
        with self.assertRaisesRegex(ValueError, "nesting"):
            self.index()
