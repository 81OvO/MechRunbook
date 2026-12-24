"""Independent volume, pose, collision, delivery and defensive checks."""
import csv
import io
import json
import math
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from copy import deepcopy
from pathlib import Path

from mechrunbook.machine import run, verify
from mechrunbook.machine.scene import render, simulate


EXAMPLE = Path(__file__).resolve().parents[1] / "examples/machine/scene.json"


def example():
    return json.loads(EXAMPLE.read_bytes())


def setup():
    graph = example()
    spec = graph["nodes"]["layout"]["args"]
    spec["parts"]["pin"]["mass_kg"] = graph["inputs"]["pin_kg"]
    return spec


def pair(a, b, d, angles=(0, 0, 0)):
    return dict(parts=dict(A=dict(a, material="Test", mass_kg=1),
                           B=dict(b, material="Test", mass_kg=1)),
                nodes=[dict(id="one", part="A"),
                       dict(id="two", part="B", xyz_mm=d, rpy_deg=list(angles))],
                frames=[dict(t_s=0, q={})])


BOX = dict(shape="box", size_mm=[2, 2, 2])
CYL = dict(shape="cylinder", radius_mm=1, height_mm=2)


class Mechanics(unittest.TestCase):
    def test_hierarchy_and_mass(self):
        spec = setup()
        spec["nodes"].reverse()
        result = simulate(spec)
        self.assertEqual(result["status"], "PASS")
        hub = math.pi * 0.015**2 * 0.012 * 7850
        self.assertAlmostEqual(result["subtree_kg"]["carriage"], hub+0.006)
        self.assertAlmostEqual(result["mass_kg"], hub+0.006+0.1296)
        first, turn, end = result["frames"]
        self.assertEqual(first["bounds_mm"], [[-50, -30, -8], [50, 30, 20]])
        self.assertEqual(first["xyz_mm"]["left"], [-35, 0, 16])
        self.assertAlmostEqual(turn["xyz_mm"]["right"][0], 0)
        self.assertEqual(turn["xyz_mm"]["right"][1:], [10, 16])
        self.assertAlmostEqual(end["center_of_mass_mm"][0], 25*(hub+0.006)/(hub+0.1356))
        self.assertEqual(result["checked_pairs"], 18)
        self.assertEqual(result["contact_candidates"], 9)
        self.assertEqual(result["joints"]["head"]["path"], 180)
        self.assertEqual(result["joints"]["head"]["travel"], 90)
        self.assertEqual(result["joints"]["carriage"]["peak_segment_speed"], 25)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_parent_rotation_and_local_translation(self):
        spec = setup()
        spec["nodes"][1].update(xyz_mm=[5, 10, 42], rpy_deg=[0, 90, 0])
        spec["nodes"][2]["joint"]["axis"] = "x"
        result = simulate(spec)
        first, mid, last = result["frames"]
        self.assertAlmostEqual(first["xyz_mm"]["carriage"][2], 67)
        self.assertAlmostEqual(last["xyz_mm"]["carriage"][2], 17)
        for actual, expected in zip(mid["xyz_mm"]["right"], [11, 0, 32]):
            self.assertAlmostEqual(actual, expected)

    def test_limit_failure_keeps_failed_pose(self):
        spec = setup()
        spec["frames"][1]["q"]["carriage"] = 31
        result = simulate(spec)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["issues"], [dict(frame=1, t_s=1, reason="joint_limit",
                                                 node="carriage", actual=31, limits=[-30, 30])])
        self.assertIn(b"SAMPLED CHECK   FAIL", render(spec, result)["drawing.svg"])

    def test_contact_is_not_clearance(self):
        spec = pair(BOX, BOX, [2, 0, 0])
        self.assertEqual(simulate(spec)["status"], "PASS")
        spec["clearance_mm"] = 0.5
        result = simulate(spec)
        self.assertEqual(result["issues"][0]["reason"], "separation_not_proven")
        self.assertEqual(result["worst"]["gap_bound_mm"], 0)
        spec["nodes"][1]["xyz_mm"][0] += 0.5
        self.assertEqual(simulate(spec)["status"], "PASS")

    def test_rotated_boxes_and_cross_section(self):
        exact = 1+math.sqrt(2)
        spec = pair(BOX, BOX, [exact-0.1, 0, 0], [0, 0, 45])
        result = simulate(spec)
        self.assertEqual(result["issues"][0]["reason"], "box_overlap")
        self.assertAlmostEqual(result["worst"]["gap_bound_mm"], -0.1)
        spec["nodes"][1]["xyz_mm"] = [1.65, 1.65, 0]
        self.assertEqual(simulate(spec)["status"], "FAIL")
        spec["nodes"][1]["xyz_mm"] = [1.8, 1.8, 0]
        self.assertEqual(simulate(spec)["status"], "PASS")

    def test_cylinder_support_uses_analytic_radius(self):
        # Mesh chord midpoint would underestimate the actual radius.
        theta = math.pi/64
        d = [1.999*math.cos(theta), 1.999*math.sin(theta), 0]
        result = simulate(pair(CYL, CYL, d))
        self.assertAlmostEqual(result["worst"]["gap_bound_mm"], -0.001)
        self.assertEqual(result["status"], "FAIL")
        separated = simulate(pair(BOX, CYL, [1.8, 1.8, 0]))
        self.assertAlmostEqual(separated["worst"]["gap_bound_mm"], math.hypot(0.8, 0.8)-1)

    def test_exclusion_is_local_to_one_pair(self):
        spec = setup()
        spec["exclude"] = [dict(pair=["left", "head"], reason="joint face")]
        spec["clearance_mm"] = 0.01
        r = simulate(spec)
        self.assertEqual(r["excluded"], spec["exclude"])
        self.assertEqual((r["checked_pairs"], r["issue_count"]), (15, 6))
        self.assertEqual(set(tuple(e["pair"]) for e in r["issues"]),
                         {("base", "head"), ("head", "right")})
        spec["exclude"].append(dict(pair=["head", "left"], reason="duplicate"))
        with self.assertRaises(ValueError):
            simulate(spec)

    def test_only_sampled_poses_count(self):
        spec = pair(BOX, BOX, [0, 0, 0])
        spec["nodes"][1]["joint"] = dict(kind="linear", axis="x", limits=[-3, 3])
        spec["frames"] = [dict(t_s=0, q=dict(two=-3)), dict(t_s=2, q=dict(two=3))]
        self.assertEqual(simulate(spec)["status"], "PASS")
        spec["frames"].insert(1, dict(t_s=1, q=dict(two=0)))
        self.assertEqual(simulate(spec)["status"], "FAIL")

    def test_issue_limit_preserves_count(self):
        spec = pair(BOX, BOX, [0, 0, 0])
        spec["frames"] = [dict(t_s=t, q={}) for t in range(144)]
        result = simulate(spec)
        self.assertEqual((result["issue_count"], len(result["issues"])), (144, 128))

    def test_input_errors(self):
        for mutate in (
            lambda s: s.update(clearance_mm=-1),
            lambda s: s.update(frames=[]),
            lambda s: s.update(exclude=[dict(pair=["left", "carriage"], reason="void")]),
            lambda s: s.update(exclude=[dict(pair=["left", "head"], reason=" ")]),
            lambda s: s["parts"]["pin"].update(density_kg_m3=10),
            lambda s: s["parts"]["pin"].update(material="=cmd"),
            lambda s: s["parts"]["pin"].update(height_mm=float("inf")),
            lambda s: s["parts"]["pin"].update(radius_mm=0),
            lambda s: s["parts"]["plate"].update(size_mm=[True, 1, 1]),
            lambda s: s["parts"]["plate"].update(mass_kg=1),
            lambda s: s["nodes"][0].update(id="not/allowed"),
            lambda s: s["nodes"][1].update(parent="left"),
            lambda s: s["nodes"][2].update(parent="missing"),
            lambda s: s["nodes"][3].update(id="right"),
            lambda s: s["nodes"][1]["joint"].update(axis="xy"),
            lambda s: s["nodes"][1]["joint"].update(limits=[0, 0]),
            lambda s: s["frames"][1].update(t_s=0),
            lambda s: s["frames"][1]["q"].pop("head"),
            lambda s: s["frames"][1]["q"].update(extra=0),
            lambda s: s["frames"][1]["q"].update(head=float("nan")),
        ):
            spec = setup()
            mutate(spec)
            with self.subTest(data=spec), self.assertRaises(ValueError):
                simulate(spec)


