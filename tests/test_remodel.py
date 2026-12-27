"""Neutral STEP takeover, physical direct edits, refusal paths and bundle replay."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import pi
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import api, remodel
from mechrunbook.agent.cli import _json
from mechrunbook.remodel.spec import validate

SOURCE = Path(__file__).resolve().parents[1]
BODY = {"contains_mm": [5, 24, 5]}


def request(name, data, *operations):
    return dict(schema=1, units="mm", source=dict(file=name, sha256=sha256(data).hexdigest()),
                operations=list(operations))


def resize(feature, **kw):
    return dict(op="resize", body=BODY, feature=feature, **kw)


class Entry(unittest.TestCase):
    def test_discovery_without_ocp(self):
        self.assertIn("remodel", api.tools()["tools"])
        probe = ("import sys, json\nfrom mechrunbook import remodel\n"
                 "print(json.dumps([remodel.tools()['status'], 'OCP' in sys.modules]))")
        result = subprocess.run([sys.executable, "-B", "-c", probe], cwd=SOURCE, check=True, capture_output=True)
        self.assertEqual(json.loads(result.stdout), ["OK", False])

    def test_bounded_input(self):
        r = request("stock.stp", b"a", resize(dict(kind="hole"), diameter_mm=5))
        validate(r)
        for key, bad in (("schema", True), ("units", "in"), ("operations", []), ("hook", "run")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(dict(r, **{key: bad}))
        for name in ("../stock.stp", "other/stock.stp", "A:stock.stp", "job.py", "aux.step"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate(dict(r, source=dict(r["source"], file=name)))
        for invalid in (False, -1, 0, float("nan"), float("inf"), "8"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate(dict(r, operations=[resize(dict(kind="hole"), diameter_mm=invalid)]))


@unittest.skipUnless(find_spec("OCP"), "OCCT 8 required for neutral geometry")
class Remodel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from examples.remodel.make_case import make
        cls.folder = TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.examples = Path(cls.folder.name)/"generated"
        make(cls.examples)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.out = self.base/"delivery"

    def example(self, name):
        return json.loads((self.examples/(name+".json")).read_bytes())

    def build(self, req, **kw):
        return remodel.build(req, base_dir=kw.get("base_dir", self.examples), out=kw.get("out", self.out))

    def cli(self, args, code):
        p = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "remodel", *map(str, args)],
                           cwd=SOURCE, capture_output=True)
        self.assertEqual(p.returncode, code, p.stdout[:500]+p.stderr[:500])
        return json.loads(p.stdout)

    def fixture(self, data, *steps):
        path = self.base/"任意件 855.stp"
        path.write_bytes(data)
        return request(path.name, data, *steps)

    def test_scan_arbitrary_name_and_reordered_occurrences(self):
        from mechrunbook.remodel.brep import export, read_solids
        path = self.examples/"fixture.stp"
        data = path.read_bytes()
        other = self.base/"无预设名字 101.STEP"
        other.write_bytes(export(read_solids(data)[::-1]))
        first, second = remodel.scan(path), remodel.scan(other)
        self.assertEqual(first["bodies"], second["bodies"])
        self.assertEqual(first["occurrences"], 2)
        self.assertNotEqual(first["source_sha256"], second["source_sha256"])
        plate = max(first["bodies"], key=lambda b: b["faces"])
        self.assertEqual(sorted(f["opening"] for f in plate["features"] if f["kind"] == "hole"),
                         ["blind", "through", "through"])
        self.assertEqual(len(plate["through_groups"][0]), 2)

    def test_actual_pattern_pad_slot_and_offset(self):
        req = self.example("change")
        result = self.build(req)
        self.assertEqual(result["status"], "OK")
        for key in ("engineering_release", "manufacturing_release", "safety_release"):
            self.assertFalse(result[key])
        self.assertEqual(result["native_status"], "NOT_RUN")
        self.assertEqual(result["unchanged_occurrences"], 1)
        self.assertEqual(len(result["readback"]["references"]), 3)
        for h in result["history"]:
            self.assertAlmostEqual(h["geometry"]["stock_difference_mm3"], 0, places=4)
        plate = max(remodel.scan(self.out/"model.step")["bodies"], key=lambda b: b["faces"])
        # Offset adds 1 mm around the boss and above the blind floor.
        expected = (80*60-3*16*pi-(19*6+9*pi))*11 - 9*pi*6 + 36*pi*9
        self.assertAlmostEqual(expected, plate["volume_mm3"], places=4)
        slots = [f for f in plate["features"] if f["kind"] == "slot"]
        self.assertEqual([(f["width_mm"], f["length_mm"], f["depth_mm"]) for f in slots], [(6, 25, 11)])
        self.assertEqual(result["result_sha256"], sha256((self.out/"model.step").read_bytes()).hexdigest())
        self.assertTrue(remodel.verify(self.out, expect_sha256=result["manifest_sha256"])["verified"])
        with self.assertRaises(ValueError):
            self.build(req)

    def test_blind_depth_and_bore_ref_survive(self):
        info = remodel.scan(self.examples/"fixture.stp")
        plate = max(info["bodies"], key=lambda b: b["faces"])
        hole = next(f for f in plate["features"] if f.get("opening") == "blind")
        req = self.example("ambiguous")
        req["operations"] = [dict(resize(dict(ref=hole["ref"]), diameter_mm=5, depth_mm=7),
                                  body={"ref": plate["ref"]})]
        result = self.build(req)
        f = result["history"][0]["geometry"]["after"][0]
        self.assertEqual(f["ref"], hole["ref"])
        self.assertEqual(f["ends_mm"], [[65, 40, 3], [65, 40, 10]])
        self.assertAlmostEqual(result["history"][0]["difference"]["net_mm3"], pi*(3**2*5-2.5**2*7), places=5)

    def test_oblique_axis_scan_round_trip(self):
        from examples.remodel.make_case import plate
        from mechrunbook.remodel.brep import export, k
        solid = k.make(dict(op="transform", axis=[1, 2, 3], angle=27, base="p"), dict(p=plate()))
        req = self.fixture(export([solid]))
        b = remodel.scan(self.base/req["source"]["file"])["bodies"][0]
        slot = next(f for f in b["features"] if f["kind"] == "slot")
        req["operations"] = [dict(resize(dict(kind="slot", at_mm=slot["center_mm"], axis=slot["axis"]),
                                          length_mm=20), body=dict(ref=b["ref"]))]
        result = self.build(req, base_dir=self.base)
        self.assertEqual(result["status"], "OK")
        self.assertAlmostEqual(result["history"][0]["difference"]["removed_mm3"], 160, places=3)

    def test_cylindrical_seam_split_slot(self):
        from mechrunbook.remodel.brep import export, k
        body = k.BRepPrimAPI_MakeBox(80, 60, 10).Shape()
        tool = k.make(dict(op="box", origin=[25, 25, -1], size=[25, 10, 12]), {})
        for x in (25, 50):
            cap = k.make(dict(op="cylinder", origin=[x, 30, -1], radius=5, height=12), {})
            tool = k.BRepAlgoAPI_Fuse(tool, cap).Shape()
        part = k.one_solid(k.BRepAlgoAPI_Cut(body, tool).Shape())
        req = self.fixture(export([part]), resize(dict(kind="slot"), length_mm=43))
        r = self.build(req, base_dir=self.base)
        self.assertAlmostEqual(r["history"][0]["difference"]["removed_mm3"], 800, places=4)

    def test_stepped_wall_is_not_a_through_hole(self):
        from mechrunbook.remodel.brep import export, k
        body = k.BRepPrimAPI_MakeBox(80, 60, 10).Shape()
        for depth, radius in ((-1, 3), (6, 5)):
            cut = k.make(dict(op="cylinder", origin=[15, 30, depth], radius=radius, height=12), {})
            body = k.one_solid(k.BRepAlgoAPI_Cut(body, cut).Shape())
        req = self.fixture(export([body]), resize(dict(kind="hole", at_mm=[15, 30, 8]), diameter_mm=8))
        result = self.build(req, base_dir=self.base)
        self.assertEqual([f["opening"] for f in result["source_bodies"][0]["features"] if f["kind"] == "hole"],
                         ["stepped", "stepped"])
        self.assertEqual(result["issues"][0]["code"], "UNSUPPORTED_WALL")

    def test_exchange_transforms_actual_replacement(self):
        req = self.example("replace")
        result = self.build(req)
        item = result["history"][0]
        self.assertEqual(item["geometry"]["residuals_mm"], [0, 0])
        self.assertEqual(item["geometry"]["placement_3x4"],
                         [[0, 0, -1, 0], [0, 1, 0, -245], [1, 0, 0, -100]])
        self.assertEqual(len(item["geometry"]["repaired_datums"]), 3)
        self.assertAlmostEqual(item["difference"]["added_mm3"], pi*(6.5**2-5**2)*8, places=4)
        self.assertEqual(result["occurrences"], 2)
        self.assertEqual(len(result["readback"]["references"]), 1)
        pins = [p.stem for p in (self.out/"sources").iterdir()]
        self.assertCountEqual(pins, [req["source"]["sha256"], req["operations"][0]["part"]["sha256"]])
        replay = self.cli(["verify", self.out, "--expect-sha256", result["manifest_sha256"]], 0)
        self.assertTrue(replay["verified"])

    def test_replacement_loses_service_datum(self):
        from examples.remodel.make_case import plate
        from mechrunbook.remodel.brep import export
        req = self.example("replace")
        op = req["operations"][0]
        own = self.fixture(export([plate(6.5, blind=False)]))
        op.update(part=own["source"], replacement_datums=op["datums"])
        (self.base/req["source"]["file"]).write_bytes((self.examples/req["source"]["file"]).read_bytes())
        req["references"][0]["feature"] = dict(kind="hole", at_mm=[65, 40, 8])
        result = self.build(req, base_dir=self.base)
        self.assertEqual(result["issues"][0]["code"], "LOST_REFERENCE")
        self.assertFalse((self.out/"model.step").exists())

    def test_malformed_cli_and_partial_step(self):
        data = (self.examples/"fixture.stp").read_bytes()
        bad = self.base/"broken.stp"
        bad.write_bytes(b"ISO-10303-21;\nGARBAGE;\nEND-ISO-10303-21;")
        self.assertEqual(self.cli(["scan", bad], 2)["status"], "ERROR")
        for entity in (b"garbage;", b"#88111 = UNKNOWN_SOLID(4);",
                       b"#99111 = DOCUMENT_FILE('vendor.stp');"):
            bad.write_bytes(data.replace(b"ENDSEC;\nEND-ISO", entity+b"\nENDSEC;\nEND-ISO"))
            with self.subTest(entity=entity), self.assertRaises(ValueError):
                remodel.scan(bad)

    def test_no_loose_shells(self):
        from mechrunbook.remodel.brep import export, k
        box = k.BRepPrimAPI_MakeBox(20, 30, 10).Shape()
        face = next(k.subshapes(box, k.TopAbs_FACE))
        path = self.base/"mixed.stp"
        path.write_bytes(export([box, face]))
        with self.assertRaises(ValueError):
            remodel.scan(path)

    def test_ambiguous_replay_and_wrong_axis(self):
        result = self.cli(["build", self.examples/"ambiguous.json", "--out", self.out], 1)
        self.assertEqual(result["issues"][0]["code"], "AMBIGUOUS_FEATURE")
        self.assertFalse((self.out/"model.step").exists())
        replay = remodel.verify(self.out, expect_sha256=result["manifest_sha256"])
        self.assertEqual((replay["status"], replay["verified"]), ("FAIL", True))
        req = self.example("ambiguous")
        req["operations"][0]["feature"]["axis"] = [1, 0, 0]
        result = self.build(req, out=self.base/"wrong-axis")
        self.assertEqual(result["issues"][0]["code"], "WRONG_AXIS")

    def test_invalid_picks_interference_and_noop(self):
        op = lambda p, d: dict(op="offset", body=BODY, feature=dict(kind="plane", at_mm=p), distance_mm=d)
        for i, (step, code) in enumerate([
                (op([10, 10, 0], 1), "MISSING_FEATURE"), (op([200, 20, 0], 1), "MISSING_FEATURE"),
                (op([10, 30, 0], 1), "ASSEMBLY_INTERFERENCE"),
                (resize(dict(kind="slot"), width_mm=8), "NO_GEOMETRY_CHANGE"),
                (resize(dict(kind="slot"), width_mm=20), "NON_CAPSULE_SLOT"),
                (dict(resize(dict(kind="boss"), height_mm=9), body=dict(contains_mm=[10, 10, 4])),
                 "MISSING_BODY")]):
            req = dict(self.example("ambiguous"), operations=[step])
            with self.subTest(code=code):
                result = self.build(req, out=self.base/str(i))
                self.assertEqual(result["issues"][0]["code"], code)

    def test_pattern_alias_and_overlap(self):
        req = self.example("change")
        a = req["operations"][0]
        for i, (patch, code) in enumerate([
                (dict(holes=[a["holes"][0]]*2), "DUPLICATE_TARGET"),
                (dict(centers_mm=[[12, 15, 5], [18, 15, 5]]), "OVERLAPPING_PATTERN")]):
            result = self.build(dict(req, operations=[dict(a, **patch)]), out=self.base/str(i))
            self.assertEqual(result["issues"][0]["code"], code)

    def test_no_partial_success(self):
        req = self.example("change")
        req["operations"] = [req["operations"][2], resize(dict(kind="hole"), diameter_mm=9)]
        result = self.build(req)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(len(result["history"]), 1)
        self.assertIsNone(result["result_sha256"])
        self.assertFalse((self.out/"model.step").exists())

    def test_wrong_source_and_stale_or_forged_manifest(self):
        req = self.example("ambiguous")
        bad = deepcopy(req)
        bad["source"]["sha256"] = "0"*64
        with self.assertRaises(ValueError):
            self.build(bad)
        result = self.build(req)
        pin = result["manifest_sha256"]
        def verify(expected=pin):
            return remodel.verify(self.out, expect_sha256=expected)
        with self.assertRaises(ValueError):
            verify("0"*64)
        extra = self.out/"sources"/"unused.stp"
        extra.write_bytes(b"unused")
        with self.assertRaises(ValueError):
            verify()
        extra.unlink()
        source = next((self.out/"sources").iterdir())
        blob = source.read_bytes()
        source.write_bytes(blob + b"\n")
        with self.assertRaises(ValueError):
            verify()
        source.write_bytes(blob)
        manifest = self.out/"manifest.json"
        old = json.loads(manifest.read_bytes())
        manifest.write_bytes(_json(dict(old, version="0.0.0")))
        with self.assertRaises(ValueError):
            verify(sha256(manifest.read_bytes()).hexdigest())
        # Even a newly rehashed forged report must not survive regeneration.
        report = self.out/"report.json"
        report.write_bytes(_json(dict(json.loads(report.read_bytes()), status="OK")))
        old["files"]["report.json"] = sha256(report.read_bytes()).hexdigest()
        manifest.write_bytes(_json(old))
        with self.assertRaises(ValueError):
            verify(sha256(manifest.read_bytes()).hexdigest())

    def test_model_is_rebuilt_before_comparison(self):
        result = self.build(self.example("replace"))
        pin = result["manifest_sha256"]
        (self.out/"model.step").write_bytes((self.examples/"fixture.stp").read_bytes())
        with self.assertRaises(ValueError):
            remodel.verify(self.out, expect_sha256=pin)
