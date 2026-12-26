"""Exercise standalone parity, physical bindings, failures and pinned replay."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import articulation, design, machine, reopen, structural, sweep
from mechrunbook.machine.expressions import resolve
from mechrunbook.machine.graph import digest


ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT/"examples/machine"
INPUT = CASES/"integrated.json"
DESIGN = CASES/"integrated-design.json"
REVIEWS = dict(pivot=articulation, open=reopen, strength=structural, route=sweep)


def read(path):
    return json.loads(Path(path).read_bytes())


def cli(*args, code=0):
    process = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", *args],
                             cwd=ROOT, capture_output=True, timeout=90)
    if process.returncode != code:
        raise AssertionError((process.returncode, process.stdout[:1500], process.stderr[:1500]))
    return json.loads(process.stdout)


class Scratch(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.a, self.b, self.c = (Path(temp.name)/name for name in "abc")


class Boundary(Scratch):
    def test_direct_requests_preserve_all_raw_results_and_block_consumers(self):
        graph = dict(schema=1, mode="engineering", nodes={}, requirements={}, inputs={},
                     checks=dict(simple=dict(actual=1, cmp=">", limit=0, unit="1")))
        for name, sample in zip(REVIEWS, ("indexer", "fixture", "press", "transfer")):
            group = REVIEWS[name].__name__.split(".")[-1]
            graph["nodes"][name] = dict(op="sweep_review" if name == "route" else group,
                                        args=read(ROOT/"examples"/group/(sample+".json")))
        graph["nodes"]["dependent"] = dict(op="calc", args=dict(t="$pivot.trials"))
        result = machine.run(graph, out=self.a)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["nodes"]["dependent"]["status"], "BLOCKED")
        for name, tool in REVIEWS.items():
            self.assertEqual(result["nodes"][name], tool.review(graph["nodes"][name]["args"]))
            self.assertEqual(result["reviews"][name]["gaps"], ["missing_binding"])
        self.assertTrue(machine.verify(self.a, expect_sha256=result["manifest_sha256"])["verified"])
        graph["nodes"]["route"]["args"] = read(ROOT/"examples/sweep/collision.json")
        result = machine.run(graph)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["nodes"]["route"]["witness"]["reason"], "intersection")

    def test_host_error_does_not_erase_functional_failure(self):
        data = read(ROOT/"examples/reopen/stale.json")
        data["runs"][0]["host"]["exit"] = 1
        graph = dict(schema=1, mode="course", nodes=dict(test=dict(op="reopen", args=data)),
                     requirements={}, inputs={}, checks=dict(simple=dict(actual=1, cmp=">", limit=0, unit="1")))
        result = machine.run(graph, out=self.a)
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["host_status"], "ERROR")
        self.assertEqual(result["reviews"]["test"]["functional_status"], "FAIL")
        self.assertTrue(cli("machine", "verify", self.a, code=2)["verified"])

    def test_modes_and_legacy_sweep(self):
        tools = cli("machine", "tools")
        self.assertTrue({"sweep", "sweep_review", "reopen", "articulation", "structural", "model"}
                        <= set(tools["operations"]))
        self.assertTrue((ROOT/tools["integrated_guide"]).is_file())
        self.assertIn("path", cli("design", "tools")["continuous_reviews"])
        graph = dict(schema=1, mode="engineering", nodes=dict(planar=dict(
            op="sweep", args=read(ROOT/"examples/verification/crossing.json"))),
            requirements={}, inputs={}, checks=dict(simple=dict(actual=1, cmp=">", limit=0, unit="1")))
        self.assertNotIn("reviews", machine.run(graph))
        graph["nodes"]["planar"]["args"] = read(ROOT/"examples/sweep/collision.json")
        with self.assertRaises(ValueError):
            machine.run(graph)

    def test_beam_verification_accepts_independent_manifest_pin(self):
        result = cli("fea", "solve", ROOT/"examples/fea/cantilever.json", "--out", self.a)
        pin = sha256((self.a/"manifest.json").read_bytes()).hexdigest()
        self.assertEqual(result["manifest_sha256"], pin)
        self.assertTrue(cli("fea", "verify", self.a, "--expect-sha256", pin.upper())["verified"])
        self.assertEqual(cli("fea", "verify", self.a, "--expect-sha256", "0"*64, code=2)["status"], "ERROR")


@unittest.skipUnless(find_spec("OCP"), "optional OCP geometry kernel")
class Integrated(Scratch):
    def setUp(self):
        super().setUp()
        self.graph, self.request = read(INPUT), read(DESIGN)
        self.assertEqual(self.graph, self.request["calculation"])

    def test_missing_binding_parent_preserves_standalone_failure(self):
        graph = self.graph
        graph["inputs"]["stop_z_mm"] = 42
        graph["nodes"]["aux"] = {"op": "calc", "args": {"n": "$inputs.aux_value"}}
        graph["integration"]["reviews"]["route"]["expect"]["budget"] = "$aux.n"
        first = machine.run(graph)
        self.assertEqual(first["reviews"]["route"]["binding_status"], "UNVERIFIED")
        self.assertEqual(first["reviews"]["route"]["raw_status"], "FAIL")
        self.assertEqual(first["status"], "FAIL")
        del graph["inputs"]["arm_mm"]
        graph["inputs"]["open"]["runs"][0]["host"]["exit"] = 77
        graph["inputs"]["pivot"]["stages"][0]["fixed"]["Yoke"] = True
        changed = machine.run(graph)
        self.assertEqual(changed["reviews"]["pivot"]["raw_status"], "FAIL")
        self.assertEqual((changed["host_status"], changed["status"]), ("ERROR", "ERROR"))

    def test_sweep_cannot_override_assembly_clearance_or_permit_contact(self):
        graph = self.request["calculation"]
        graph["inputs"]["stop_z_mm"] = 58.5
        self.request["assembly"]["clearance_mm"] = .8
        result = design.run(self.request)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["path_links"]["route"]["reason"], "review_clearance_too_small")
        self.request["assembly"]["drives"]["arm"] = [0, 90, 180]
        self.assertEqual(design.run(self.request)["status"], "FAIL")
        self.request["assembly"]["drives"]["arm"] = [0, 180]
        self.request["assembly"]["clearance_mm"] = .1
        graph["inputs"]["stop_z_mm"] = 58.01
        graph["nodes"]["route"]["args"].update(budget=30000, seats=[
            dict(pair=["post", "arm"], faces=["-z", "+z"], state="none")])
        result = design.run(self.request)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["path_links"]["route"]["reason"], "unapproved_contact")

    def test_mass_central_inertia_and_rotor_torque(self):
        result = machine.run(self.graph)
        ledger = result["nodes"]["plant"]
        self.assertEqual(result["status"], "PASS")
        self.assertAlmostEqual(ledger["mass_kg"], 4+.25+.6+.009375, places=12)
        bodies = [(4, [25, -15, -26], [100, 80, 64]), (.25, [65, -15, 42], [80, 20, 20]),
                  (.6, [121, -15, 42], [30, 32, 80]), (.009375, [25, 45, 86], [10, 10, 12])]
        center = [sum(m*p[i] for m, p, _ in bodies)/4.859375 for i in range(3)]
        for i in range(3):
            self.assertAlmostEqual(ledger["centroid_mm"][i], center[i], places=11)
            for j in range(3):
                if i == j:
                    value = sum(m*sum(d[k]**2/12+(p[k]-center[k])**2 for k in range(3) if k != i)
                                for m, p, d in bodies)
                else:
                    value = -sum(m*(p[i]-center[i])*(p[j]-center[j]) for m, p, _ in bodies)
                self.assertAlmostEqual(ledger["inertia_kg_m2"][i][j], value*1e-6, places=13)
        moment = .25*((.08**2+.02**2)/12+.04**2)+.6*(.03**2+.032**2)/12+3.6*.096**2
        self.assertAlmostEqual(result["nodes"]["drive"]["torque_Nm"], moment*8, places=12)

    def test_explicit_coordinates_units_and_unique_occurrences(self):
        raw = resolve(self.graph["nodes"]["plant"]["args"], dict(inputs=self.graph["inputs"]))
        for mutate in (lambda s: s["units"].update(angle="rad"), lambda s: s.update(frame="local"),
                       lambda s: s["nodes"][-1].update(id="ARM"),
                       lambda s: s["nodes"][0].update(basis=[[1,0,0],[0,1,0],[0,0,-1]])):
            data = deepcopy(raw)
            mutate(data)
            with self.assertRaises(ValueError):
                machine.model(data)
        raw.update(frame="local", world_pose=dict(xyz_mm=[10,0,0], basis=[[0,1,0],[-1,0,0],[0,0,1]]))
        raw["nodes"][1]["basis"] = raw["world_pose"]["basis"]
        arm = machine.model(raw)["instances"]["arm"]
        self.assertAlmostEqual(arm["centroid_mm"][1], 25)
        self.assertTrue(isclose(arm["inertia_kg_m2"][0][0], .25*(.08**2+.02**2)/12))

    def test_resolved_requests_replay_through_independent_cli(self):
        result = cli("machine", "run", INPUT, "--out", self.a)
        raw = read(self.a/"results.json")
        self.assertEqual(raw["status"], "PASS")
        for name, tool in REVIEWS.items():
            row = result["reviews"][name]
            self.assertEqual(row["binding_status"], "PASS")
            filename = self.a/"reviews"/("request_"+name+".json")
            solo = cli(tool.__name__.split(".")[-1], "review", filename, "--expect-sha256", row["request_sha256"])
            self.assertEqual(solo["status"], row["raw_status"])
            self.assertEqual(raw["nodes"][name], json.loads(json.dumps(tool.review(read(filename)))))
            self.assertEqual(row["result_sha256"], digest(raw["nodes"][name]))
        self.assertTrue(cli("machine", "verify", self.a, "--expect-sha256", result["manifest_sha256"])["verified"])
        (self.a/"reviews/request_route.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            machine.verify(self.a)

    def test_uncertainty_binding_and_true_failures_are_distinct(self):
        for mutate, expected in [
                (lambda g: g["inputs"].update(revision="B"), "UNVERIFIED"),
                (lambda g: g["inputs"].pop("open_binding"), "UNVERIFIED"),
                (lambda g: g["inputs"]["open"].update(runs=[]), "UNVERIFIED"),
                (lambda g: g["inputs"]["open"]["runs"][0]["host"].update(exit=12), "ERROR"),
                (lambda g: g["inputs"]["pivot"]["trials"].pop(), "UNVERIFIED"),
                (lambda g: g["inputs"]["pivot"]["stages"][0]["fixed"].update(Yoke=True), "FAIL"),
                (lambda g: g["nodes"]["route"]["args"].update(budget=1), "UNVERIFIED"),
                (lambda g: g["nodes"]["route"]["args"].update(bidirectional=False), "UNVERIFIED"),
                (lambda g: g["integration"]["reviews"]["strength"].update(require_all=True), "UNVERIFIED"),
                (lambda g: g["inputs"]["strength"]["plan"]["loads"].update(payload_kg=5), "UNVERIFIED"),
                (lambda g: g["inputs"].update(payload_kg=9), "FAIL")]:
            spec = deepcopy(self.graph)
            mutate(spec)
            outcome = machine.run(spec)
            self.assertEqual(outcome["status"], expected, outcome["issues"])
        del self.graph["integration"]["reviews"]["pivot"], self.graph["nodes"]["pivot"]
        result = machine.run(self.graph)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["integration"]["missing_operations"], ["articulation"])

    def test_wrong_pose_geometry_frame_and_partial_coverage(self):
        for mutate, gap in [
                (lambda g: g["integration"]["reviews"]["route"]["instances"].pop("post"), "instance_mismatch"),
                (lambda g: g["nodes"]["route"]["args"]["joints"][0].update(offset_mm=[24,-15,42]), "sweep.frame.arm"),
                (lambda g: g["nodes"]["route"]["args"]["bodies"][0].update(size_mm=[99,80,64]), "sweep.geometry.base"),
                (lambda g: g["nodes"]["route"]["args"]["bodies"][0].update(kind="envelope",
                      size_mm=[99,80,64]), "sweep.geometry.base"),
                (lambda g: g["integration"]["reviews"]["route"].update(scope=["self"]), "sweep.scope")]:
            spec = deepcopy(self.graph)
            mutate(spec)
            outcome = machine.run(spec)
            self.assertIn(gap, outcome["reviews"]["route"]["gaps"])
            self.assertNotEqual(outcome["status"], "PASS")
        self.graph["integration"]["reviews"]["open"]["peers"] = {"base.SLDPRT":"arm","rotor.SLDPRT":"base"}
        self.assertIn("reopen.pose.base.SLDPRT", machine.run(self.graph)["reviews"]["open"]["gaps"])

    def test_binding_is_additional_to_actual_geometry_mass_and_load_checks(self):
        self.graph["inputs"].update(arm_mm=24, payload_kg=4)
        model = machine.model(resolve(self.graph["nodes"]["plant"]["args"], dict(inputs=self.graph["inputs"])))
        pairs = self.graph["integration"]["reviews"]["strength"]["instances"]
        self.graph["inputs"]["strength_binding"] = machine.review_binding(
            "structural", self.graph["inputs"]["strength"], model, pairs, dict(payload_kg=4))
        row = machine.run(self.graph)["reviews"]["strength"]
        self.assertEqual(row["raw_status"], "PASS")
        self.assertEqual(row["status"], "UNVERIFIED")
        self.assertEqual(set(row["gaps"]), {"structural.mass.arm","structural.geometry.arm",
                                             "expected.plan.loads.payload_kg"})

    def test_review_errors_never_publish_or_disappear(self):
        self.graph["nodes"]["route"]["args"]["unknown"] = True
        with self.assertRaises(ValueError):
            machine.run(self.graph, out=self.a)
        self.assertFalse(self.a.exists())
        self.request["calculation"]["inputs"]["open"]["runs"][0]["host"]["exit"] = 1
        result = design.run(self.request, out=self.a)
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["reviews"]["open"]["functional_status"], "PASS")
        self.assertEqual(design.verify(self.a, expect_sha256=result["manifest_sha256"])["status"], "ERROR")

    def test_cli_design_revision_with_intermediate_collision(self):
        initial = cli("design", "run", DESIGN, "--out", self.a)
        self.assertEqual(initial["status"], "PASS")
        self.assertFalse(initial["assembly_continuous_check"])
        self.assertEqual(initial["path_links"]["route"]["status"], "PASS")
        self.request["calculation"] = read(CASES/"integrated-fail.json")
        self.b.write_text(json.dumps(self.request), encoding="utf-8")
        failed = cli("design", "run", self.b, "--out", self.c, "--previous", self.a, "--expect-sha256",
                     initial["manifest_sha256"], code=1)
        self.assertEqual(failed["assembly_status"], "PASS")
        self.assertEqual(failed["calculation_status"], "FAIL")
        self.assertEqual(failed["revision"]["recomputed"], ["plant", "route"])
        collision = read(self.c/"calculation/results.json")["nodes"]["route"]
        self.assertEqual(collision["witness"]["reason"], "intersection")
        self.assertTrue(0 < collision["witness"]["q_deg"][0] < 180)
        self.assertEqual(cli("design", "verify", self.c, "--expect-sha256",
                             failed["manifest_sha256"], code=1)["status"], "FAIL")
        self.assertTrue(machine.verify(self.c/"calculation")["verified"])

    def test_revision_impacts_and_history_replay(self):
        original = design.run(self.request, out=self.a)
        self.request["calculation"]["inputs"]["arm_mm"] = 24
        thick = design.run(self.request, previous=self.a, expect_sha256=original["manifest_sha256"], out=self.b)
        impact = thick["revision"]
        self.assertEqual(thick["status"], "UNVERIFIED")
        self.assertEqual(impact["reused"], ["index"])
        self.assertTrue(impact["bom_changed"] and impact["assembly_changed"])
        self.assertAlmostEqual(impact["delta_mass_kg"], .05)
        self.assertEqual([k for k, v in impact["parts"].items() if v["drawing_changed"]], ["Arm"])
        self.assertEqual([k for k, v in impact["parts"].items() if v["solid_changed"]], ["Arm"])
        self.request["calculation"]["inputs"]["payload_kg"] = 4
        loaded = design.run(self.request, previous=self.b, expect_sha256=thick["manifest_sha256"], out=self.c)
        self.assertFalse(loaded["revision"]["bom_changed"])
        self.assertEqual(set(loaded["revision"]["recomputed"]), {"rotor", "drive", "strength"})
        self.assertEqual(design.verify(self.c, expect_sha256=loaded["manifest_sha256"]), dict(loaded, verified=True))
        (self.c/"calculation/history.json").write_bytes(b"[]")
        with self.assertRaises(ValueError):
            design.verify(self.c)

    def test_uncovered_assembly_path_and_sheet_revision(self):
        self.request["assembly"]["drives"]["arm"] = [-30, 0]
        result = design.run(self.request)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["path_links"]["route"]["reason"], "assembly_segment_outside_review")
        self.request["sheets"]["Arm"]["revision"] = "B"
        with self.assertRaises(ValueError):
            design.run(self.request)

    def test_revisions_freeze_checks_and_all_non_input_data(self):
        design.run(self.request, out=self.a)
        with self.assertRaises(ValueError):
            design.run(self.request, previous=self.a, expect_sha256="0"*64)
        self.request["calculation"]["requirements"]["mass_kg"] = 10
        with self.assertRaises(ValueError):
            design.run(self.request, previous=self.a)
        self.request["assembly"]["nodes"] = []
        with self.assertRaises(ValueError):
            design.run(self.request)
