"""Geometry, exchange and challenge tests for shapeops."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import pi, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import api, shapeops
from mechrunbook.shapeops.spec import resolve

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "shapeops"


def example(name):
    return json.loads((EXAMPLES / (name + ".json")).read_bytes())


def block():
    return dict(schema=1, revision="A", units="mm", checks=[], outputs=["stock"],
                features=[dict(id="stock", op="box", size=[20, 10, 5])])


class Discovery(unittest.TestCase):
    def test_tools(self):
        self.assertIn("shapeops", api.tools()["tools"])
        self.assertIn("thickness", shapeops.tools()["checks"])
        self.assertFalse(shapeops.tools()["manufacturing_release"])

    def test_invalid_requests(self):
        for edit in (dict(schema=True), dict(units="m"), dict(outputs=[]), dict(outputs=["stock", "stock"]),
                     dict(revision=""), dict(other=1), dict(parameters={"w": 2}), dict(checks=None)):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                resolve(dict(block(), **edit))

    def test_invalid_feature(self):
        for feature in (dict(id="Stock", op="box", size=[1, 1, 1]),
                        dict(id="x", op="derive", base="later", angle=90),
                        dict(id="x", op="split", base="stock", origin=[0, 0, 1], axis=[0, 0, 0], positive="p"),
                        dict(id="x", op="box", size=[1, True, 3]),
                        dict(id="x", op="box", size=[1, "unknown", 3]),
                        dict(id="x", op="box", size=[1, 2, 3]),
                        dict(id="x", op="derive", base="stock", mirror=1),
                        dict(id="x", op="sweep", profile=[[0, 0], [1, 1]], path=[[0, 0, 0]]*3)):
            data = block()
            data["features"].append(feature)
            with self.subTest(feature=feature), self.assertRaises(ValueError):
                resolve(data)

    def test_invalid_inspections(self):
        for item in (dict(kind="overlap", a="stock", b="stock", min_mm3=1),
                     dict(kind="surface", body="stock", min_radius_mm=2, grid=5.0),
                     dict(kind="thickness", body="stock", lines=[], min_mm=3),
                     dict(kind="turn", body="stock", axis=[1, 0, 0], origin=[0, 0, 0],
                          stations_mm=[1, 1], min_deg=10, max_deg=12),
                     dict(kind="surface", body="lost", min_radius_mm=1)):
            with self.subTest(check=item), self.assertRaises(ValueError):
                resolve(dict(block(), checks=[dict(item, id="test")]))


@unittest.skipUnless(find_spec("OCP"), "OCP required for shape inspection")
class Geometry(unittest.TestCase):
    def test_containment(self):
        result = shapeops.build(example("overlap"))
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["issues"], ["fit", "peg/blank"])
        self.assertAlmostEqual(result["checks"][0]["overlap_mm3"], 72*pi)

    def test_trim_tool_and_floating_copy(self):
        request = block()
        request["features"].extend([
            dict(id="limit", op="box", size=[10, 10, 10], origin=[12, 0, 0]),
            dict(id="tip", op="common", base="stock", tool="limit"),
            dict(id="loose", op="derive", base="tip", shift=[0, 0, 5.2])])
        request["outputs"] = ["tip", "loose"]
        result = shapeops.build(request)
        self.assertAlmostEqual(result["outputs"]["tip"]["volume_mm3"], 400)
        request["features"].append(dict(id="joined", op="fuse", base="tip", tool="loose"))
        request["outputs"] = ["joined"]
        with self.assertRaisesRegex(ValueError, "one connected solid"):
            shapeops.build(request)

    def test_curved_path(self):
        request = block()
        request["features"] = [dict(id="stock", op="sweep",
                                    path=[[0, 0, 0], [0, 0, 10], [2, 0, 20], [5, 0, 30]],
                                    profile=[[-2, -1], [2, -1], [2, 1], [-2, 1]])]
        result = shapeops.build(request)
        self.assertLess(result["history"][0]["approximation_error_mm"], 1e-4)
        self.assertGreater(result["outputs"]["stock"]["volume_mm3"], 8*sqrt(30**2 + 5**2))

    def test_duct_revision(self):
        a, b = example("thin"), example("duct")
        before, after = shapeops.build(a), shapeops.build(b)
        self.assertEqual(before["issues"], ["walls"])
        self.assertEqual(before["status"], "FAIL")
        self.assertEqual(after["status"], "SOLVED")
        self.assertAlmostEqual(before["checks"][0]["minimum_chord_mm"], .8)
        self.assertAlmostEqual(after["checks"][0]["minimum_chord_mm"], 2.5)
        self.assertGreater(after["outputs"]["duct"]["volume_mm3"], before["outputs"]["duct"]["volume_mm3"])
        self.assertEqual(after["input_sha256"], api.digest(b))
        self.assertNotEqual(before["manifest_sha256"], after["manifest_sha256"])

    def test_rail_controls_real_section(self):
        request = example("rail")
        original = deepcopy(request)
        result = shapeops.build(request)
        self.assertEqual(original, request)
        self.assertEqual(result["status"], "SOLVED")
        self.assertAlmostEqual(result["outputs"]["strap"]["volume_mm3"], 160, delta=.001)
        self.assertAlmostEqual(result["checks"][0]["angle_deg"], 40.044, delta=.02)
        for point in request["features"][0]["guide"]:
            point[1] *= -1
        reversed_result = shapeops.build(request)
        self.assertAlmostEqual(reversed_result["checks"][0]["angle_deg"], -40.044, delta=.02)
        self.assertIn("twist", reversed_result["issues"])

    def test_malformed_guide(self):
        for guide in ([[0, 0, 0], [1, 2, 20]], [[6, 0, 20], [6, 0, 0]], [[3, 0, 5], [3, 0, 10]]):
            data = example("rail")
            data["features"][0]["guide"] = guide
            with self.subTest(guide=guide), self.assertRaises(ValueError):
                shapeops.build(data)

    def test_split_derive_recombine(self):
        data = block()
        data.update(parameters=dict(x=8), outputs=["whole", "mirror"])
        data["features"].extend([
            dict(op="split", id="west", positive="east", base="stock", origin=["x", 0, 0], axis=[1, 0, 0]),
            dict(op="derive", id="mirror", base="west", mirror=True, axis=[1, 0, 0], shift=[-3, 0, 0]),
            dict(op="fuse", id="whole", base="west", tool="east")])
        data["checks"] = [dict(kind="clearance", id="room", a="whole", b="mirror", min_mm=2)]
        result = shapeops.build(data)
        self.assertEqual(result["status"], "SOLVED")
        self.assertAlmostEqual(result["outputs"]["whole"]["volume_mm3"], 1000)
        self.assertAlmostEqual(result["outputs"]["mirror"]["volume_mm3"], 400)
        self.assertAlmostEqual(result["outputs"]["mirror"]["in_model"]["centroid_mm"][0], -7)
        self.assertAlmostEqual(result["checks"][0]["distance_mm"], 3)
        data["parameters"]["x"] = 21
        with self.assertRaises(ValueError):
            shapeops.build(data)

    def test_oblique_split(self):
        data = block()
        data["outputs"] = ["a", "b"]
        data["features"].append(dict(op="split", id="a", positive="b", base="stock",
                                     origin=[5, 0, 0], axis=[1, 1, 0]))
        result = shapeops.build(data)
        self.assertAlmostEqual(result["outputs"]["a"]["volume_mm3"], 5*5*5/2)
        self.assertEqual(result["pairs"][0]["overlap_mm3"], 0)
        self.assertEqual(result["status"], "SOLVED")

    def test_real_overlap(self):
        data = block()
        data["features"].append(dict(id="copy", op="derive", base="stock", shift=[17, 0, 0]))
        data["outputs"].append("copy")
        data["checks"] = [dict(id="root", kind="overlap", a="stock", b="copy", min_mm3=100),
                          dict(id="gap", kind="clearance", a="stock", b="copy", min_mm=0)]
        result = shapeops.build(data)
        self.assertEqual(result["issues"], ["gap", "stock/copy"])
        self.assertAlmostEqual(result["pairs"][0]["overlap_mm3"], 150)
        data["features"].append(dict(id="joined", op="fuse", base="stock", tool="copy"))
        data.update(outputs=["joined"], checks=data["checks"][:1])
        joined = shapeops.build(data)
        self.assertEqual(joined["status"], "SOLVED")
        self.assertAlmostEqual(joined["outputs"]["joined"]["volume_mm3"], 1850)
        self.assertEqual(set(joined["witnesses"]), {"stock", "copy"})

    def test_cylinder_sample(self):
        data = block()
        data["features"] = [dict(op="cylinder", id="stock", radius=5, height=10)]
        data["checks"] = [
            dict(id="round", body="stock", kind="surface", min_radius_mm=6),
            dict(id="chord", body="stock", kind="thickness", min_mm=7,
                 lines=[dict(through=[0, 3, 5], direction=[3, 0, 0])])]
        result = shapeops.build(data)
        self.assertAlmostEqual(result["outputs"]["stock"]["volume_mm3"], 250*pi)
        self.assertAlmostEqual(result["checks"][0]["minimum_radius_mm"], 5)
        self.assertAlmostEqual(result["checks"][1]["minimum_chord_mm"], 2*sqrt(25-9))
        self.assertEqual(result["issues"], ["round"])

    def test_inconclusive_probes(self):
        data = block()
        data["checks"] = [
            dict(id="outside", kind="thickness", body="stock", min_mm=1,
                 lines=[dict(through=[1, 15, 2], direction=[1, 0, 0])]),
            dict(id="centered", kind="turn", body="stock", axis=[0, 0, 1], origin=[10, 5, 0],
                 stations_mm=[1, 4], min_deg=-1, max_deg=1)]
        result = shapeops.build(data)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["pending"], ["outside", "centered"])

    def test_fresh_pinned_replay(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "bundle"
            result = shapeops.build(block(), out=root)
            pin = sha256((root / "manifest.json").read_bytes()).hexdigest()
            self.assertEqual(result["manifest_sha256"], pin)
            self.assertEqual(shapeops.verify(root, expect_sha256=pin),
                             dict(result, verified=True, tool="shapeops verify"))
            with self.assertRaises(ValueError):
                shapeops.build(block(), out=root)
            with self.assertRaises(ValueError):
                shapeops.verify(root, expect_sha256="0"*64)
            extra = root / "extra"
            extra.touch()
            with self.assertRaises(ValueError):
                shapeops.verify(root, expect_sha256=pin)
            extra.unlink()
            for file in ("input.json", "manifest.json", "model.step", "body-stock.step", "result.json"):
                original = (root / file).read_bytes()
                (root / file).write_bytes(original + b" ")
                with self.subTest(file=file), self.assertRaises(ValueError):
                    shapeops.verify(root, expect_sha256=pin)
                (root / file).write_bytes(original)
            (root / "model.step").unlink()
            with self.assertRaises(ValueError):
                shapeops.verify(root, expect_sha256=pin)

    def test_modified_ledger(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "edited"
            shapeops.build(block(), out=root)
            f = root / "model.step"
            fake = f.read_bytes().replace(b"2000-01-01", b"2010-01-01")
            self.assertNotEqual(fake, f.read_bytes())
            f.write_bytes(fake)
            path = root / "manifest.json"
            ledger = json.loads(path.read_bytes())
            ledger["files"][f.name] = sha256(fake).hexdigest()
            path.write_text(json.dumps(ledger), encoding="utf-8")
            with self.assertRaises(ValueError):
                shapeops.verify(root, expect_sha256=sha256(path.read_bytes()).hexdigest())
