"""Independent formula witnesses, mixed-operation graphs and tamper checks."""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mechrunbook import machine


ROOT = Path(__file__).resolve().parents[1]


def sample(path="machine/graph"):
    return json.loads((ROOT/"examples"/(path+".json")).read_bytes())


def cli(*args, payload=None, code=0):
    p = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "machine", *args],
                       capture_output=True, input=payload, cwd=ROOT, timeout=30)
    if p.returncode != code or p.stderr:
        raise AssertionError((p.returncode, p.stdout[:500], p.stderr[:500]))
    return json.loads(p.stdout)


def minimal(actual="$stage.value", op="<=", limit=42):
    return dict(schema=1, mode="course", requirements={}, inputs={"x": 6},
                nodes={"stage": dict(op="calc", args=dict(value="=$inputs.x*7"))},
                checks={"bound": dict(actual=actual, cmp=op, limit=limit, unit="mm")})


class Execution(unittest.TestCase):
    def test_elastic_witness(self):
        spec = sample()
        result = machine.run(spec)
        self.assertEqual(result["status"], "PASS")
        self.assertFalse(result["engineering_release"])
        checks = result["checks"]
        moment = 4*9.80665*300
        inertia = 20*12**3/12
        self.assertAlmostEqual(checks["flexure"]["actual"], moment*300**2/(3*210000*inertia))
        self.assertAlmostEqual(checks["stress"]["actual"], moment*6/inertia)
        self.assertEqual(result["nodes"]["fixture"]["selected"]["id"], "P2")
        self.assertAlmostEqual(result["nodes"]["view"]["mass_kg"], 4+0.020*0.012*0.3*7800)
        self.assertEqual(sample(), spec)

    def test_missing_blocks_dependents_only(self):
        spec = sample()
        del spec["inputs"]["depth_mm"]
        result = machine.run(spec)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["nodes"]["view"], dict(status="MISSING", reference="$inputs.depth_mm"))
        self.assertEqual(result["checks"]["consistent"]["blocked_by"], ["beam", "view"])
        self.assertEqual(result["nodes"]["fixture"]["status"], "PASS")

    def test_limits_and_boundaries(self):
        for cmp, expected in [("==", "PASS"), ("<=", "PASS"), (">=", "PASS"), (">", "FAIL"), ("<", "FAIL")]:
            result = machine.run(minimal(op=cmp))
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["checks"]["bound"]["margin"], 0)
        with self.assertRaises(ValueError):
            machine.run(minimal(limit="$inputs.x"))

    def test_formulas_and_paths(self):
        spec = minimal(actual="=hypot($stage.xy.0,$stage.xy[1]) + sin(pi/2) + $stage.n[with-dash]")
        spec["nodes"]["stage"]["args"] = dict(xy=[3, 4], n={"with-dash": "=degrees(atan2(1,1))"})
        row = machine.run(spec)["checks"]["bound"]
        self.assertEqual(row["actual"], 51)
        self.assertEqual(row["margin"], -9)
        values = ["=cos(pi)", "=sqrt(81)", "=-$inputs.x**2", "=max(1,min(4,5))", "=ceil(log(exp(4)))"]
        spec = minimal()
        spec["nodes"]["stage"]["args"]["array"] = values
        self.assertEqual(machine.run(spec)["nodes"]["stage"]["array"], [-1, 9, -36, 4, 4])

    def test_invalid_arithmetic(self):
        cases = ["=().__class__", "=True", "=__import__('sys')", "=lambda:2", "=[1]", "=float(1)",
                 "=1/0", "=9**9999", "=1e9999", "=0.00000000000000001e-500", "=1+2 # comment",
                 "=0.123456789123456789", "=1e-200 * 1e-200", "=sqrt(-3)", "=pow(2,3)", "$unknown.x"]
        for value in cases:
            with self.subTest(value=value), self.assertRaises(ValueError):
                machine.run(minimal(actual=value))

    def test_no_cycles_or_implicit_operations(self):
        for change in [dict(op="exec", args={}), dict(op="calc", args={"value": "$stage.value"}),
                       dict(op="calc", args={"status": "PASS"}), dict(op="calc", args={}, extra=True)]:
            spec = minimal()
            spec["nodes"]["stage"] = change
            with self.assertRaises(ValueError):
                machine.run(spec)

    def test_integrated_modules(self):
        spec = minimal()
        for op, name in (("optimize", "optimize/course"), ("shaft", "verification/course"),
                         ("clearance", "verification/clearance"), ("sizing", "sizing/axis")):
            spec["nodes"][op] = dict(op=op, args=sample(name))
        data = sample("batch")
        data["cases"] = data["cases"][:1]
        spec["nodes"]["motion"] = dict(op="mechanism", args=data)
        result = machine.run(spec)
        self.assertEqual(result["status"], "PASS")
        self.assertNotIn("cost", json.dumps(result).lower())
        self.assertEqual(len(result["nodes"]["motion"]["curves"]["slider-ok"]["phase_deg"]), 361)
        spec["nodes"]["sweep"] = dict(op="sweep", args=sample("verification/crossing"))
        self.assertEqual(machine.run(spec)["issues"], [dict(kind="node", id="sweep", status="FAIL")])

    def test_nested_mode_locked(self):
        spec = minimal()
        spec["nodes"]["beam"] = dict(op="optimize", args=sample("optimize/engineering"))
        with self.assertRaises(ValueError):
            machine.run(spec)


