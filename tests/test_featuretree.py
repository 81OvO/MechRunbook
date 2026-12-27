"""Editable feature history, geometric oracles and negative evidence replay."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import asin, dist, pi, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import featuretree as ft
from mechrunbook.agent.cli import _json


EXAMPLES = Path(__file__).resolve().parents[1]/"examples/featuretree"


def example(name):
    return json.loads((EXAMPLES/(name+".json")).read_bytes())


def tree(*features, **params):
    return dict(schema="featuretree/1", units="mm", id="Part", features=list(features), parameters=params)


def base(**changes):
    row = dict(id="Stock", op="add", plane="XY", forward=8, profile=dict(kind="polygon",
               points=[[-20, -20], [20, -20], [20, 20], [-20, 20]]))
    return dict(row, **changes)


def hole(**changes):
    row = dict(id="Holes", op="hole", plane="XY", offset=8, direction=-1, center=[9, 0],
               diameter=4, depth=8)
    return dict(row, **changes)


def disc(center, radius):
    return dict(kind="circle", center=center, radius=radius)


class Design(unittest.TestCase):
    def test_discovery(self):
        info = ft.tools()
        self.assertEqual(info["native_status"], "NOT_RUN")
        for field in ("guide", "example", "counterexample"):
            self.assertTrue((EXAMPLES.parents[1]/info[field]).is_file())
        self.assertFalse(any(info[name+"_release"] for name in ("engineering", "manufacturing", "safety")))

    def test_forward_parameters_and_datums(self):
        spec = tree(dict(op="datum", id="Rear", plane="XZ", offset=-20),
                    dict(op="datum", id="Mid", plane="Rear", offset="a"),
                    base(plane="Mid", forward="a/2", reverse=2), a="length+1", length="2*b", b=4)
        untouched = deepcopy(spec)
        plan = ft.compile_tree(spec)
        self.assertEqual(spec, untouched)
        self.assertEqual(plan["dependencies"], dict(a=["length"], length=["b"], b=[]))
        self.assertEqual(plan["operations"][0]["offset"], -11)
        self.assertEqual(plan["operations"][0]["plane"], "XZ")
        self.assertEqual(plan["parameters"], ft.resolve_parameters(spec["parameters"]))
        used = set()
        self.assertAlmostEqual(ft.evaluate("sqrt(a)+b*sin(radians(90))", plan["parameters"], used), 7)
        self.assertEqual(used, {"a", "b"})

    def test_invalid_scalars(self):
        for bad in [None, True, float("inf"), float("nan"), [3], "xyz", "a.__class__",
                    "#", "1/0", "0**-1", "2**1000", "1e-1000", 10**500, "False", "$a", "log(-1)",
                    "__import__('os')", "x"*513, "1.234567890123456789"]:
            with self.subTest(value=bad), self.assertRaises(ValueError):
                ft.evaluate(bad, {"a": 1})
        for params in [dict(pi=3), dict(a="b", b="c", c="a"), dict(a="a"), dict(z="m+1"),
                       dict(sin=1), {"_a": 1}, {"a"*49: 1}, {"a"+str(i): i for i in range(257)}]:
            with self.subTest(params=params), self.assertRaises(ValueError):
                ft.resolve_parameters(params)

    def test_strict_tree(self):
        for spec in [tree(), tree(base(), unused=4), tree(base(), base()), tree(hole()),
                     tree(base(plane="Later")), tree(base(id="XY")), tree(base(units="inch")),
                     tree(base(forward=0)), tree(base(reverse=-1)), tree(base(to_face=[0, 0, 7])),
                     tree(base(profile=dict(kind="polygon", points=[[0, 0], [1, 0], [0, 0]]))),
                     tree(base(), dict(op="datum", id="Spare", plane="YZ", offset=5)),
                     tree(base(), hole(counterbore=dict(diameter=7, depth=8))),
                     tree(base(), hole(counterbore=dict(diameter=3, depth=2))),
                     tree(base(), hole(direction=0)), tree(base(op="rib", profile=disc([0, 0], 10))),
                     dict(tree(base()), schema=1), dict(tree(base()), units="m")]:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                ft.compile_tree(spec)

    def test_pattern_limits_and_single_seed(self):
        row = dict(kind="linear", count=2., delta=[0, 5])
        result = ft.compile_tree(tree(base(), hole(pattern=[row, dict(kind="mirror", axis="u", at=1)])))
        self.assertEqual([r["profile"]["center"] for r in result["operations"][1:]],
                         [[9, 0], [9, 5], [-7, 0], [-7, 5]])
        for bad in [[], [row]*9, dict(row, count=256), dict(row, count=0), dict(row, count=True),
                    dict(row, count=2.5), dict(row, delta=[0, 0]), dict(kind="circular", count=4),
                    dict(kind="mirror", axis="x"), dict(kind="polar", delta=3)]:
            with self.subTest(pattern=bad), self.assertRaises(ValueError):
                ft.compile_tree(tree(base(), hole(pattern=bad)))


@unittest.skipUnless(find_spec("OCP"), "optional OCCT kernel")
class Geometry(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/"part"

    def test_housing_and_negative(self):
        part, files = ft.render(example("housing"))
        self.assertEqual(len(part["operations"]), 16)
        self.assertEqual(part["readback"]["faces"], 38)
        self.assertAlmostEqual(part["geometry"]["volume_mm3"], 99448.24787218, places=5)
        self.assertAlmostEqual(part["readback"]["intersection_mm3"], 99448.24787218, places=5)
        self.assertEqual(sha256(files["FeatureTree.cs"]).hexdigest(), part["native_sha256"])
        self.assertEqual(part["native_status"], "NOT_RUN")
        with self.assertRaisesRegex(ValueError, "EdgeBreakout.*entrance"):
            ft.build(example("invalid"), out=self.root)
        self.assertFalse(self.root.exists())

    def test_shaft_volume_by_sections(self):
        spec = example("shaft")
        for length in (35, 48):
            spec["parameters"]["span"] = length
            report, files = ft.render(spec)
            stock = pi*(25*9**2 + length*12**2 + 25*10**2 + 15*8**2)
            c = .8
            bevel = pi*(17*c*c-2*c**3/3)
            fillets = pi*(2*19*c*c*(1-pi/4)+2*c**3*(5/3-pi/2))
            key = (length-12)*(3*sqrt(144-9)+144*asin(3/12)-6*8.5)
            estimate = stock-bevel+fillets-key-pi*(17*3**2+3*4**2)
            self.assertAlmostEqual(report["readback"]["volume_mm3"], estimate, places=5)
            self.assertIn(b"TOROIDAL_SURFACE", files["model.step"])
            self.assertIn(b"CONICAL_SURFACE", files["model.step"])

    def test_array_revision_and_deterministic_replay(self):
        spec = tree(base(profile=disc([0, 0], 35), forward=12),
                    hole(center=["pitch/2", 0], offset=12, depth=12, diameter="d",
                         counterbore=dict(diameter="width", depth="h"),
                         pattern=dict(kind="circular", center=[0, 0], count="n")),
                    pitch=46, n=4., d=6.6, width=11, h=6.5)
        for n, d, w, h in [(4, 6.6, 11, 6.5), (6, 9, 14, 8.5)]:
            spec["parameters"].update(d=d, n=n, width=w, h=h)
            root = self.root/str(n)
            part = ft.build(spec, out=root)
            self.assertEqual(len(part["operations"]), 1+2*n)
            expected = pi*(35**2*12-n/4*(d*d*(12-h)+w*w*h))
            self.assertAlmostEqual(part["geometry"]["volume_mm3"], expected, places=5)
            self.assertAlmostEqual(part["readback"]["intersection_mm3"], expected, places=5)
            pin = part["manifest_sha256"]
            check = ft.verify(root, expect_sha256=pin)
            self.assertEqual(check, dict(part, tool="featuretree verify", status="OK", verified=True))
            with self.assertRaises(FileExistsError):
                ft.build(spec, out=root)

    def test_signed_placements_and_closed_loop(self):
        from OCP.TopoDS import TopoDS_Solid
        for plane in ("XY", "XZ", "YZ"):
            spec = tree(base(plane=plane, offset=-4, forward=6, reverse=2, profile=dict(
                kind="polygon", points=[[2, 1], [8, 1], [8, 5], [2, 5], [2, 1]])))
            report, _ = ft.render(spec)
            uv = dict(zip(plane, (5, 3)))
            self.assertLess(dist(report["readback"]["center_mm"], [uv.get(k, -2) for k in "XYZ"]), 1e-7)
            self.assertIsInstance(ft.shape(spec), TopoDS_Solid)

    def test_incomplete_or_disconnected_operations(self):
        for bad in [hole(depth=9), hole(offset=6, depth=2), hole(offset=0), hole(center=[20, 0]),
                    hole(pattern=dict(kind="mirror", axis="v")),
                    base(id="same"), base(id="remote", offset=10), base(id="empty", op="cut", offset=10),
                    base(id="split", op="cut", profile=dict(kind="polygon",
                        points=[[-1, -23], [1, -23], [1, 23], [-1, 23]])),
                    base(id="crossing", op="cut", profile=dict(kind="polygon",
                        points=[[-2, -2], [2, 2], [2, -2], [-2, 2]]))]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ft.build(tree(base(), bad), out=self.root)
            self.assertFalse(self.root.exists())

    def test_edges_and_face_stops(self):
        cut = dict(id="Cut", op="cut", plane="XY", profile=disc([0, 0], 4), to_face=[10, 1, 8])
        valid, _ = ft.render(tree(base(), cut))
        self.assertAlmostEqual(valid["geometry"]["volume_mm3"], (1600-16*pi)*8)
        seed = dict(cut, profile=disc([9, 0], 1), to_face=[9, 0, 8],
                    pattern=dict(kind="circular", center=[0, 0], count=4))
        array, _ = ft.render(tree(base(), seed))
        self.assertAlmostEqual(array["geometry"]["volume_mm3"], (1600-4*pi)*8)
        with self.assertRaisesRegex(ValueError, "seam"):
            ft.shape(tree(base(profile=disc([0, 0], 10)),
                          dict(op="fillet", id="Edge", size=1, points=[[10, 0, 5]])))
        for bad in [dict(cut, to_face=[20, 0, 4]), dict(cut, to_face=[50, 0, 8]),
                    dict(cut, to_face=[20, 18, 8]), dict(cut, profile=disc([45, 0], 2)),
                    dict(op="chamfer", id="Edge", points=[[20, 20, 0]], size=.6),
                    dict(op="fillet", id="Edge", points=[[20, 20, 3], [20, 20, 4]], size=.6)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ft.shape(tree(base(), bad))

    def test_pin_inventory_and_rehashed_substitutions(self):
        stock = tree(base())
        report = ft.build(stock, out=self.root)
        pin = report["manifest_sha256"]
        with self.assertRaisesRegex(ValueError, "manifest"):
            ft.verify(self.root, expect_sha256="a"*64)
        extra = self.root/"unexpected.txt"
        extra.write_bytes(b"extra")
        with self.assertRaisesRegex(ValueError, "inventory"):
            ft.verify(self.root, expect_sha256=pin)
        extra.unlink()
        for name in ("result.json", "FeatureTree.cs", "request.json"):
            target = self.root/name
            original = target.read_bytes()
            manifest = self.root/"manifest.json"
            baseline = manifest.read_bytes()
            target.write_bytes(original+b"\n")
            with self.assertRaisesRegex(ValueError, name):
                self.rehash_and_verify(name)
            target.write_bytes(original)
            manifest.write_bytes(baseline)
        target.unlink()
        with self.assertRaisesRegex(ValueError, "inventory"):
            ft.verify(self.root, expect_sha256=pin)

    def rehash_and_verify(self, name):
        manifest = self.root/"manifest.json"
        entries = json.loads(manifest.read_bytes())
        entries["files"][name] = sha256((self.root/name).read_bytes()).hexdigest()
        manifest.write_bytes(_json(entries))
        ft.verify(self.root, expect_sha256=sha256(manifest.read_bytes()).hexdigest())

    def test_same_volume_centroid_and_bounds_but_different_holes(self):
        pair = hole(pattern=dict(kind="circular", count=2, center=[0, 0]))
        original = ft.build(tree(base(), pair), out=self.root)
        other, files = ft.render(tree(base(), dict(pair, center=[0, 9])))
        self.assertAlmostEqual(original["geometry"]["volume_mm3"], other["geometry"]["volume_mm3"])
        for field in ("center_mm", "bounds_mm"):
            self.assertLess(dist(original["geometry"][field], other["geometry"][field]), 1e-7)
        (self.root/"model.step").write_bytes(files["model.step"])
        with self.assertRaisesRegex(ValueError, "STEP"):
            self.rehash_and_verify("model.step")
