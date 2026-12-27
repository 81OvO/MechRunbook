"""Offline sketch examples, independent derivatives, edit histories and package replay."""
import argparse
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import cos, pi, radians, sin
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import api, sketchsolve
from mechrunbook.sketchsolve import cli
from mechrunbook.sketchsolve.constraints import DIMENSIONS, SIGNATURES, Equations, constraints, variables

HERE = Path(__file__).resolve().parents[1]/"examples"/"sketchsolve"


def example(name="flange"):
    return json.loads((HERE/(name+".json")).read_bytes())


def one(request):
    return sketchsolve.solve(request)["revisions"][0]


class Discovery(unittest.TestCase):
    def test_tools(self):
        self.assertIn("sketchsolve", api.tools()["tools"])
        tools = sketchsolve.tools()
        self.assertEqual(tools["status"], "OK")
        self.assertEqual(tools["native_status"], "NOT_RUN")
        self.assertEqual(tools["constraints"]["left_tangent"], "PPC")
        for field in ("guide", "example", "counterexample"):
            self.assertTrue((HERE.parents[1]/tools[field]).is_file())

    def test_parser_pin_required(self):
        parser = argparse.ArgumentParser()
        cli.register(parser.add_subparsers(dest="tool"))
        self.assertEqual(cli.dispatch(parser.parse_args(["sketchsolve", "tools"])), sketchsolve.tools())
        args = parser.parse_args(["sketchsolve", "verify", "package", "--expect-sha256", "1"*64])
        self.assertEqual(args.expect_sha256, "1"*64)


