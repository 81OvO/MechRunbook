"""Neutral-file measurements, symmetric revisions, static interfaces and replay."""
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

from mechrunbook import api, modelcheck


def sample(name="fixture"):
    root = Path(__file__).resolve().parents[1]/"examples"/"modelcheck"
    return json.loads((root/(name+".json")).read_bytes())


def pins(*xs):
    p = dict(schema=1, result="plug", features=[dict(id="plug", op="cylinder", radius=2, height=5)])
    positions = [dict(part="pin", xyz_mm=[x, 0, 0]) for x in xs]
    rows = [dict(pose, id=f"s{i}", material="A") for i, pose in enumerate(positions)]
    r = dict(id="one", instances=rows, assembly=dict(compose=deepcopy(positions)))
    return dict(schema=1, parts=dict(pin=dict(solid=p)), materials=dict(A=8000, B=2700), revisions=[r])


def repeat(req):
    nxt = deepcopy(req["revisions"][0])
    nxt["id"] = "two"
    req["revisions"].append(nxt)
    return nxt


class ModelcheckContract(unittest.TestCase):
    def test_discovery(self):
        self.assertIn("modelcheck", api.tools()["tools"])
        self.assertFalse(modelcheck.tools()["engineering_release"])

    def test_matrices_and_units(self):
        for key, value in [("xyz_mm", [0, 0, False]), ("rotation", [[1, 0, 0], [0, 1, 0], [0, 0, -1]]),
                           ("rotation", [[1, 0, 0], [0, 2, 0], [0, 0, 1]]), ("units", "inch"),
                           ("material", "unknown"), ("require_unique_pose", 1)]:
            r = pins(0)
            r["revisions"][0]["instances"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                modelcheck.build(r)

    def test_duplicate_ids_and_invalid_changes(self):
        r = pins(0, 4)
        r["revisions"][0]["instances"][1]["id"] = "s0"
        with self.assertRaises(ValueError):
            modelcheck.build(r)
        r = pins(0)
        nxt = repeat(r)
        for c in (dict(id="s0", kinds=["pose", "pose"]), dict(id="absent", kinds=["added"]),
                  dict(id="s0", kinds=["pose"], regions_mm=[[0, 0, 0, 1, 1, 1]])):
            nxt["changes"] = [c]
            with self.assertRaises(ValueError):
                modelcheck.build(r)

    def test_bad_source_paths(self):
        for path in ("/abs.stp", "../x.step", "t/../x.step", "x.txt", "r:x.step", "nul.step"):
            req = pins(0)
            req["parts"]["pin"] = dict(step=path, sha256="a"*64)
            with self.assertRaises(ValueError):
                modelcheck.build(req)


@unittest.skipUnless(find_spec("OCP"), "requires cadquery-ocp-novtk 8")
class ModelcheckGeometry(unittest.TestCase):
    def test_reordered_parts_and_local_removal(self):
        out = modelcheck.build(sample())
        self.assertEqual(out["status"], "OK")
        a, b = out["revisions"]
        self.assertEqual(a["instances"][0]["body_numbers"], [2])
        self.assertEqual(a["instances"][0]["orientation"]["status"], "OK")
        self.assertEqual(a["orientation_status"], "UNVERIFIED")
        self.assertAlmostEqual(a["checks"][0]["nominal_radial_mm"], .1)
        self.assertAlmostEqual(b["checks"][1]["distance_mm"], .1)
        self.assertAlmostEqual(b["changes"][0]["removed_mm3"], 40*pi)
        self.assertEqual(b["changes"][0]["outside_mm3"], 0)
        self.assertAlmostEqual(a["mass_kg"] - b["mass_kg"], 40*pi*2700e-9)
        self.assertEqual(b["changes"][1]["observed"], [])
        self.assertEqual(out["material_status"], "DECLARED_ONLY")
        self.assertFalse(out["manufacturing_release"])

    def test_equal_volume_equal_centroid_moved_holes(self):
        result = modelcheck.build(sample("swap"))
        self.assertEqual(result["status"], "FAIL")
        hit = result["revisions"][0]["candidates"][0]
        self.assertTrue(hit["same_area"] and hit["same_topology"])
        self.assertAlmostEqual(hit["missing_mm3"], 64*pi)
        self.assertAlmostEqual(hit["extra_mm3"], 64*pi)

    def test_interchangeable_ids(self):
        r = pins(0, 10)
        nxt = repeat(r)
        nxt["instances"][0]["xyz_mm"] = [10, 0, 0]
        nxt["instances"][1]["xyz_mm"] = [0, 0, 0]
        nxt["changes"] = [dict(id="s0", kinds=["pose"]), dict(id="s1", kinds=["pose"])]
        out = modelcheck.build(r)
        self.assertEqual(out["status"], "UNVERIFIED")
        self.assertIn("two/IDENTITY_UNRESOLVED:s0", out["pending"])

    def test_unobservable_rotation(self):
        r = pins(0)
        nxt = repeat(r)
        nxt["instances"][0]["rotation"] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]
        nxt["changes"] = [dict(id="s0", kinds=["pose"])]
        result = modelcheck.build(r)
        self.assertIn("two/ROTATION_UNRESOLVED:s0", result["pending"])
        r = pins(0)
        r["revisions"][0]["instances"][0]["require_unique_pose"] = True
        self.assertEqual(modelcheck.build(r)["status"], "UNVERIFIED")

    def test_nonunique_assignment_and_overlap(self):
        r = pins(0, 0)
        r["revisions"][0]["interference"] = "listed"
        out = modelcheck.build(r)
        self.assertEqual(out["status"], "UNVERIFIED")
        self.assertIn("one/AMBIGUOUS_ASSIGNMENT", out["pending"])
        r["revisions"][0]["interference"] = "all"
        out = modelcheck.build(r)
        self.assertEqual(out["status"], "FAIL")
        self.assertIn("one/STATIC_OVERLAP", out["failures"])

    def test_missing_extra_shift(self):
        for coords, issue in [([0], "SOLID_COUNT"), ([0, 10, 20], "SOLID_COUNT"), ([0, 10.1], "NO_BIJECTION")]:
            r = pins(0, 10)
            r["revisions"][0]["assembly"] = pins(*coords)["revisions"][0]["assembly"]
            self.assertIn("one/"+issue, modelcheck.build(r)["failures"])

    def test_bad_stock_mass_and_center(self):
        req = pins(0, 10)
        req["revisions"][0].update(bom=[dict(part="pin", material="A", quantity=1)], mass_kg=9,
                                    center_mm=[1, 0, 0])
        out = modelcheck.build(req)
        self.assertEqual(set(out["failures"]), {"one/BOM", "one/MASS", "one/CENTER"})
        self.assertAlmostEqual(out["revisions"][0]["mass_kg"], 40*pi*8000e-9)
        self.assertAlmostEqual(out["revisions"][0]["center_mm"][0], 5)

    def test_material_change_and_new_member(self):
        req = pins(0)
        nxt = repeat(req)
        nxt["instances"][0]["material"] = "B"
        nxt["instances"].append(dict(id="extra", part="pin", material="B", xyz_mm=[8, 0, 0]))
        nxt["assembly"]["compose"].append(dict(part="pin", xyz_mm=[8, 0, 0]))
        self.assertEqual(modelcheck.build(req)["status"], "FAIL")
        nxt["changes"] = [dict(id="s0", kinds=["material"]), dict(id="extra", kinds=["added"])]
        req["revisions"].append(dict(deepcopy(req["revisions"][0]), id="three",
                                     changes=[dict(id="extra", kinds=["removed"]),
                                              dict(id="s0", kinds=["material"])]))
        self.assertEqual(modelcheck.build(req)["status"], "OK")

    def test_shifted_boundary_in_same_overall_stock(self):
        from mechrunbook.modelcheck import geometry as g
        with TemporaryDirectory() as temp:
            root = Path(temp)
            req = dict(schema=1, materials=dict(alloy=2700), parts={}, revisions=[])
            for label, split in (("A", 3), ("B", 4)):
                bodies = [g.k.BRepPrimAPI_MakeBox(g.k.gp_Pnt(x, 0, 0), n, 2, 5).Shape()
                          for x, n in ((0, split), (split, 8-split))]
                data = g.export(bodies)
                filename = label+".stp"
                (root/filename).write_bytes(data)
                ref = dict(step=filename, sha256=sha256(data).hexdigest())
                req["parts"][label] = ref
                req["revisions"].append(dict(id=label, assembly=ref,
                                              instances=[dict(id="block", part=label, material="alloy")]))
            out = modelcheck.build(req, base_dir=root)
            self.assertIn("B/CHANGE_SET:block", out["failures"])
            change = out["revisions"][1]["changes"][0]
            self.assertTrue(change["partition_changed"])
            self.assertEqual(change["added_mm3"]+change["removed_mm3"], 0)

    def test_unapproved_edit_and_unchanged_part(self):
        r = sample()
        nxt = r["revisions"][1]
        nxt["changes"][0]["regions_mm"] = [[0, 0, 0, 1, 1, 1]]
        nxt["changes"].append(dict(id="locator", kinds=["geometry"]))
        result = modelcheck.build(r)
        self.assertIn("B/OUTSIDE_CHANGE_REGION:fixture", result["failures"])
        self.assertIn("B/CHANGE_SET:locator", result["failures"])

    def test_bounded_plane_and_finite_engagement(self):
        r = sample()
        r["revisions"][0]["checks"][2]["point_mm"] = [-10, -5, 0]
        r["parts"]["pin"]["solid"]["features"][0]["height"] = 5
        r["revisions"][1]["checks"][3]["role"] = "shaft"
        fail = modelcheck.build(r)["failures"]
        self.assertIn("A/INTERFACE:base", fail)
        self.assertIn("A/INTERFACE:location", fail)
        self.assertIn("B/INTERFACE:port", fail)

    def test_axis_tolerance_and_overlapping_fit(self):
        r = sample()
        for rev, shift in zip(r["revisions"], (.02, .2)):
            p = [-10+shift, -5, -2]
            rev["instances"][1]["xyz_mm"] = p
            rev["assembly"]["compose"][0]["xyz_mm"] = p
        out = modelcheck.build(r)
        self.assertIn("A/INTERFACE:location", out["failures"])
        self.assertNotIn("A/STATIC_OVERLAP", out["failures"])
        self.assertIn("B/STATIC_OVERLAP", out["failures"])
        self.assertIn("B/INTERFACE:gap", out["failures"])

    def test_prior_failure_survives_budget_exhaustion(self):
        r = pins(0, 10)
        r["revisions"][0]["assembly"]["compose"][0]["xyz_mm"] = [1, 0, 0]
        r["budget"] = {"booleans": 0}
        out = modelcheck.build(r)
        self.assertEqual(out["status"], "FAIL")
        self.assertIn("one/NO_BIJECTION", out["failures"])
        self.assertIn("one/BUDGET_BOOLEANS", out["pending"])

    def test_exhausted_work(self):
        for name in ("booleans", "faces", "candidates", "distances", "clearance_pairs"):
            r = pins(0, 5)
            r["revisions"][0]["checks"] = [dict(id="gap", a="s0", b="s1", type="clearance", range_mm=[1, 1])]
            r["budget"] = {name: 0}
            out = modelcheck.build(r)
            self.assertEqual(out["status"], "UNVERIFIED")
            self.assertEqual(out["work"][name], 0)

    def test_external_pin_and_self_contained_replay(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            modelcheck.build(pins(0), out=root/"raw")
            src = root/"raw"/"r001.step"
            path = root/"arbitrary name.STP"
            src.rename(path)
            data = path.read_bytes()
            sha = sha256(data).hexdigest()
            scan = modelcheck.measure(path, expect_sha256=sha)
            self.assertEqual(scan["body_count"], 1)
            self.assertEqual(scan["bodies"][0]["topology"]["euler"], 2)
            self.assertAlmostEqual(scan["volume_mm3"], 20*pi)
            req = pins(0)
            ref = dict(step=path.name, sha256=sha)
            req["parts"]["pin"] = ref
            req["revisions"][0]["assembly"] = ref
            dest = root/"review"
            audit = modelcheck.build(req, base_dir=root, out=dest)
            path.write_bytes(data+b" ")
            with self.assertRaises(ValueError):
                modelcheck.measure(path, expect_sha256=sha)
            with self.assertRaises(ValueError):
                modelcheck.build(req, base_dir=root)
            pin = audit["manifest_sha256"]
            self.assertTrue(modelcheck.verify(dest, expect_sha256=pin)["verified"])
            copy = dest/("source-"+sha+".step")
            copy.write_bytes(data+b" ")
            with self.assertRaises(ValueError):
                modelcheck.verify(dest, expect_sha256=pin)

    def test_corrupt_step_cli(self):
        with TemporaryDirectory() as temp:
            file = Path(temp)/"broken.stp"
            file.write_bytes(b"ISO-10303-21;\nBAD;\nEND-ISO-10303-21;\n")
            run = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "modelcheck", "measure", str(file)],
                                 cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=60)
            self.assertEqual(run.returncode, 2)
            self.assertEqual(json.loads(run.stdout)["status"], "ERROR")

    def test_bundle_tamper_and_failed_replay(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)/"bundle"
            r = pins(0)
            r["revisions"][0]["mass_kg"] = 12
            result = modelcheck.build(r, out=folder)
            pin = result["manifest_sha256"]
            self.assertEqual(modelcheck.verify(folder, expect_sha256=pin)["status"], "FAIL")
            with self.assertRaises(ValueError):
                modelcheck.build(r, out=folder)
            with self.assertRaises(ValueError):
                modelcheck.verify(folder, expect_sha256="0"*64)
            for name in ("unknown", "result.json", "r001.step", "input.json"):
                target = folder/name
                old = target.read_bytes() if target.exists() else None
                target.write_bytes(b"{}\n")
                with self.assertRaises(ValueError):
                    modelcheck.verify(folder, expect_sha256=pin)
                if old is not None:
                    target.write_bytes(old)
                else:
                    target.unlink()
            (folder/"instances.csv").unlink()
            with self.assertRaises(ValueError):
                modelcheck.verify(folder, expect_sha256=pin)


