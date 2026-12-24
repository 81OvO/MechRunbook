"""Real CLI, replay, course price isolation and machine-readable failure modes."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENGINEERING = ROOT/"examples/optimize/engineering.json"
COURSE = ROOT/"examples/optimize/course.json"


class OptimizeCLI(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)/"优化 study"

    def call(self, *args, data=None, code=0):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        r = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "optimize", *args],
                           cwd=ROOT, input=data, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, code, (args, r.stderr[:300], r.stdout[:300]))
        self.assertFalse(r.stderr)
        obj = json.loads(r.stdout)
        self.assertIn(obj["status"], {0:("OK","PASS"), 1:("FAIL",), 2:("ERROR",)}[code])
        self.assertEqual(obj["tool"], "optimize "+args[0])
        return obj

    def test_discovery_and_stdin(self):
        tools = self.call("tools")
        self.assertEqual(set(tools["examples"]), {"engineering","course"})
        self.assertEqual(tools["native_status"], "NOT_RUN")
        self.assertEqual(len(tools["files"]),7)
        self.assertEqual(self.call("solve", ENGINEERING), self.call("solve", "-", data=ENGINEERING.read_bytes()))

    def test_export_and_verify(self):
        answer = self.call("solve", ENGINEERING, "--out", self.out)
        self.assertEqual(answer["recommended"], "T-14x22x1")
        self.assertEqual(answer["mode"], "engineering")
        self.assertEqual({f.name for f in self.out.iterdir()}, set(self.call("tools")["files"]))
        raw = (self.out/"manifest.json").read_bytes()
        self.assertEqual(answer["manifest_sha256"],sha256(raw).hexdigest())
        for name, expected in json.loads(raw)["files"].items():
            self.assertEqual(sha256((self.out/name).read_bytes()).hexdigest(),expected)
        check = self.call("verify", self.out)
        self.assertTrue(check["verified"])
        self.assertEqual(check["manifest_sha256"],answer["manifest_sha256"])
        results = json.loads(Path(answer["artifact"]).read_bytes())
        self.assertEqual(len(results["candidates"]),288)
        for name, count in (("candidates",288),("checks",288*6),("pareto",19)):
            with (self.out/(name+".csv")).open(encoding="utf-8-sig",newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows),count)
            self.assertTrue(all(None not in r for r in rows))
            self.assertEqual(rows[0]["id"],answer["recommended"])
            if name=="pareto":
                self.assertEqual([r["id"] for r in rows],results["pareto"])
            if name=="candidates":
                self.assertEqual(rows[0]["total_fen"],"586")

    def test_course_outputs_identical_without_or_with_prices(self):
        answer = self.call("solve", COURSE, "--out", self.out)
        self.assertEqual(answer["recommended"],"S-12x16")
        expected = {f.name:f.read_bytes() for f in self.out.iterdir()}
        self.assertNotIn(b'"prices"',expected["input.json"])
        self.assertNotIn(b'"cost"',expected["results.json"])
        self.assertNotIn(b"_fen",expected["candidates.csv"])
        self.assertNotIn(b"_fen",expected["pareto.csv"])
        course = json.loads(COURSE.read_bytes())
        rates = json.loads(ENGINEERING.read_bytes())["prices"]
        modified = dict(course, prices={"invalid":[None,"ignored",True,-12]})
        extreme = COURSE.read_bytes().replace(b'{', b'{"prices":{"solid":1e1000,"tube":1e-500},',1)
        huge = COURSE.read_bytes().replace(b'{', b'{"prices":{"solid":'+b'9'*5000+b'},',1)
        for i, spec in enumerate((dict(course,prices=rates), modified, dict(course,prices="arbitrary"),extreme,huge)):
            folder = self.out.parent/str(i)
            summary = self.call("solve", "-", "--out", folder, data=spec)
            self.assertEqual(summary["manifest_sha256"],answer["manifest_sha256"])
            self.assertEqual({f.name:f.read_bytes() for f in folder.iterdir()},expected)
        self.assertTrue(self.call("verify",self.out)["verified"])

    def test_infeasible_study_replays(self):
        spec = json.loads(COURSE.read_bytes())
        spec["limits"]["max_mass_kg"] = 1e-4
        summary = self.call("solve", "-", "--out", self.out, data=spec, code=1)
        self.assertIsNone(summary["recommended"])
        self.assertEqual(summary["pareto_count"],0)
        self.assertEqual(len((self.out/"pareto.csv").read_bytes().splitlines()),1)
        self.assertTrue(self.call("verify",self.out,code=1)["verified"])

    def test_existing_directory_and_all_changed_files(self):
        self.call("solve", COURSE, "--out", self.out)
        self.call("solve", ENGINEERING, "--out", self.out,code=2)
        self.assertTrue(self.call("verify",self.out)["verified"])
        for path in self.out.iterdir():
            raw = path.read_bytes()
            path.write_bytes(raw+b" ")
            with self.subTest(file=path.name):
                self.assertIn(path.name,self.call("verify",self.out,code=2)["error"]["message"])
            path.write_bytes(raw)
        (self.out/"extra").write_bytes(b"x")
        self.call("verify",self.out,code=2)

    def test_reject_untrusted_paths(self):
        self.call("solve", ENGINEERING, "--out", self.out)
        name = self.out/"pareto.csv"
        (self.out.parent/"linked").hardlink_to(name)
        self.call("verify",self.out,code=2)
        name.unlink()
        self.call("verify",self.out,code=2)

    def test_invalid_json_or_missing_prices_writes_nothing(self):
        spec = json.loads(ENGINEERING.read_bytes())
        del spec["prices"]["tube"]["cut_fen"]
        huge = ENGINEERING.read_bytes().replace(b'2500', b'9'*5000,1)
        for bad in (spec,huge,b'{"schema":1,"schema":2}',b'{"x":NaN}',b'{"x":1e-500}',b"["*1500+b"]"*1500):
            self.call("solve", "-", "--out", self.out, data=bad, code=2)
            self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