@unittest.skipUnless(find_spec("numpy"), "NumPy required")
class SketchSolve(unittest.TestCase):
    def test_known_intersections_and_seed_branch(self):
        for sign in (1, -1):
            request = example("link")
            request["points"]["P"] = [2, sign*3]
            request["revisions"] = [dict(id="wider", set=dict(span=8))]
            base, wide = sketchsolve.solve(request)["revisions"]
            self.assertEqual(base["diagnosis"], "FULLY_CONSTRAINED")
            self.assertEqual((base["rank"], base["dof"]), (6, 0))
            self.assertEqual((base["coordinates_mm"]["x_P"], base["coordinates_mm"]["y_P"]), (3, sign*4))
            self.assertEqual((wide["coordinates_mm"]["x_P"], wide["coordinates_mm"]["y_P"]), (4, sign*3))
            self.assertEqual(wide["seed_from"], "base")
            self.assertEqual(wide["previous_sha256"], base["revision_sha256"])
            self.assertEqual(wide["changed_dimensions"], ["bx"])
            request["checks"] = [dict(id="upper", value="y_P-y_A", min=2)]
            self.assertEqual(one(request)["status"], "SOLVED" if sign > 0 else "FAIL")

    def test_tangency_with_inexact_seeds(self):
        request = example("singular")
        for xy in ([5, 0], [5, 2], [4, 3], [4, -3], [5, .0001], [5, -8]):
            with self.subTest(xy=xy):
                request["points"]["P"] = xy
                row = one(request)
                self.assertEqual((row["diagnosis"], row["status"]), ("SINGULAR", "UNVERIFIED"))
                self.assertEqual((row["rank"], row["probe_rank"], row["dof"]), (5, 6, 1))
                self.assertNotIn("UNDERCONSTRAINED", row["issues"])

    def test_near_singularity(self):
        request = example("link")
        request["parameters"]["span"] = 9.999999999
        row = one(request)
        self.assertEqual(row["rank"], 6)
        self.assertTrue(row["ill_conditioned"])
        self.assertEqual(row["status"], "UNVERIFIED")

    def test_free_arcs(self):
        request = example("link")
        request["constraints"].pop()
        row = one(request)
        self.assertEqual((row["diagnosis"], row["rank"], row["dof"]), ("UNDERCONSTRAINED", 5, 1))
        self.assertIn("x_P", row["mobile_coordinates"])
        request["constraints"] = []
        self.assertEqual(one(request)["dof"], 6)

    def test_redundancy_with_and_without_mobility(self):
        request = example("link")
        request["constraints"].append(dict(id="again", kind="x", refs=["A"], value=0))
        row = one(request)
        self.assertEqual(row["diagnosis"], "REDUNDANT")
        self.assertEqual(row["dependent_constraints"], ["again", "ax"])
        self.assertEqual(len(row["independent_rows"]), 6)
        self.assertEqual(row["dependent_rows"], [6])
        request["constraints"].pop(5)
        row = one(request)
        self.assertEqual(set(row["issues"]), {"UNDERCONSTRAINED", "REDUNDANT"})
        self.assertEqual((row["rank"], row["dof"], row["linear_dependencies"]), (5, 1, 1))

    def test_affine_inconsistency(self):
        row = one(example("conflict"))
        self.assertEqual((row["diagnosis"], row["status"]), ("CONFLICT", "FAIL"))
        proof = row["conflict"]
        self.assertEqual(proof["reason"], "AFFINE_INCONSISTENCY")
        self.assertGreater(abs(proof["offset_mm"]), proof["bound_mm"])
        self.assertTrue(row["violated_constraints"])

    def test_impossible_distance(self):
        request = example("link")
        request["parameters"]["span"] = 11
        row = one(request)
        self.assertEqual(row["diagnosis"], "CONFLICT")
        self.assertEqual(row["conflict"]["reason"], "DISTANCE_INEQUALITY")
        self.assertEqual(set(row["conflict"]["path"]), {"left", "right"})
        request["constraints"].append(dict(id="AB", kind="distance", refs=["A", "B"], value=10))
        row = one(request)
        self.assertEqual(row["conflict"]["reason"], "AFFINE_FIXED_DISTANCE")
        self.assertAlmostEqual(row["conflict"]["length_mm"], 11)
        self.assertEqual(row["conflict"]["required_mm"], 10)

    def test_no_unproven_conflict(self):
        request = example("link")
        request["constraints"] = request["constraints"][:4] + [
            dict(id="angle", kind="heading_deg", refs=["A", "B"], value=75)]
        del request["parameters"]["arm"], request["points"]["P"]
        row = one(request)
        self.assertEqual((row["diagnosis"], row["status"]), ("NO_CONVERGENCE", "UNVERIFIED"))
        self.assertIsNone(row["conflict"])

    def test_size_edit_propagates(self):
        request = example()
        original = deepcopy(request)
        base, large = sketchsolve.solve(request)["revisions"]
        self.assertEqual(request, original)
        for row, n, pcd, diameter in ((base, 4, 68, 6.6), (large, 6, 84, 9)):
            self.assertEqual((row["rank"], row["unknowns"], row["operation_count"]), (8, 8, 2+2*n))
            self.assertEqual(row["bindings"]["throughDia"], diameter)
            self.assertEqual(row["bindings"]["count"], n)
            self.assertAlmostEqual(row["bindings"]["px"], pcd/2*cos(radians(15)))
            self.assertAlmostEqual(row["bindings"]["py"], pcd/2*sin(radians(15)))
        self.assertEqual(large["dependencies"]["parameters"]["pcd"], ["head", "shaft"])
        self.assertEqual(large["dependencies"]["constraints"]["pitch"], ["pcd"])
        self.assertEqual(large["dependencies"]["bindings"]["throughDia"], ["r_Hole"])
        self.assertIn("fixing", large["changed_features"])
        self.assertNotIn("phase", large["changed_parameters"])

    def test_only_one_input_modified(self):
        for edit, changes in ((dict(set=dict(n=7)), ["fixing"]),
                              (dict(set=dict(phase=-40)), ["fixing"]),
                              (dict(select=dict(size="M8")), ["blank", "fixing", "through"])):
            request = example()
            request["revisions"] = [dict(id="edit", **edit)]
            row = sketchsolve.solve(request)["revisions"][1]
            self.assertEqual(row["changed_features"], changes)
            self.assertEqual(row["compared_with"], "base")

    def test_custom_lines_and_tangent(self):
        request = dict(schema="sketchsolve/1", id="Rail", units="mm",
                       points=dict(A=[0, 0], B=[9, 0], C=[2, 2], D=[1, 8], P=[2, 7]),
                       circles=dict(K=dict(center="C", radius=2)), constraints=[
                           dict(id="x", kind="x", refs=["A"], value=0),
                           dict(id="y", kind="y", refs=["A"], value=0),
                           dict(id="rail", kind="distance", refs=["A", "B"], value=10),
                           dict(id="datum", kind="horizontal", refs=["A", "B"]),
                           dict(id="rise", kind="dy", refs=["A", "D"], value=6),
                           dict(id="upright", kind="perpendicular", refs=["A", "B", "A", "D"]),
                           dict(id="height", kind="radius", refs=["K"], value=3),
                           dict(id="left", kind="left_tangent", refs=["A", "B", "K"]),
                           dict(id="right", kind="left_tangent", refs=["D", "A", "K"]),
                           dict(id="align", kind="vertical", refs=["C", "P"]),
                           dict(id="touch", kind="on_circle", refs=["P", "K"])])
        row = one(request)
        self.assertEqual((row["status"], row["rank"]), ("SOLVED", 11))
        v = row["coordinates_mm"]
        self.assertEqual([v[k] for k in ("x_C", "y_C", "x_P", "y_P")], [3, 3, 3, 6])
        self.assertAlmostEqual(v["x_D"], 0)

    def test_analytic_derivatives(self):
        import numpy as np
        request = dict(points=dict(A=[1, 2], B=[5, 3], C=[2, 8], D=[6, 10]),
                       circles=dict(K=dict(center="C", radius=2), J=dict(center="D", radius=3)))
        refs = {"P": ["A"], "PP": ["A", "B"], "C": ["K"], "CC": ["K", "J"],
                "PPPP": ["A", "B", "C", "D"], "PPP": ["C", "A", "B"],
                "PPC": ["A", "B", "K"], "PC": ["B", "K"]}
        request["constraints"] = [
            dict(id=kind, kind=kind, refs=refs[sig], **({"value": 1} if kind in DIMENSIONS else {}))
            for kind, sig in SIGNATURES.items()]
        values = variables(request)
        eq = Equations(np, values, request["circles"], constraints(request, {})[0])
        x = np.array(list(values.values()))
        step = 1e-5
        approx = np.column_stack([(eq(x+e)[0]-eq(x-e)[0])/(2*step)
                                  for e in np.eye(len(x))*step])
        np.testing.assert_allclose(eq(x)[1], approx, rtol=1e-7, atol=1e-9)

    def test_invalid_edits(self):
        for edit in (dict(id="base", set=dict(n=7)), dict(id="bad", set=dict(n=4)),
                     dict(id="bad", set=dict(pcd=60)), dict(id="bad", select=dict(size="M7")),
                     dict(id="bad", set=dict(n=5.5)), dict(id="bad", set=dict(pilot=7)),
                     dict(id="../bad", set=dict(n=6)), dict(id="bad", set=dict(n=True))):
            with self.subTest(edit=edit):
                request = example()
                request["revisions"] = [edit]
                with self.assertRaises(ValueError):
                    sketchsolve.solve(request)

    def test_invalid_sources(self):
        for edit in (dict(units="m"), dict(schema=1), dict(unexpected=2),
                     dict(points=dict(O=[0, 1], P=[True, 0])),
                     dict(parameters=dict(a="b", b="a")), dict(parameters=dict(x_O=2)),
                     dict(constraints=[dict(id="M", kind="x", refs=["missing"], value=3)])):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                sketchsolve.solve({**example(), **edit})
        request = example()
        request["families"]["size"]["rows"]["M8"]["new"] = 42
        with self.assertRaisesRegex(ValueError, "columns"):
            sketchsolve.solve(request)

    def test_dead_or_unconnected_bindings(self):
        request = example()
        request["parameters"]["unused"] = 5
        with self.assertRaisesRegex(ValueError, "unused"):
            sketchsolve.solve(request)
        request = example()
        request["tree"]["bindings"] = {"constant": 1}
        with self.assertRaisesRegex(ValueError, "consume solved"):
            sketchsolve.solve(request)

    def test_blocked_replay_and_integrity(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)/"diagnostic"
            report = sketchsolve.build(example("conflict"), out=out)
            pin = report["manifest_sha256"]
            self.assertEqual(report["models"], {})
            self.assertEqual(sketchsolve.verify(out, expect_sha256=pin)["status"], "FAIL")
            with self.assertRaises(FileExistsError):
                sketchsolve.build(example("conflict"), out=out)
            with self.assertRaises(ValueError):
                sketchsolve.verify(out, expect_sha256="0"*64)
            (out/"extra").mkdir()
            with self.assertRaises(ValueError):
                sketchsolve.verify(out, expect_sha256=pin)
            (out/"extra").rmdir()
            altered = example("conflict")
            altered["id"] = "Other"
            (out/"input.json").write_text(json.dumps(altered), encoding="utf-8")
            with self.assertRaises(ValueError):
                sketchsolve.verify(out, expect_sha256=pin)


