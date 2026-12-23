import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "离线 verification"

    def invoke(self, *args, code=0, stdin=b""):
        proc = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", *args],
                              cwd=ROOT, capture_output=True, input=stdin, timeout=30)
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        self.assertEqual(proc.stderr, b"")
        result = json.loads(proc.stdout)
        if code == 2:
            self.assertEqual(result["status"], "ERROR")
            self.assertTrue(result["error"]["message"])
        return result

    def test_machine_discovery_and_errors(self):
        self.assertEqual(self.invoke("tools")["status"], "OK")
        self.invoke(code=2)
        self.invoke("unknown", code=2)
        self.invoke("check", "-", "--limits", "-", "--out", self.out, code=2)

    def test_run_and_render(self):
        r = self.invoke("run", "examples/batch.json", "--out", self.out, code=1)
        self.assertEqual(r["failed"], 2)
        self.assertEqual([c["status"] for c in r["cases"]], ["PASS", "FAIL", "PASS", "FAIL"])
        report = json.loads(Path(r["artifact"]).read_bytes())
        html = Path(r["html"]).read_text(encoding="utf-8")
        self.assertIn("存在越界工况", html)
        self.assertNotIn("<script", html)
        for c in report["cases"]:
            self.assertIn(c["id"], html)
            self.assertIn(c["csv"], html)
            file = self.out / c["csv"]
            self.assertEqual(c["csv_sha256"], sha256(file.read_bytes()).hexdigest())
            with file.open(encoding="utf-8", newline="") as f:
                data = list(csv.DictReader(f))
            self.assertEqual(len(data), 361)
            self.assertEqual(float(data[-1]["phase_deg"]), 360.0)

    def test_idempotent_and_no_overwrite(self):
        a, b = self.out / "a", self.out / "b"
        self.invoke("run", "examples/pass.json", "--out", a)
        self.invoke("run", "examples/pass.json", "--out", b)
        self.invoke("run", "examples/batch.json", "--out", a, code=2)
        self.assertEqual({f.name: f.read_bytes() for f in a.iterdir()},
                         {f.name: f.read_bytes() for f in b.iterdir()})

    def test_rescore_from_stdin_and_report(self):
        a = self.invoke("solve", "-", "--out", self.out / "s",
                        stdin=(ROOT / "examples/solve.json").read_bytes())
        self.assertEqual(a["status"], "SOLVED")
        source = Path(a["artifact"])
        previous = source.read_bytes()
        b = self.invoke("check", source, "--limits", "examples/limits.json", "--out", self.out / "b")
        c = self.invoke("check", source, "--limits", "-", "--out", self.out / "c",
                        stdin=(ROOT / "examples/narrow.json").read_bytes(), code=1)
        self.assertEqual(source.read_bytes(), previous)
        self.assertEqual(b["status"], "PASS")
        self.assertEqual(c["status"], "FAIL")
        self.assertEqual(c["cases"][0]["id"], "rocker")
        d = self.invoke("report", c["artifact"], "--out", self.out / "d", code=1)
        self.assertEqual(d["cases"][0]["checks"], c["cases"][0]["checks"])
        self.assertEqual((self.out / "s/curve-002.csv").read_bytes(),
                         (self.out / "d/curve-001.csv").read_bytes())
        self.invoke("report", source, "--out", self.out / "invalid", code=2)

    def test_altered_data_rejected(self):
        a = self.invoke("solve", "examples/solve.json", "--out", self.out / "s")
        src = Path(a["artifact"])
        command = ("check", src, "--limits", "examples/limits.json", "--out", self.out / "c")
        original = src.read_bytes()
        src.write_bytes(original.replace(b"slider", b"changed"))
        self.invoke(*command, code=2)
        src.write_bytes(original)
        curve = src.parent / a["cases"][0]["csv"]
        curve.write_bytes(curve.read_bytes() + b"extra")
        self.invoke(*command, code=2)
        curve.unlink()
        self.invoke(*command, code=2)
        self.assertFalse((self.out / "c").exists())

    def test_malformed_json_rejected(self):
        valid = (ROOT / "examples/solve.json").read_bytes()
        for bad in (b"", b"[]", b'{"schema":1,"schema":1,"cases":[]}', b"\xff",
                    *[valid.replace(b"25,", v + b",", 1) for v in
                      (b"NaN", b"Infinity", b"1e999", b"1e-999", b"null")]):
            with self.subTest(bad=bad):
                self.invoke("solve", "-", "--out", self.out, code=2, stdin=bad)
                self.assertFalse(self.out.exists())

    def test_standalone_comparison(self):
        ok = self.invoke("compare", "examples/compare-pass.json")
        self.assertEqual(ok["actual"], 0.005)
        self.assertEqual(ok["limit"], 0.005)
        self.assertEqual(ok["status"], "PASS")
        fail = self.invoke("compare", "-", code=1,
                           stdin=(ROOT / "examples/compare.json").read_bytes())
        self.assertEqual((fail["worst_index"], fail["actual"]), (1, 0.02))
        precise = (ROOT / "examples/compare-pass.json").read_bytes().replace(
            b"10.005", b"10.005000000000000000000001")
        result = self.invoke("compare", "-", code=1, stdin=precise)
        self.assertNotEqual(result["actual_decimal"], result["limit_decimal"])

    def test_invalid_comparison(self):
        source = (ROOT / "examples/compare.json").read_bytes()
        for bad in (source.replace(b"10.02,", b""), source.replace(b'"cm"', b'"rad"'),
                    source.replace(b"10.02", b"true"), source.replace(b"10.02", b"1e444"),
                    source.replace(b"10.02", b"NaN"), source.replace(b"[5,", b"[-1,"),
                    source.replace(b"10.02", b"1e308").replace(b"0, 1,", b"0, -1e307,")):
            with self.subTest(bad=bad):
                self.invoke("compare", "-", code=2, stdin=bad)

    def test_consistency_even_if_manifest_digest_recomputed(self):
        src = self.invoke("solve", "examples/solve.json", "--out", self.out / "s")
        result = self.invoke("check", src["artifact"], "--limits", "examples/limits.json",
                             "--out", self.out / "c")
        path = Path(result["artifact"])
        original = path.read_bytes()
        for mutation in ("metric", "operator", "limit", "normalized", "counts", "status"):
            doc = json.loads(original)
            del doc["manifest_sha256"]
            case = doc["cases"][0]
            if mutation == "metric":
                case["metrics"][0]["actual"] = 100
            elif mutation == "operator":
                case["checks"][0]["operator"] = ">="
            elif mutation == "limit":
                case["checks"][0]["limit"] = 10
            elif mutation == "normalized":
                case["normalized"]["tolerance"][0] = 10
            elif mutation == "counts":
                doc["failed"] = 1
            else:
                case["checks"][0]["status"] = case["status"] = doc["status"] = "FAIL"
                doc["failed"] = doc["passed"] = 1
            data = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            doc["manifest_sha256"] = sha256(data).hexdigest()
            path.write_text(json.dumps(doc), encoding="utf-8")
            with self.subTest(mutation=mutation):
                self.invoke("report", path, "--out", self.out / "invalid", code=2)

    def test_finite_chart_coordinates(self):
        request = json.loads((ROOT / "examples/pass.json").read_bytes())
        request["cases"] = request["cases"][:1]
        for i, (bias, limit) in enumerate(((0, 1e308), (1e308, 1.79e308))):
            params = request["cases"][0]["parameters"]
            params.update(bias=[bias, "mm"], tolerance=[limit, "mm"])
            result = self.invoke("run", "-", "--out", self.out / str(i),
                                 stdin=json.dumps(request).encode())
            svg = Path(result["html"]).read_text(encoding="utf-8").split("<svg", 1)[1].split("</svg>")[0]
            self.assertNotRegex(svg.lower(), "inf|nan")

