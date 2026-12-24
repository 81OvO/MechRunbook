"""Free feature modelling, geometric controls and evidence replay."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import dist, pi
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook.solid import build, shape, tools, verify
from mechrunbook.solid.spec import resolve


EXAMPLE = Path(__file__).resolve().parents[1]/"examples/solid/profile.json"


def graph(*rows, **params):
    return dict(schema=1, parameters=params, features=list(rows), result=rows[-1]["id"])


def box(**changes):
    return {**dict(id="a", op="box", size=[4, 8, 9]), **changes}


class Validation(unittest.TestCase):
    def test_tools_are_available_without_a_kernel(self):
        self.assertIn("revolve", tools()["operations"])
        self.assertFalse(tools()["engineering_release"])

    def test_bound_expressions(self):
        a = graph(box(size=["w+1", "2*w", "sqrt(w*w)"]), w=4)
        self.assertEqual(resolve(a)[0]["size"], [5, 8, 4])
        self.assertEqual(a["features"][0]["size"][0], "w+1")

    def test_incomplete_or_ambiguous_graph(self):
        for g in [graph(box(), box()), graph(box(), box(id="b")),
                  graph(box(), dict(id="bad", op="cut", base="a", tool="bad")),
                  graph(box(), spare=7), graph(box(length=3)), graph(box(id=""))]:
            with self.subTest(g=g), self.assertRaises(ValueError):
                resolve(g)

    def test_bad_scalars_never_reach_the_kernel(self):
        for x in [True, float("inf"), -1, 0, "1/0", "1e-1000", "2**1000", "other",
                  "1 # ignore", "sqrt(-1)", "__import__('math')", "a.b", [2]]:
            with self.subTest(x=x), self.assertRaisesRegex(ValueError, "features.*'a'"):
                resolve(graph(box(size=[x, 4, 5])))


@unittest.skipUnless(find_spec("OCP"), "optional OCCT kernel")
class Geometry(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)/"part"

    def test_independent_areas_and_feature_change(self):
        spec = json.loads(EXAMPLE.read_bytes())
        first = build(spec, self.folder)
        web = (52*20 + (13+22)*10/2 + 50*pi - (9 - 9*pi/4)) * 8
        turned = (9**2*10 + 2*(9**2 + 9*7 + 7**2)/3)*pi
        self.assertAlmostEqual(first["volume_mm3"], web + turned - 20*9*pi - 10*4*4, places=6)
        self.assertAlmostEqual(first["readback"]["intersection_mm3"], first["volume_mm3"], places=6)
        model = (self.folder/"model.step").read_bytes()
        self.assertIn(b"CYLINDRICAL_SURFACE", model)
        self.assertIn(b"CONICAL_SURFACE", model)
        spec["parameters"]["bore"] = 8
        larger = build(spec, self.folder.parent/"revision")
        self.assertAlmostEqual(first["volume_mm3"] - larger["volume_mm3"], 20*7*pi, places=6)
        self.assertEqual(verify(self.folder, expect_sha256=first["manifest_sha256"]), dict(first, verified=True))
        self.assertEqual((self.folder/"model.step").read_bytes(), model)
        with self.assertRaises(FileExistsError):
            build(spec, self.folder)

    def test_oblique_extrusion_with_explicit_arc_closure(self):
        profile = [[0, 0], [8, 0], {"via": [4, 4], "to": [0, 0]}]
        data = graph(dict(id="arc", op="extrude", profile=profile, height=10,
                          origin=[1, 2, 3], axis=[0, -3, 4], x_dir=[1, 0, 0]))
        part = build(data, self.folder)
        self.assertAlmostEqual(part["volume_mm3"], 80*pi, places=6)
        h = 16 / (3*pi)
        self.assertLess(dist(part["centroid_mm"], [5, 2 + .8*h - 3, 3 + .6*h + 4]), 1e-7)
        self.assertTrue(verify(self.folder)["verified"])

    def test_off_axis_quarter_revolve(self):
        part = build(graph(dict(id="ring", op="revolve", angle=90, origin=[5, 4, 3],
                                axis=[1, 0, 0], x_dir=[0, 1, 0],
                                profile=[[2, 0], [6, 0], [6, 10], [2, 10]])), self.folder)
        self.assertAlmostEqual(part["volume_mm3"], 80*pi, places=6)
        self.assertLess(dist(part["bounds_mm"], [5, 4, 3, 15, 10, 9]), 1e-7)

    def test_rotation_about_offset_then_translation(self):
        part = build(graph(box(), dict(id="moved", op="transform", base="a",
                                       origin=[2, 1, 0], angle=90, shift=[2, 7, 3])), self.folder)
        self.assertLess(dist(part["centroid_mm"], [1, 8, 7.5]), 1e-7)

    def test_reuse_transformed_tool_and_common(self):
        from OCP.TopoDS import TopoDS_Solid
        sample = graph(box(), dict(id="copy", op="transform", base="a", shift=[3, 0, 0]),
                       dict(id="overlap", op="common", base="a", tool="copy"))
        self.assertIsInstance(shape(sample), TopoDS_Solid)
        self.assertAlmostEqual(build(sample, self.folder)["volume_mm3"], 72, places=6)

    def test_invalid_profile_or_frame(self):
        for row in [dict(op="extrude", profile=[[0, 0], [3, 8], [3, 0], [0, 8]], height=2),
                    dict(op="revolve", profile=[[1, 2], [3, 4], [-1, 6]]),
                    dict(op="extrude", profile=[[0, 0], {"via": [1, 1], "to": [2, 2]}], height=4),
                    dict(op="box", size=[1, 2, 3], axis=[1, 0, 0])]:
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "'bad'"):
                build(graph(dict(id="bad", **row)), self.folder)
            self.assertFalse(self.folder.exists())

    def test_ambiguous_edge(self):
        with self.assertRaisesRegex(ValueError, "matched 3 edges"):
            shape(graph(box(), dict(id="ambiguous", op="fillet", base="a", radius=1, points=[[0, 0, 0]])))

    def test_disconnected_empty_and_missed_operations(self):
        for op in ("cut", "common", "fuse"):
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, "features.*'miss'"):
                build(graph(box(), box(id="b", origin=[20, 0, 0]),
                            dict(id="miss", op=op, base="a", tool="b")), self.folder)
            self.assertFalse(self.folder.exists())

    def test_rehashed_same_volume_substitution(self):
        spec = graph(box(), dict(id="tool", op="cylinder", origin=[2, 2, -1], height=11, radius=1),
                     dict(id="cut", op="cut", base="a", tool="tool"))
        original = build(spec, self.folder)
        alternate = deepcopy(spec)
        alternate["features"][1]["origin"][1] = 6
        other = self.folder.parent/"other"
        changed = build(alternate, other)
        self.assertAlmostEqual(original["volume_mm3"], changed["volume_mm3"])
        self.assertEqual(original["bounds_mm"], changed["bounds_mm"])
        step = (other/"model.step").read_bytes()
        (self.folder/"model.step").write_bytes(step)
        manifest = self.folder/"manifest.json"
        old = manifest.read_text()
        manifest.write_text(old.replace(original["step_sha256"], sha256(step).hexdigest()))
        with self.assertRaisesRegex(ValueError, "STEP"):
            verify(self.folder)

    def test_pin_and_evidence_set(self):
        build(graph(box()), self.folder)
        with self.assertRaisesRegex(ValueError, "pinned"):
            verify(self.folder, expect_sha256="0"*64)
        extra = self.folder/"junk.txt"
        extra.write_text("extra")
        with self.assertRaisesRegex(ValueError, "file set"):
            verify(self.folder)
        extra.unlink()
        (self.folder/"result.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "result.json"):
            verify(self.folder)