class Delivery(unittest.TestCase):
    def setUp(self):
        self.spec = setup()
        self.result = simulate(self.spec)
        self.files = render(self.spec, self.result)

    def test_obj_closed_outward_mesh(self):
        vertices, edges, volumes = [], Counter(), {}
        for line in self.files["assembly.obj"].decode().splitlines():
            kind, *args = line.split()
            if kind == "o":
                label = args[0]
                volumes[label] = 0
            elif kind == "v":
                vertices.append(tuple(map(float, args)))
            elif kind == "f":
                i, j, k = [int(x)-1 for x in args]
                edges.update([(i, j), (j, k), (k, i)])
                a, b, c = vertices[i], vertices[j], vertices[k]
                volumes[label] += sum(a[t]*(b[(t+1)%3]*c[(t+2)%3]-b[(t+2)%3]*c[(t+1)%3])
                                      for t in range(3))/6
        self.assertTrue(all(v == 1 and edges[j, i] == 1 for (i, j), v in edges.items()))
        self.assertEqual(set(volumes), {"left", "right", "head", "base"})
        self.assertAlmostEqual(volumes["base"], 48000)
        area_ratio = 32 * math.sin(math.pi / 32)
        self.assertAlmostEqual(volumes["head"], area_ratio * 225 * 12)
        self.assertAlmostEqual(volumes["left"], area_ratio * 9 * 8)
        self.assertAlmostEqual(volumes["right"], volumes["left"])

    def test_step_topology_and_extent(self):
        step = self.files["assembly.step"].decode("ascii")
        self.assertTrue(step.startswith("ISO-10303-21;"))
        self.assertTrue(step.endswith("END-ISO-10303-21;\n"))
        self.assertEqual(step.count("FACETED_BREP("), 4)
        self.assertEqual(step.count("CLOSED_SHELL("), 4)
        self.assertIn("SI_UNIT(.MILLI.,.METRE.)", step)
        points = [list(map(float, p.split(","))) for p in
                  re.findall(r"CARTESIAN_POINT\('',\(([^()]+)\)\)", step)]
        self.assertEqual([max(c)-min(c) for c in zip(*points)], [100, 60, 28])
        edges = Counter()
        for loop in re.findall(r"POLY_LOOP\('',\(([^()]+)\)\)", step):
            path = loop.split(",")
            edges.update(zip(path, path[1:]+path[:1]))
        self.assertGreater(len(edges), 100)
        self.assertTrue(all(v == 1 and edges[j, i] == 1 for (i, j), v in edges.items()))

    def test_bom_and_dimensions(self):
        sheet = ET.fromstring(self.files["drawing.svg"])
        dims = [float(n.text) for n in sheet.iter() if n.get("class") == "number"]
        self.assertEqual(dims, [100, 60, 100, 28, 60, 28])
        rows = list(csv.DictReader(io.StringIO(self.files["bom.csv"].decode("utf-8-sig"))))
        self.assertEqual(sum(int(r["quantity"]) for r in rows), 4)
        self.assertAlmostEqual(sum(float(r["total_kg"]) for r in rows), self.result["mass_kg"])
        self.assertEqual(next(r for r in rows if r["part"] == "pin")["instances"], "left right")

    def test_replay_detects_changes(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)/"job"
            graph = example()
            r = run(graph, out=out)
            check = verify(out, expect_sha256=r["manifest_sha256"])
            self.assertTrue(check["verified"])
            self.assertEqual(check["status"], "PASS")
            for file, content in self.files.items():
                target = out/"scene"/file
                self.assertEqual(target.read_bytes(), content)
                target.write_bytes(content + b" ")
                with self.assertRaises(ValueError):
                    verify(out)
                target.write_bytes(content)

    def test_render_rejects_stale_result(self):
        fresh = deepcopy(self.spec)
        fresh["parts"]["pin"]["mass_kg"] += 0.1
        with self.assertRaises(ValueError):
            render(fresh, self.result)