class Selection(unittest.TestCase):
    def setUp(self):
        self.spec = minimal()
        self.spec["mode"] = "engineering"
        self.pool = [dict(id=i, capacity={"N": n}, complexity=c, data={"mass": 1},
                          quote={"amount": q, "currency": "CNY", "source": "synthetic"})
                     for i, n, c, q in [("X", 1, 0, 1), ("Z", 42, 2, 50), ("B", 50, 1, 90)]]
        self.spec["nodes"]["pick"] = dict(op="select", args=dict(need={"N": "$stage.value"}, candidates=self.pool))
        self.spec["nodes"]["after"] = dict(op="calc", args={"mass": "$pick.selected.data.mass"})

    def test_feasible_then_priced(self):
        result = machine.run(self.spec)
        self.assertEqual(result["nodes"]["pick"]["ranked"], ["Z", "B"])
        self.assertEqual(result["nodes"]["after"]["mass"], 1)
        self.pool[1]["quote"]["currency"] = "EUR"
        self.assertEqual(machine.run(self.spec)["nodes"]["pick"]["issue"], "MIXED_CURRENCY")

    def test_missing_source_and_infeasible(self):
        del self.pool[2]["quote"]["source"]
        result = machine.run(self.spec)
        self.assertEqual(result["nodes"]["pick"]["issue"], "UNSUPPORTED_QUOTE")
        self.assertEqual(result["nodes"]["after"]["status"], "BLOCKED")
        self.spec["inputs"]["x"] = 12
        self.assertEqual(machine.run(self.spec)["nodes"]["pick"]["issue"], "NO_FEASIBLE_CANDIDATE")

    def test_course_removes_quotes_before_ordering(self):
        self.spec["mode"] = "course"
        self.pool[1]["complexity"] = 1
        before = machine.run(self.spec)
        self.assertEqual(before["nodes"]["pick"]["ranked"], ["B", "Z"])
        self.pool[1]["quote"] = "=$missing.abc"
        self.pool[2]["quote"] = math.inf
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)/"clean"
            self.assertEqual(machine.run(self.spec, out=folder), before)
            for path in folder.iterdir():
                for token in (b"quote", b"synthetic", b"CNY"):
                    self.assertNotIn(token, path.read_bytes())
        self.spec["inputs"]["prices"] = {"unknown": 5}
        self.assertEqual(machine.run(self.spec), before)

    def test_course_keeps_quantity_requirements(self):
        spec = minimal()
        spec["checks"]["amount_required"] = dict(actual=9, cmp=">", limit=100, unit="pcs")
        self.assertEqual(machine.run(spec)["checks"]["amount_required"]["status"], "FAIL")
        spec["checks"]["price_cap"] = dict(actual=1, cmp="<", limit=10, unit="CNY")
        with self.assertRaises(ValueError):
            machine.run(spec)


class Replay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.a, self.b, self.c = [Path(temp.name)/k for k in ("a", "b", "c")]

    def test_correction_and_standalone_replay(self):
        spec = sample()
        spec["inputs"]["depth_mm"] = 10
        before = machine.run(spec, out=self.a)
        self.assertEqual(before["status"], "FAIL")
        self.assertLess(before["checks"]["flexure"]["margin"], 0)
        self.assertEqual(machine.verify(self.a)["status"], "FAIL")
        after = machine.run(sample(), previous=self.a, expect_sha256=before["manifest_sha256"], out=self.b)
        self.assertEqual(after["status"], "PASS")
        self.assertEqual(after["reused"], ["load", "fixture"])
        self.assertEqual(after["recomputed"], ["view", "beam"])
        self.assertEqual(after["revision"]["previous_checks"], before["checks"])
        third = machine.run(sample(), previous=self.b, out=self.c)
        self.assertEqual(third["recomputed"], [])
        (self.a/"manifest.json").unlink()
        (self.b/"input.json").unlink()
        self.assertEqual(machine.verify(self.c), dict(third, verified=True))

    def test_no_relaxation(self):
        spec = minimal()
        machine.run(spec, out=self.a)
        for change in [dict(requirements={"new": 7}), dict(mode="engineering"), dict(checks=minimal(limit=100)["checks"])]:
            with self.assertRaises(ValueError):
                machine.run(dict(spec, **change), previous=self.a)

    def test_integrity(self):
        spec = sample()
        machine.run(spec, out=self.a)
        with self.assertRaises(FileExistsError):
            machine.run(spec, out=self.a)
        with self.assertRaises(ValueError):
            machine.verify(self.a, expect_sha256="0"*64)
        for path in sorted(p for p in self.a.rglob("*") if p.is_file()):
            original = path.read_bytes()
            path.write_bytes(original+b" ")
            with self.subTest(path=path), self.assertRaises(ValueError):
                machine.verify(self.a)
            path.write_bytes(original)
        (self.a/"stale").touch()
        with self.assertRaises(ValueError):
            machine.run(spec, previous=self.a)

    def test_cli_discovery_and_replay(self):
        self.assertIn("scene", cli("tools")["operations"])
        source = minimal()
        raw = json.dumps(source).encode()
        pin = cli("run", "-", "--out", self.a, payload=raw)["manifest_sha256"]
        self.assertTrue(cli("verify", self.a, "--expect-sha256", pin)["verified"])
        source["inputs"]["x"] = 7
        revised = cli("run", "-", "--previous", self.a, "--out", self.b, payload=json.dumps(source).encode(), code=1)
        self.assertEqual(revised["checks"]["bound"]["margin"], -7)
        self.assertTrue(cli("verify", self.b, code=1)["verified"])
        self.assertEqual(cli("run", "-", payload=b'{"schema":1,"schema":1}', code=2)["status"], "ERROR")


if __name__ == "__main__":
    unittest.main()
