"""Exercise the normal entry point, exact replay, tamper checks and measurement binding."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook.manufacture import build, export, verify

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT/"examples/manufacture"


class ManufactureCLI(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)/"审阅 plates"

    def call(self, *args, data=None, code=0):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        r = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "manufacture", *args],
                           cwd=ROOT, input=data, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, code, (args, r.stderr[:300], r.stdout[:300]))
        self.assertFalse(r.stderr)
        obj = json.loads(r.stdout)
        self.assertIn(obj["status"], {0:("OK","PASS"), 1:("FAIL",), 2:("ERROR",)}[code])
        self.assertEqual(obj["tool"], "manufacture "+args[0])
        return obj

    def test_api_cli_catalog_and_tables(self):
        tools = self.call("tools")
        for name, n in (("welded",9), ("plate",7)):
            raw = (ROOT/tools["examples"][name]).read_bytes()
            spec = json.loads(raw)
            out = self.out/name
            result = self.call("build", "-", "--out", out, data=raw)
            self.assertEqual(result["native_status"],"NOT_RUN")
            self.assertEqual(result["purpose"],"DESIGN_REVIEW_ONLY")
            self.assertEqual(set(tools["files"][name]), {p.name for p in out.iterdir()})
            self.assertEqual(len(tools["files"][name]), n)
            self.assertEqual(export(spec), {p.name:p.read_bytes() for p in out.iterdir()})
            self.assertEqual(build(spec), verify(out))
            self.assertEqual(build(spec), json.loads(Path(result["artifact"]).read_bytes()))
            manifest = (out/"manifest.json").read_bytes()
            self.assertEqual(result["manifest_sha256"], sha256(manifest).hexdigest())
            self.assertEqual(json.loads(manifest)["files"],
                             {p.name:sha256(p.read_bytes()).hexdigest() for p in out.iterdir() if p.name!="manifest.json"})
            for file, rows in (("bom", 2 if name=="welded" else 1), ("inspection",2), ("welds",4 if name=="welded" else 0)):
                with (out/(file+".csv")).open(encoding="utf-8-sig",newline="") as f:
                    table = list(csv.DictReader(f))
                self.assertEqual(len(table),rows)
                self.assertTrue(all("A"==row["revision"] for row in table))
                if file=="bom":
                    self.assertEqual(sum(int(row["qty"]) for row in table),result["parts"])
                if file=="welds":
                    self.assertEqual(sum(float(row["length_mm"]) for row in table),result["weld_total_mm"])
            replay = self.call("verify", out)
            self.assertTrue(replay["verified"])
            self.assertEqual(replay["manifest_sha256"], result["manifest_sha256"])

    def test_reject_bad_json_before_writing(self):
        base = (EX/"welded.json").read_bytes()
        for bad in (base.replace(b"1.6",b"1.6000000000000000001"), base.replace(b"1.6",b"1e-500"),
                    base.replace(b"1.6",b"NaN"), base.replace(b"1.6",b"9"*5000),
                    b'{"schema":1,"schema":2}', b"["*1500+b"]"*1500, b" "*65537):
            self.call("build", "-", "--out", self.out, data=bad, code=2)
            self.assertFalse(self.out.exists())

    def test_never_overwrite_or_trust_manifest(self):
        self.call("build", EX/"welded.json", "--out", self.out)
        self.call("build", EX/"plate.json", "--out", self.out, code=2)
        self.assertTrue(self.call("verify",self.out)["verified"])
        for path in self.out.iterdir():
            raw = path.read_bytes()
            path.write_bytes(raw+b" ")
            with self.subTest(name=path.name), self.assertRaisesRegex(ValueError, path.name):
                verify(self.out)
            path.write_bytes(raw)
        path = self.out/"bom.csv"
        path.write_bytes(path.read_bytes().replace(b"RIB", b"BAD"))
        manifest = self.out/"manifest.json"
        doc = json.loads(manifest.read_bytes())
        doc["files"]["bom.csv"] = sha256(path.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(doc, sort_keys=True, indent=2)+"\n", encoding="ascii", newline="\n")
        self.assertIn("bom.csv", self.call("verify",self.out,code=2)["error"]["message"])

    def test_reject_extra_missing_or_linked(self):
        self.call("build", EX/"plate.json", "--out", self.out)
        (self.out/"extra").write_bytes(b"x")
        self.call("verify", self.out, code=2)
        (self.out/"extra").unlink()
        path = self.out/"base.svg"
        (self.out.parent/"second").hardlink_to(path)
        self.call("verify", self.out, code=2)
        path.unlink()
        self.call("verify", self.out, code=2)

    def test_length_and_ra_inclusive_with_manifest_binding(self):
        created = self.call("build", EX/"welded.json", "--out", self.out)
        readings = dict(schema=1, manifest_sha256=created["manifest_sha256"], length_mm=239.9, ra_um=1.6)
        for length in (239.9,240,240.2):
            answer = self.call("inspect", self.out, "-", data=dict(readings,length_mm=length))
            self.assertTrue(answer["verified"])
            self.assertEqual([c["passed"] for c in answer["checks"]],[True, True])
        for length,ra,passed in ((239.899999,1.6,[False,True]),(240.200001,1.7,[False,False]),
                                 (240.2,1.600001,[True,False])):
            answer = self.call("inspect",self.out,"-",data=dict(readings,length_mm=length,ra_um=ra),code=1)
            self.assertEqual([c["passed"] for c in answer["checks"]],passed)
        for change in (dict(schema=True), dict(ra_um=0), dict(length_mm=-1), dict(ra_um=1.6000001),
                       dict(manifest_sha256="0"*64), dict(weld="OK")):
            self.call("inspect",self.out,"-",data=dict(readings, **change),code=2)
        (self.out/"base.svg").write_bytes(b"changed")
        self.call("inspect", self.out, "-", data=readings, code=2)


if __name__ == "__main__":
    unittest.main()
