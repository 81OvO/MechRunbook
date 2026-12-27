"""The renderer accepts closed, measured operations only. Never bind to CAD."""
from copy import deepcopy
import unittest

from mechrunbook.featuretree.native import render


def sample():
    return dict(id="F001_Foot", op="add", plane="XZ", offset=-2, forward=8, reverse=4,
                profile=dict(kind="polygon", points=[[-8, -4], [8, -4], [8, 4], [-8, 4]]),
                volume_mm3=1536, center_mm=[0, 0, 0], bounds_mm=[-8, -6, -4, 8, 6, 4])


class NativeRenderTests(unittest.TestCase):
    def test_explicit_operations_only(self):
        foot = sample()
        bore = dict(foot, id="F002_Bore", op="cut", plane="YZ", offset=8, forward=0, reverse=16,
                    profile=dict(kind="circle", center=[0, 0], radius=2),
                    volume_mm3=1334.9380701702532)
        blend = dict(id="F003_Blend", op="fillet", points=[[8, 6, 0]], size=1,
                     volume_mm3=1333.2212554774329, center_mm=[-0.01, -0.01, 0],
                     bounds_mm=foot["bounds_mm"])
        # These records exercise code generation. No geometry is certified here.
        items = [foot, bore, blend, dict(blend, id="F004_Lead", op="chamfer")]
        before = deepcopy(items)
        code = render(items)
        self.assertEqual(items, before)
        self.assertEqual(code, render([dict(reversed(list(row.items()))) for row in items]))
        self.assertIn('new Op("F001_Foot","add",1,-2.0d,8.0d,4.0d', code)
        self.assertIn('new Op("F002_Bore","cut",0,8.0d,0.0d,16.0d', code)
        self.assertIn('new Op("F003_Blend","fillet",-1,', code)
        self.assertIn('new Op("F004_Lead","chamfer",-1,', code)
        self.assertNotIn("__MECHRUNBOOK_OPERATIONS__", code)
        for method in ("FeatureCut4", "FeatureExtrusion2", "FeatureFillet3", "InsertFeatureChamfer",
                       "InsertRefPlane", "GetErrorCode2", "GetExtremePoint", "GetMassProperties",
                       "FullyDefineSketch", "GetConstrainedStatus", "ForceRebuild3"):
            self.assertIn("." + method + "(", code)
        for method in ("GetActiveObject", "GetTypeFromProgID", "CreateInstance", "NewDocument",
                       "OpenDoc", "SaveAs", "CloseDoc", "ExitApp", "Process.Start", "SetUserPreference"):
            self.assertNotIn(method, code)

    def test_reject_code_and_coercion(self):
        bad = ('F1");throw new Exception();//', "F1\n", "foo.cs", "bad-id", "名字", "9name", "A"*61)
        for key in ("id", "op", "plane", "offset", "forward", "reverse", "volume_mm3"):
            for value in (*bad, float("inf"), float("nan"), True, [], None):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    render([dict(sample(), **{key: value})])
        for bad_number in (10**400, float("nan"), 2j, True, "0d"):
            for key in ("bounds_mm", "center_mm", "points"):
                item = sample()
                if key == "points":
                    item["profile"][key][0][1] = bad_number
                else:
                    item[key][0] = bad_number
                with self.subTest(key=key), self.assertRaises(ValueError):
                    render([item])

    def test_reject_unknown_missing_or_duplicate(self):
        item = sample()
        for rows in ([], None, [None], [item] * 257, [item, dict(item, id=item["id"].upper())],
                     [dict(item, op="cut")], [dict(item, extra=True)],
                     [dict(item, forward=0, reverse=0)], [dict(item, forward=-1)],
                     [dict(item, center_mm=[20, 0, 0])], [dict(item, volume_mm3=0)],
                     [dict(item, bounds_mm=[0]*6)], [dict(item, center_mm=[0]*4)]):
            with self.assertRaises(ValueError):
                render(rows)
        for key in item:
            with self.subTest(key=key), self.assertRaises(ValueError):
                render([{k: v for k, v in item.items() if k != key}])

    def test_reject_bad_profile_or_edge_list(self):
        item = sample()
        for profile in (None, {}, dict(kind="polygon", points=[[0, 0], [1, 0]]),
                        dict(kind="polygon", points=[[i, 0] for i in range(129)]),
                        dict(kind="polygon", points=[[0, 0], [1, 2], [0, 0]]),
                        dict(kind="circle", radius=0, center=[0, 0]),
                        dict(kind="circle", radius=2, center=[1, 2, 3]),
                        dict(kind="circle", radius=2, center=[1, 2], code="run"),
                        dict(kind="circle", radius="1.25", center=[1, 2])):
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                render([dict(item, profile=profile)])
        edge = dict(id="F002_edge", op="fillet", points=[[8, 6, 0]], size=1,
                    volume_mm3=1200, center_mm=[0]*3, bounds_mm=item["bounds_mm"])
        for patch in (dict(size=0), dict(size=True), dict(points=[]), dict(points=[[0, 0]]),
                      dict(points=[[8, 6, 0]]*2), dict(points=[[8, 6, i] for i in range(65)])):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                render([item, dict(edge, **patch)])


if __name__ == "__main__":
    unittest.main()