@unittest.skipUnless(find_spec("OCP"), "requires cadquery-ocp-novtk 8")
class ModelcheckMembers(unittest.TestCase):
    """Conservation of material per member and exact distances between solids."""

    def setUp(self):
        from mechrunbook.modelcheck import geometry
        self.g = geometry
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def box(self, x, y, z, l, w, h):
        k = self.g.k
        return k.BRepPrimAPI_MakeBox(k.gp_Pnt(x, y, z), l, w, h).Shape()

    def part(self, name, bodies):
        data = self.g.export(bodies)
        step = name+".stp"
        (self.root/step).write_bytes(data)
        return dict(step=step, sha256=sha256(data).hexdigest())

    def partition(self, bounds, regions=None, *, reverse=False, budget=None):
        request = dict(schema=1, materials=dict(M=2700), parts={}, revisions=[])
        if budget is not None:
            request["budget"] = budget
        ends = ([0, 4, 16], bounds)
        if reverse:
            ends = ends[::-1]
        for i, cuts in enumerate(ends):
            bodies = [self.box(x, 0, 0, y-x, 3, 2) for x, y in zip(cuts, cuts[1:])]
            name = "item"+str(i)
            request["parts"][name] = self.part(name, bodies[::-1] if i else bodies)
            pose = dict(part=name, xyz_mm=[7, 11, 13], rotation=[[0, -1, 0], [1, 0, 0], [0, 0, 1]])
            request["revisions"].append(dict(id="v"+str(i), assembly=dict(compose=[pose]),
                                              instances=[dict(pose, id="unit", material="M")]))
        if regions:
            request["revisions"][1]["changes"] = [dict(id="unit", kinds=["geometry"],
                                                        regions_mm=[[x, -1, -1, y, 4, 3] for x, y in regions])]
        result = modelcheck.build(request, base_dir=self.root)
        return result, result["revisions"][1]["changes"][0]

    def test_partition_shift_with_allowed_tip_in_both_directions(self):
        for direction in (False, True):
            r, item = self.partition([0, 7, 18], [(15, 19)], reverse=direction)
            self.assertEqual(r["status"], "FAIL")
            self.assertIn("v1/OUTSIDE_CHANGE_REGION:unit", r["failures"])
            self.assertTrue(item["partition_changed"])
            self.assertAlmostEqual(item["removed_mm3" if direction else "added_mm3"], 12)
            self.assertAlmostEqual(item["outside_mm3"], 18)
            self.assertAlmostEqual(item["outside_stock_mm3"], 0)
            self.assertAlmostEqual(item["outside_transfer_lower_bound_mm3"], 18)

    def test_body_order_and_allowed_edits(self):
        r, item = self.partition([0, 4, 16])
        self.assertEqual(r["status"], "OK")
        self.assertFalse(item["partition_changed"])
        self.assertEqual(item["observed"], [])
        r, item = self.partition([0, 4, 18], [(15, 19)])
        self.assertEqual(r["status"], "OK")
        self.assertFalse(item["partition_changed"])
        r, item = self.partition([0, 7, 18], [(4, 6), (5, 7), (15, 19)])
        self.assertEqual(r["status"], "OK")
        self.assertTrue(item["partition_changed"])
        self.assertAlmostEqual(item["outside_mm3"], 0)

    def test_unmasked_fraction_of_partition(self):
        r, item = self.partition([0, 7, 18], [(5, 6), (15, 19)])
        self.assertEqual(r["status"], "FAIL")
        self.assertAlmostEqual(item["outside_transfer_lower_bound_mm3"], 12)
        r, item = self.partition([0, 7, 16], [(15, 19)])
        self.assertAlmostEqual(item["outside_mm3"], 18)
        self.assertEqual(r["status"], "FAIL")
        r, item = self.partition([0, 7, 16], [(4, 7)])
        self.assertTrue(item["partition_changed"])
        self.assertEqual(r["status"], "OK")

    def test_new_subdivision_and_intact_fragments(self):
        r, item = self.partition([0, 4, 9, 18], [(15, 19)])
        self.assertEqual(r["status"], "FAIL")
        self.assertGreater(item["outside_transfer_lower_bound_mm3"], 0)
        # A mid-span allowed window divides the retained portion of the same
        # member into two disconnected pieces. They still have one owner.
        r, item = self.partition([0, 4, 18], [(8, 9), (15, 19)])
        self.assertEqual(r["status"], "OK")
        self.assertFalse(item["partition_changed"])

    def test_budget_prevents_partition_claim(self):
        r, item = self.partition([0, 7, 18], [(15, 19)], budget={"candidates": 4})
        self.assertEqual(r["status"], "UNVERIFIED")
        self.assertIn("v1/BUDGET_CANDIDATES", r["pending"])
        self.assertIsNone(item["partition_changed"])

    def measure_pair(self, left, right, limits, *, mode="listed", budget=None):
        parts = dict(a=self.part("a", left), b=self.part("b", right))
        checks = [dict(id="gap"+i, type="clearance", a=i, b=j, range_mm=limits)
                  for i, j in (("a", "b"), ("b", "a"))]
        observed = self.part("assembly", [*reversed(right), *reversed(left)])
        rev = dict(id="set", assembly=observed, interference=mode, checks=checks,
                   instances=[dict(id=i, part=i, material="M") for i in "ab"])
        request = dict(schema=1, materials=dict(M=2700), parts=parts, revisions=[rev])
        if budget:
            request["budget"] = budget
        result = modelcheck.build(request, base_dir=self.root)
        return result, result["revisions"][0]["checks"]

    def test_compound_containment_surfaces_are_separated(self):
        outer, inner = self.box(0, 0, 0, 12, 12, 12), self.box(4, 4, 4, 3, 3, 3)
        far = self.box(25, 0, 0, 2, 2, 2)
        for mode in ("listed", "all"):
            for left, right in (([outer, far], [inner]), ([outer], [inner, far])):
                r, checks = self.measure_pair(left, right, [3, 5], mode=mode)
                self.assertEqual(r["status"], "FAIL")
                self.assertEqual("set/STATIC_OVERLAP" in r["failures"], mode == "all")
                for test in checks:
                    self.assertEqual(test["status"], "FAIL")
                    self.assertAlmostEqual(test["overlap_mm3"], 27)
                    self.assertEqual(test["distance_mm"], 0)
                    self.assertTrue(test["overlap_complete"])

    def test_two_contained_pairs_and_one_remote_pair(self):
        a = [self.box(x, 0, 0, 8, 8, 8) for x in (0, 20)]
        b = [self.box(x, 2, 2, 2, 2, 2) for x in (2, 22, 40)]
        r, checks = self.measure_pair(a, b, [0, 0])
        self.assertEqual(r["status"], "FAIL")
        for test in checks:
            self.assertAlmostEqual(test["overlap_mm3"], 16)
            self.assertEqual(len(test["overlap_pairs"]), 2)
            self.assertEqual(test["distance_mm"], 0)
        r, checks = self.measure_pair(a, b, [0, 0], budget={"booleans": 11})
        self.assertEqual(r["status"], "FAIL")
        self.assertIn("set/BUDGET_BOOLEANS", r["pending"])
        self.assertEqual(checks[0]["status"], "FAIL")
        self.assertFalse(checks[0]["overlap_complete"])
        self.assertAlmostEqual(checks[0]["overlap_mm3"], 8)

    def test_hollow_body_positive_clearance(self):
        k = self.g.k
        ring = k.BRepAlgoAPI_Cut(k.BRepPrimAPI_MakeCylinder(6, 8).Shape(),
                                 k.BRepPrimAPI_MakeCylinder(4, 8).Shape()).Shape()
        shaft = k.BRepPrimAPI_MakeCylinder(3, 8).Shape()
        r, checks = self.measure_pair([ring, self.box(30, 0, 0, 2, 2, 2)], [shaft], [1, 1])
        self.assertEqual(r["status"], "OK")
        for test in checks:
            self.assertAlmostEqual(test["distance_mm"], 1)
            self.assertEqual(test["overlap_mm3"], 0)

    def test_nearest_later_pair_and_face_touch(self):
        for separation in (0, .75):
            a = [self.box(x, 0, 0, 5, 4, 3) for x in (0, 28)]
            b = [self.box(x, 0, 0, 3, 2, 1) for x in (11, 33+separation)]
            r, checks = self.measure_pair(a, b, [separation, separation])
            self.assertEqual(r["status"], "OK")
            for test in checks:
                self.assertAlmostEqual(test["distance_mm"], separation)
                self.assertEqual(test["overlap_mm3"], 0)
