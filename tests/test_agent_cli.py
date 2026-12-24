"""Exercise the exact CLI and the boundary between failed designs and valid evidence."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook.agent import compile_brief, solve
from mechrunbook.agent.solid import plate_step

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT/"examples"/"agent"


def sample(name):
    return json.loads((INPUT/(name+".json")).read_bytes())


def invoke(*args, stdin=None, code=0):
    run = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", *args], cwd=ROOT,
                         input=stdin, capture_output=True, timeout=45)
    if run.returncode != code or run.stderr:
        raise AssertionError((run.returncode, run.stdout[:500], run.stderr[:500]))
    return json.loads(run.stdout)


def inventory(root):
    return {p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob("*") if p.is_file()}


class AgentCLI(unittest.TestCase):
    def test_catalog_and_trace_from_clauses(self):
        desc = invoke("agent", "tools")
        self.assertTrue(all((ROOT/q).is_file() for q in desc["examples"].values()))
        with TemporaryDirectory() as folder:
            dest = Path(folder)/"test"
            run = invoke("agent","run",INPUT/"brief.json","--out",dest)
            self.assertEqual((run["recommended"],run["attempt_count"]),("B24x12",2))
            verify = invoke("agent","verify",dest,"--expect-sha256",run["manifest_sha256"])
            self.assertTrue(verify["verified"])
            self.assertEqual(verify["manifest_sha256"],sha256((dest/"manifest.json").read_bytes()).hexdigest())
            lines = [json.loads(line) for line in (dest/"trace.jsonl").read_bytes().splitlines()]
            self.assertEqual([r["action"] for r in lines],["requirements","screen","design","verify","feedback",
                                                         "design","verify","draw","stop"])
            self.assertEqual(len(lines[0]["clauses"]),12)
            self.assertEqual(lines[4]["excluded"],["B22x12"])
            self.assertEqual(lines[4]["next_candidate"],"B24x12")
            self.assertEqual(lines[3]["passed"],False)
            self.assertEqual(lines[6]["passed"],True)
            for index in ("01","02"):
                self.assertTrue(invoke("fea","verify",dest/"studies"/index)["verified"])
            self.assertTrue(invoke("manufacture","verify",dest/"drawing")["verified"])
            solid = (dest/"part.step").read_bytes()
            self.assertIn(b"FACETED_BREP(",solid)
            self.assertEqual(solid.count(b"FACE_SURFACE("),6)
            self.assertIn(b"(300.,24.,12.)",solid)
            self.assertIn((sample("brief")["drawing"]+"-01").encode(),solid)
            self.assertEqual(json.loads((dest/"results.json").read_bytes()),solve(sample("repair")))

    def test_clause_senses_and_units(self):
        source = sample("brief")
        original = deepcopy(source)
        spec, trace = compile_brief(source)
        self.assertEqual(spec,sample("repair"))
        self.assertEqual(source,original)
        self.assertEqual(trace[0]["value"],300)
        other = deepcopy(source)
        other["requirements"] = ["Span = 300 mm","Payload = 10000 g","Side force = 100 N","Compression = 1 kN",
                                 "Tip deflection <= 1500 um","Normal stress <= 85000000 Pa","Beam mass <= 0.75 kg",
                                 "Bare beam frequency >= 100 Hz","Buckling factor >= 5","Lower deviation = -0.1 mm",
                                 "Upper deviation = 200 µm","Underside Ra <= 1.6 µm"]
        self.assertEqual(solve(source),solve(other))
        for line in ("Side force = 50 N","Span = 300","Span = 0.3 M","Span = 0.3 m extra",
                     "Span >= 0.3 m","Span = nan m", 300, "长度 = 300 mm"):
            with self.subTest(line=line), self.assertRaises(ValueError):
                solve(dict(source, requirements=[line]+source["requirements"][1:]))
        with self.assertRaises(ValueError):
            solve(dict(source,task=spec["task"]))
        with self.assertRaises(ValueError):
            plate_step(dict(solve(spec)["manufacturing"],drawing="BAD'"))

    def test_stops_no_release_or_orphan_files(self):
        for case,stop in [("missing","MISSING"),("budget","BUDGET"),("impossible","EXHAUSTED")]:
            with self.subTest(case=case), TemporaryDirectory() as tmp:
                dest = Path(tmp)/"evidence"
                a = invoke("agent","run",INPUT/(case+".json"),"--out",dest,code=1)
                b = invoke("agent","verify",dest,code=1)
                self.assertEqual((a["stop"],b["stop"],b["status"]),(stop,stop,"FAIL"))
                self.assertTrue(b["verified"])
                self.assertIsNone(b["recommended"])
                self.assertFalse(any((dest/f).exists() for f in ("part.step","drawing")))
                self.assertFalse(b["engineering_release"])
                self.assertEqual((dest/"studies").exists(),case!="missing")

    def test_replay_detects_mutations_and_foreign_digest(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)/"case"
            invoke("agent","run",INPUT/"engineering.json","--out",root)
            initial = inventory(root)
            invoke("agent","run",INPUT/"course.json","--out",root,code=2)
            invoke("agent","verify",root,"--expect-sha256","0"*64,code=2)
            self.assertEqual(initial,inventory(root))
            for name in ("results.json","report.html","part.step","studies/01/modes.csv","drawing/base.svg",
                         "trace.jsonl","manifest.json"):
                p = root/name
                p.write_bytes(initial[name]+b" ")
                invoke("agent","verify",root,code=2)
                p.write_bytes(initial[name])
            (root/"studies/extra").mkdir()
            invoke("agent","verify",root,code=2)

    def test_course_never_evaluates_or_emits_price(self):
        with TemporaryDirectory() as tmp:
            a,b = (Path(tmp)/c for c in ("plain","changed"))
            invoke("agent","run",INPUT/"course.json","--out",a)
            raw = json.dumps(sample("course"))[:-1]+',"prices":{"n":1e9999,"extra":'+"9"*6000+'}}'
            invoke("agent","run","-","--out",b,stdin=raw.encode())
            self.assertEqual(inventory(a),inventory(b))
            for key in (b'"prices"',b'"cost"',b'_fen',b'DEMO-STEEL-A'):
                self.assertNotIn(key,b"".join(inventory(a).values()))

    def test_invalid_brief_creates_no_directory(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)/"review"
            for data in (b'{"schema":1,"schema":1}',b'{"mode":"course","task":{"payload_kg":1e-900}}',
                         b'{"task":{"side_N":1.000000000000000000001}}',b'{"requirements":["x"]}'):
                error = invoke("agent","run","-","--out",dest,code=2,stdin=data)
                self.assertEqual((error["status"],error["tool"]),("ERROR","agent run"))
                self.assertFalse(dest.exists())

