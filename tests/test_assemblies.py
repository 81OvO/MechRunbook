"""Nominal static assembly, failure history, cache invalidation and exact replay."""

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
from unittest.mock import patch

from mechrunbook import assemblies


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "assemblies"


def example(name="nest"):
    return json.loads((EXAMPLES / (name + ".json")).read_bytes())


def sample():
    model = example()
    model["revisions"] = model["revisions"][:1]
    return model


def codes(row):
    return {entry["code"] for entry in row["issues"]}


class Discovery(unittest.TestCase):
    def test_tools_without_kernel(self):
        script = ("from mechrunbook import assemblies; import sys; "
                  "print(assemblies.tools()['status'], 'OCP' in sys.modules)")
        runner = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT, capture_output=True,
                                text=True, check=True)
        self.assertEqual(runner.stdout.strip(), "OK False")
        self.assertEqual(assemblies.tools()["guide"], "examples/assemblies/README.md")

    def test_schema(self):
        for key, value in (("schema", True), ("units", "cm"), ("angle_unit", "rad"), ("cache", {}),
                           ("revisions", []), ("root", "missing")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                assemblies.build(dict(sample(), **{key: value}))


@unittest.skipUnless(find_spec("OCP"), "assembly rebuild uses optional OCCT")
class Assemblies(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "case"

    def test_named_step_and_dimensions(self):
        result = assemblies.build(sample(), out=self.out)
        step = (self.out / "r001.step").read_bytes()
        self.assertEqual(result["status"], "OK")
        self.assertEqual(sha256(step).hexdigest(), result["rounds"][0]["step_sha256"])
        self.assertIn(b"NEXT_ASSEMBLY_USAGE_OCCURRENCE", step)
        record = json.loads((self.out / "r001.json").read_bytes())
        self.assertEqual(record["readback"]["occurrences"]["/"]["product"], "Tool")
        self.assertEqual(record["readback"]["occurrences"]["nest_2/pin"]["world"][0][-1], 61)
        self.assertEqual(record["bom"]["flat"], {"Plate": 2, "Button": 2})
        self.assertEqual(record["bom"]["levels"][0]["quantity"], 2)
        self.assertEqual(record["readback"]["solids"], 4)
        self.assertTrue(all(not result[key] for key in ("engineering_release", "manufacturing_release",
                                                       "safety_release")))
        self.assertAlmostEqual(record["readback"]["products"]["Plate"]["common_mm3"],
                               (40 * 30 - pi * 4.1 ** 2) * 8)
        self.assertAlmostEqual(record["mates"]["nest_2/seat"]["shared_mm2"], pi * (6 ** 2 - 4.1 ** 2))
        self.assertAlmostEqual(record["mates"]["nest_1/guide"]["diametral_clearance_mm"], .4)
        self.assertEqual(record["screening"]["rejected_by_bounds"], 4)
        self.assertEqual(list(record["screening"]["common_mm3"].values()), [0, 0])

    def test_incremental_execution_vs_full(self):
        from mechrunbook.assemblies import geometry, revision
        with patch.object(geometry, "construct", wraps=geometry.construct) as shape, \
             patch.object(geometry, "place", wraps=geometry.place) as pose, \
             patch.object(revision, "_overlap", wraps=revision._overlap) as narrow:
            result = assemblies.build(example(), out=self.out)
            self.assertEqual([shape.call_count, pose.call_count, narrow.call_count], [4, 10, 5])
            for spy in (shape, pose, narrow):
                spy.reset_mock()
            replay = assemblies.verify(self.out, expect_sha256=result["manifest_sha256"])
            self.assertEqual([shape.call_count, pose.call_count, narrow.call_count], [6, 12, 6])
        self.assertTrue(replay["full_rebuild"])
        self.assertEqual(result["rounds"], replay["rounds"])
        for rev, row in zip(example()["revisions"], result["rounds"]):
            isolated = assemblies.build(dict(example(), revisions=[rev]))["rounds"][0]
            for k in ("geometry_sha256", "state_sha256", "step_sha256"):
                self.assertEqual(isolated[k], row[k])

    def test_axis_failure_cannot_be_cleared_by_a_later_revision(self):
        result = assemblies.build(example("wrong_axis"), out=self.out)
        replay = assemblies.verify(self.out, expect_sha256=result["manifest_sha256"])
        self.assertTrue(replay["verified"])
        self.assertEqual(replay["status"], "FAIL")
        self.assertEqual(replay["last_status"], "OK")
        self.assertEqual(replay["failed_revisions"], ["B"])
        self.assertEqual(codes(replay["rounds"][1]), {"WRONG_AXIS"})
        self.assertEqual(replay["rounds"][1]["interferences"], [])
        record = json.loads((self.out / "r002.json").read_bytes())
        self.assertNotEqual(record["occurrences"]["nest_1"]["product"], record["occurrences"]["nest_2"]["product"])
        self.assertEqual(record["readback"]["occurrences"]["nest_2/pin"]["product"], "Eccentric")
        self.assertAlmostEqual(record["mates"]["nest_2/guide"]["offset_mm"], .1)

    def test_bad_fit_and_physical_collision(self):
        q = sample()
        q["drivers"]["bore"] = "=$pin-0.2"
        row = assemblies.build(q)["rounds"][0]
        self.assertEqual(codes(row), {"CLEARANCE", "INTERFERENCE"})
        self.assertEqual(len(row["interferences"]), 2)
        self.assertAlmostEqual(row["interferences"][0]["volume_mm3"], pi * (3.9 ** 2 - 3.8 ** 2) * 8)

    def test_moved_assembly_and_no_face_patch(self):
        q = sample()
        child = q["groups"]["Tool"]["children"][0]
        child.update(axis=[1, 2, 3], deg=23, at_mm=[-4, 55, 30])
        child["repeat"]["step_mm"] = [110, 0, 0]
        row = assemblies.build(q)["rounds"][0]
        self.assertEqual(row["status"], "OK")
        q["groups"]["Nest"]["children"][1]["at_mm"][0] = 70
        row = assemblies.build(q)["rounds"][0]
        self.assertIn("NO_CONTACT_PATCH", codes(row))
        q["groups"]["Nest"]["children"][1]["at_mm"] = [15, 15, "=$gauge+1"]
        row = assemblies.build(q)["rounds"][0]
        self.assertEqual(codes(row), {"SHORT_ENGAGEMENT", "FACE_GAP"})

    def test_mate_change_only_invalidates_its_own_check(self):
        q = sample()
        q["drivers"]["minimum"] = 7
        q["groups"]["Nest"]["mates"][0]["engagement_mm"] = "$minimum"
        q["revisions"].append(dict(id="check", configuration="standard", drivers=dict(minimum=9)))
        a, b = assemblies.build(q)["rounds"]
        self.assertEqual(a["step_sha256"], b["step_sha256"])
        self.assertEqual(codes(b), {"SHORT_ENGAGEMENT"})
        self.assertEqual([b["recompute"][key]["rebuilt"] for key in
                          ("parts", "placements", "interfaces", "narrow_phase")], [0, 0, 2, 0])

    def test_suppressed_assembly_and_required_child(self):
        q = sample()
        q["revisions"].extend([dict(id="Trim", configuration="standard", suppress=["nest_2"]),
                               dict(id="Open", configuration="standard", suppress=["nest_2/pin"])])
        _, trimmed, open_nest = assemblies.build(q)["rounds"]
        self.assertEqual((trimmed["status"], trimmed["instances"], trimmed["mates"]), ("OK", 2, 2))
        self.assertEqual(codes(open_nest), {"REQUIRED_MATE_SUPPRESSED"})
        for mate in q["groups"]["Nest"]["mates"]:
            mate["optional"] = True
        self.assertEqual(assemblies.build(q)["status"], "OK")

    def test_unused_datum_is_not_silently_moved_or_lost(self):
        q = sample()
        base = q["parts"]["Button"]
        base["datums"]["top"] = dict(kind="plane", point_mm=[0, 0, 4], normal=[0, 0, 1])
        alt = q["parts"]["New"] = deepcopy(base)
        alt["solid"]["features"][1]["height"] = 5
        alt["datums"]["top"]["point_mm"][2] = 5
        q["revisions"][0]["replace"] = {"nest_1/pin": "New", "nest_2/pin": "New"}
        row = assemblies.build(q, out=self.out)["rounds"][0]
        self.assertEqual(codes(row), {"UNMATED_DATUM_CHANGED"})
        record = json.loads((self.out / "r001.json").read_bytes())
        self.assertEqual(set(record["reference_parts"]), {"Button"})
        self.assertNotIn("Button", record["bom"]["flat"])
        del alt["datums"]["top"]
        self.assertIn("LOST_DATUM", codes(assemblies.build(q)["rounds"][0]))
        del q["groups"]["Nest"]["mates"]
        self.assertIn("UNCHECKED_REPLACEMENT", codes(assemblies.build(q)["rounds"][0]))

    def test_reverse_key_order_and_two_missing_datums(self):
        q = sample()
        # Python insertion order differs from the serialized request.
        q["parts"]["Plate"]["datums"] = {
            "top": dict(kind="plane", point_mm=[50, 60, 0], normal=[0, 0, 1]),
            "guide": dict(kind="bore", center_mm=[0, 0, 0], axis=[0, 0, 1], diameter_mm=6)}
        result = assemblies.build(q, out=self.out)
        self.assertEqual(result["status"], "FAIL")
        replay = assemblies.verify(self.out, expect_sha256=result["manifest_sha256"])
        self.assertEqual(result["rounds"], replay["rounds"])
        self.assertEqual([item["id"] for item in replay["rounds"][0]["issues"][:2]], ["Plate.guide", "Plate.top"])

    def test_stale_inventory_and_rehashed_forgery(self):
        result = assemblies.build(sample(), out=self.out)
        pin = result["manifest_sha256"]
        with self.assertRaises(ValueError):
            assemblies.build(sample(), out=self.out)
        with self.assertRaises(ValueError):
            assemblies.verify(self.out, expect_sha256="0" * 64)
        extra = self.out / "cached"
        extra.mkdir()
        with self.assertRaises(ValueError):
            assemblies.verify(self.out, expect_sha256=pin)
        extra.rmdir()
        manifest = self.out / "manifest.json"
        source = self.out / "input.json"
        old_input = source.read_bytes()
        source.write_bytes(old_input + b"\n")
        with self.assertRaises(ValueError):
            assemblies.verify(self.out, expect_sha256=pin)
        source.write_bytes(old_input)
        old_manifest = manifest.read_bytes()
        for name in ("r001.json", "r001.step", "r001-bom.csv"):
            path = self.out / name
            old = path.read_bytes()
            path.write_bytes(old + b" ")
            m = json.loads(old_manifest)
            m["files"][name] = sha256(path.read_bytes()).hexdigest()
            data = (json.dumps(m, sort_keys=True, indent=2) + "\n").encode()
            manifest.write_bytes(data)
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "recomputed output differs"):
                assemblies.verify(self.out, expect_sha256=sha256(data).hexdigest())
            path.write_bytes(old)
            manifest.write_bytes(old_manifest)
        m = json.loads(old_manifest)
        m["version"] = "0.0.0"
        manifest.write_bytes(json.dumps(m).encode())
        with self.assertRaises(ValueError):
            assemblies.verify(self.out, expect_sha256=sha256(manifest.read_bytes()).hexdigest())
        manifest.write_bytes(old_manifest)
        (self.out / "r001.step").unlink()
        with self.assertRaises(ValueError):
            assemblies.verify(self.out, expect_sha256=pin)

    def test_invalid_graph_and_targets(self):
        for adapter in (
            lambda q: q["drivers"].update(pin="=$bore"),
            lambda q: q["groups"]["Nest"]["children"].append(dict(id="loop", group="Tool")),
            lambda q: q["groups"]["Tool"]["children"][0]["repeat"].update(count=True),
            lambda q: q["groups"]["Nest"]["children"][1].update(id="table"),
            lambda q: q["groups"]["Nest"]["mates"][0].update(a="missing.axis"),
            lambda q: q["revisions"][0].update(suppress=["nest_3"]),
            lambda q: q["revisions"][0].update(replace={"nest_2": "Plate"}),
            lambda q: q["revisions"][0].update(replace={"nest_2/pin": "Plate"}, suppress=["nest_2"]),
            lambda q: q["revisions"][0].update(drivers={"bore": 9}),
            lambda q: q["parts"]["Plate"]["datums"]["guide"].update(axis=[0, 0, 0]),
        ):
            q = sample()
            adapter(q)
            with self.assertRaises(ValueError):
                assemblies.build(q)

    def test_normal_cli_replay_in_fresh_process(self):
        def cmd(*args):
            proc = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "assemblies", *args],
                                  cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            return json.loads(proc.stdout)
        result = cmd("build", str(EXAMPLES / "wrong_axis.json"), "--out", str(self.out))
        replay = cmd("verify", str(self.out), "--expect-sha256", result["manifest_sha256"])
        self.assertTrue(replay["verified"])
        self.assertEqual(replay["rounds"], result["rounds"])