@unittest.skipUnless(find_spec("numpy") and find_spec("OCP"), "NumPy and OCCT required")
class Rebuild(unittest.TestCase):
    def test_counterbored_material_and_child_replay(self):
        from mechrunbook.featuretree import verify
        with TemporaryDirectory() as tmp:
            out = Path(tmp)/"flange"
            result = sketchsolve.build(example(), out=out)
            self.assertEqual(result["status"], "BUILT")
            self.assertEqual(sketchsolve.verify(out, expect_sha256=result["manifest_sha256"])["status"], "OK")
            for key, od, bore, n, t, d, head, h in (("base", 93, 24, 4, 12.5, 6.6, 11, 6.5),
                                                    ("large", 113, 32, 6, 14.5, 9, 15, 8.5)):
                model = result["models"][key]
                volume = pi/4*((od**2-bore**2)*t-n*((t-h)*d**2+h*head**2))
                self.assertAlmostEqual(model["geometry"]["volume_mm3"], volume, places=6)
                self.assertAlmostEqual(model["readback"]["intersection_mm3"], volume, places=6)
                self.assertEqual(model["native_status"], "NOT_RUN")
                folder = out/model["directory"]
                child = verify(folder, expect_sha256=model["manifest_sha256"])
                self.assertEqual(child["status"], "OK")
                self.assertEqual(len(child["operations"]), 2+2*n)
                self.assertEqual(sha256((folder/"FeatureTree.cs").read_bytes()).hexdigest(),
                                 model["native_sha256"])

    def test_failed_edit_repair_keeps_original(self):
        design = example()
        design["revisions"] = [dict(id="tooClose", set=dict(n=24)), *design["revisions"]]
        with TemporaryDirectory() as tmp:
            out = Path(tmp)/"repair"
            result = sketchsolve.build(design, out=out)
            self.assertEqual(result["status"], "FAIL")
            self.assertEqual(result["blocking_revisions"], ["tooClose"])
            self.assertEqual(result["revisions"][-1]["seed_from"], "tooClose")
            self.assertEqual(result["revisions"][-1]["compared_with"], "base")
            self.assertEqual(list(result["models"]), ["base", "large"])
            self.assertFalse((out/"r01").exists())
            self.assertTrue((out/"r02"/"model.step").is_file())
            replay = sketchsolve.verify(out, expect_sha256=result["manifest_sha256"])
            self.assertTrue(replay["verified"])
            self.assertEqual(replay["status"], "FAIL")

    def test_uncertified_singular_revision_never_builds(self):
        request = example("singular")
        request["tree"] = dict(bindings={"R": "x_P"}, features=[
            dict(id="plate", op="add", plane="XY", forward=4,
                 profile=dict(kind="circle", center=[0, 0], radius="R"))])
        with TemporaryDirectory() as tmp:
            result = sketchsolve.build(request, out=Path(tmp)/"singular")
            self.assertEqual(result["status"], "UNVERIFIED")
            self.assertEqual(result["models"], {})

    def test_reject_changed_old_extra_missing_and_rehashed_evidence(self):
        design = example()
        design.pop("revisions")
        # Keep the model small as each verification re-solves and re-exports it.
        design["tree"] = dict(bindings={"R": "r_Rim", "t": "thickness", "xo": "x_O", "yo": "y_O"},
                              features=[design["tree"]["features"][0]])
        design["tree"]["features"][0]["profile"]["center"] = ["xo", "yo"]
        with TemporaryDirectory() as tmp:
            out = Path(tmp)/"fresh"
            pin = sketchsolve.build(design, out=out)["manifest_sha256"]
            for name in ("result.json", "r00/model.step", "r00/FeatureTree.cs", "r00/request.json"):
                path = out/name
                saved = path.read_bytes()
                path.write_bytes(saved+b" ")
                with self.subTest(name=name), self.assertRaises(ValueError):
                    sketchsolve.verify(out, expect_sha256=pin)
                path.write_bytes(saved)
            extra = out/"r00"/"old.step"
            extra.write_bytes(b"stale")
            with self.assertRaises(ValueError):
                sketchsolve.verify(out, expect_sha256=pin)
            extra.unlink()
            child = out/"r00"/"manifest.json"
            saved = child.read_bytes()
            child.unlink()
            with self.assertRaises(ValueError):
                sketchsolve.verify(out, expect_sha256=pin)
            child.write_bytes(saved)
            # A freshly hashed manifest cannot attest to an invented result.
            report = json.loads((out/"result.json").read_bytes())
            report["revisions"][0]["rank"] = 0
            (out/"result.json").write_text(json.dumps(report), encoding="utf-8")
            ledger = json.loads((out/"manifest.json").read_bytes())
            ledger["files"]["result.json"] = sha256((out/"result.json").read_bytes()).hexdigest()
            (out/"manifest.json").write_text(json.dumps(ledger), encoding="utf-8")
            forged = sha256((out/"manifest.json").read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                sketchsolve.verify(out, expect_sha256=forged)
