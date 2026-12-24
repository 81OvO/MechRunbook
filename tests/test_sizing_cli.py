"""Exercise the installed CLI boundary, including failed studies and replay."""
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT/"examples/sizing/axis.json"


class SizingCLI(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)/"选型 review"
        self.request = json.loads(EXAMPLE.read_bytes())

    def call(self, *args, request=None, code=0):
        data = json.dumps(request).encode() if isinstance(request, dict) else request
        result = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "sizing", *args],
                                input=data, cwd=ROOT, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, code, (args, result.stderr[:400], result.stdout[:400]))
        self.assertFalse(result.stderr)
        obj = json.loads(result.stdout)
        self.assertIn(obj["status"], {0:("PASS","OK"),1:("FAIL",),2:("ERROR",)}[code])
        return obj

    def test_discovery(self):
        tools = self.call("tools")
        self.assertEqual(tools["components"], ["motor","screw","bearing","reducer"])
        self.assertEqual(len(tools["files"]), 6)

    def test_saved_selection(self):
        summary = self.call("select", EXAMPLE, "--out", self.out)
        raw = self.call("select", "-", request=self.request)
        verified = self.call("verify", self.out)
        self.assertTrue(verified["verified"])
        self.assertEqual(summary["recommended"], raw["combinations"][0]["ids"])
        self.assertEqual(verified["recommended"], summary["recommended"])
        self.assertEqual(raw["combinations"], json.loads((self.out/"selection.json").read_bytes())["combinations"])
        self.assertEqual(summary["total"], 81)
        self.assertTrue(1 < summary["feasible_count"] < 81)
        for name, count in [("combinations",81), ("checks",81*19)]:
            with (self.out/(name+".csv")).open(encoding="utf-8-sig",newline="") as stream:
                data = list(csv.DictReader(stream))
            self.assertEqual(len(data),count)
            self.assertTrue(all(None not in row for row in data))
            self.assertEqual(data[0]["motor"],summary["recommended"]["motor"])

    def test_refuse_overwrite(self):
        self.out.mkdir()
        (self.out/"input.json").write_bytes(b"mine")
        self.call("select", EXAMPLE, "--out", self.out, code=2)
        self.assertEqual((self.out/"input.json").read_bytes(), b"mine")

    def test_refuse_changed_export(self):
        self.call("select", EXAMPLE, "--out", self.out)
        for name in ("selection.json","input.json","manifest.json","report.html","checks.csv","combinations.csv"):
            with self.subTest(name=name):
                path = self.out/name
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                answer = self.call("verify",self.out,code=2)
                self.assertIn(name,answer["error"]["message"])
                path.write_bytes(original)
        (self.out/"extra").write_bytes(b"extra")
        self.call("verify",self.out,code=2)

    def test_complete_but_infeasible(self):
        self.request["duty"]["mass_kg"] = 1500
        summary = self.call("select", "-", "--out", self.out, request=self.request,code=1)
        self.assertIsNone(summary["recommended"])
        self.assertEqual(summary["feasible_count"],0)
        self.assertTrue(self.call("verify",self.out,code=1)["verified"])
        self.assertTrue((self.out/"report.html").is_file())

    def test_inclusive_speed_boundary_and_rank_switch(self):
        self.request["duty"]["speed_mm_s"] = 375
        boundary = self.call("select","-",request=self.request)
        self.assertEqual(boundary["feasible_count"],2)
        self.assertEqual(boundary["combinations"][0]["worst_utilization"],1)
        self.request["duty"]["speed_mm_s"] = 375.001
        fast = self.call("select","-",request=self.request)
        self.assertEqual(fast["feasible_count"],1)
        self.assertEqual(fast["recommended"]["reducer"], "R-4")
        self.request["duty"]["speed_mm_s"] = 400
        top = self.call("select","-",request=self.request)
        self.assertEqual(top["combinations"][0]["worst_utilization"],1)
        self.request["duty"]["speed_mm_s"] = 400.001
        above = self.call("select","-",request=self.request,code=1)
        self.assertEqual(above["feasible_count"],0)
        self.assertIsNone(above["recommended"])

    def test_missing_input(self):
        del self.request["screws"][0]["eta_back"]
        answer = self.call("select","-","--out",self.out,request=self.request,code=2)
        self.assertIn("eta_back",answer["error"]["message"])
        self.assertFalse(self.out.exists())

    def test_json_boundary(self):
        for raw in (b'{"schema":1,"schema":1}', b'{"x":1e-400}', b'{"x":NaN}', b"["*1500+b"]"*1500):
            self.call("select","-",request=raw,code=2)

    def test_reverse_catalog(self):
        for key in ("motors","screws","bearings","reducers"):
            self.request[key].reverse()
        self.assertEqual(self.call("select","-",request=self.request)["combinations"],
                         self.call("select",EXAMPLE)["combinations"])


if __name__ == "__main__":
    unittest.main()
