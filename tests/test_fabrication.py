"""Independent arithmetic, exchanged geometry, fabrication failures and replay."""
import csv
import json
from hashlib import sha256
from importlib.util import find_spec
from math import pi, radians, tan
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import api
from mechrunbook.fabrication import build, verify
from mechrunbook.fabrication.design import resolve

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT/"examples"/"fabrication"


def case(name):
    return json.loads((HERE/(name+".json")).read_bytes())


def command(*args):
    return subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "fabrication", *args],
                          capture_output=True, cwd=ROOT, timeout=60)


class Contract(unittest.TestCase):
    def test_lazy_tools(self):
        self.assertIn("fabrication", api.tools()["tools"])
        proc = subprocess.run([sys.executable, "-B", "-c",
                               "import sys; sys.modules['OCP']=None; from mechrunbook.__main__ import main;"
                               "sys.argv=['mechrunbook','fabrication','tools']; sys.exit(main())"],
                              capture_output=True, cwd=ROOT, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["api"], "mechrunbook.fabrication")
        for path in report["examples"].values():
            self.assertTrue((ROOT/path).is_file())

    def test_bad_dimensions(self):
        for key, value in (("schema", True), ("unit", "cm"), ("k_factor", 1.1), ("clearance_mm", -1),
                           ("width_mm", False), ("thickness_mm", 0), ("fold_order", [1, 1, 3, 4]),
                           ("width_mm", "=$missing"), ("width_mm", "=1/0"), ("width_mm", "$t+2"),
                           ("extra", 1), ("revision", " ")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                resolve(dict(case("guard"), **{key: value}))
        for key, value in (("angle_deg", 180), ("inside_radius_mm", 0), ("angle_deg", 0)):
            item = case("guard")
            item["bends"][0][key] = value
            with self.assertRaises(ValueError):
                resolve(item)

    def test_bad_members_and_seams(self):
        for group, key, value in (
                ("members", "section_mm", [60, 40, 20]), ("members", "trim_mm", [0, 800]),
                ("members", "mitre_deg", [80, 0]), ("members", "width_axis", [0, 0, 1]),
                ("members", "id", "right"), ("welds", "members", ["Left", "Left"]),
                ("welds", "members", ["Left", "Unknown"]), ("welds", "b_dir", [0, 1, 0]),
                ("welds", "leg_mm", 0)):
            item = case("frame")
            item[group][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                resolve(item)

    def test_cli_bad_input(self):
        with TemporaryDirectory() as root:
            output = Path(root)/"out"
            raw = Path(root)/"in.json"
            raw.write_bytes(b'{"schema":1,"schema":1}')
            result = command("build", raw, "--out", output)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("duplicate", json.loads(result.stdout)["error"]["message"])
            self.assertFalse(output.exists())


@unittest.skipUnless(find_spec("OCP"), "OCP required for exchanged solids")
class Fabrication(unittest.TestCase):
    def test_guard_ledger_and_dxf(self):
        with TemporaryDirectory() as root:
            out = Path(root)/"model"
            request = case("guard")
            r = build(request, out=out)
            self.assertEqual(r["status"], "SCREENED")
            self.assertEqual(r["input_sha256"], api.digest(request))
            self.assertEqual(r["geometry"]["solids"], 1)
            sheet = r["geometry"]["readback"]["Sheet"]
            self.assertEqual(sheet["cylinder_radii_mm"], [3]*4+[5]*4)
            self.assertAlmostEqual(sheet["bounds_mm"][4]-sheet["bounds_mm"][1], 135)
            self.assertAlmostEqual(sheet["volume_mm3"], 320*2*(716+2*pi*4), places=5)
            self.assertAlmostEqual(sheet["intersection_mm3"], sheet["volume_mm3"], places=5)
            allowance = pi/2*(3+.42*2)
            length = 716+4*allowance
            self.assertAlmostEqual(r["flat_length_mm"], length)
            self.assertAlmostEqual(r["bends"][0]["deduction_mm"], 10-allowance)
            self.assertAlmostEqual(r["blank_volume_mm3"], 640*length)
            raw = (out/"flat.dxf").read_text(encoding="ascii").splitlines()
            self.assertIn("$INSUNITS", raw)
            lines = []
            for code, val in zip(raw[::2], raw[1::2], strict=True):
                if code == "0" and val == "LINE":
                    lines.append({})
                elif code != "0" and lines:
                    lines[-1][code] = val
            self.assertEqual([v["8"] for v in lines].count("CUT"), 4)
            self.assertEqual([v["8"] for v in lines].count("TANGENT"), 8)
            self.assertAlmostEqual(float(lines[0]["11"]), length)
            marks = [v for v in lines if v["8"].startswith("BEND_")]
            self.assertEqual([v["8"] for v in marks], ["BEND_UP", "BEND_DOWN", "BEND_DOWN", "BEND_UP"])
            for i, x in enumerate((28, 153, 563, 688)):
                self.assertAlmostEqual(float(marks[i]["10"]), x+(i+.5)*allowance)
                self.assertEqual(float(marks[i]["21"]), 320)
            self.assertFalse(any(r[k+"_release"] for k in ("engineering", "manufacturing", "safety")))

    def test_k_only_changes_flat(self):
        a = build(case("guard"))
        b = build(dict(case("guard"), k_factor=.5))
        self.assertAlmostEqual(b["flat_length_mm"]-a["flat_length_mm"], 2*pi*.16)
        self.assertAlmostEqual(b["blank_volume_mm3"], b["geometric_volume_mm3"])
        self.assertEqual(b["geometry"]["step_sha256"], a["geometry"]["step_sha256"])

    def test_reversed_oblique_bends(self):
        r = build(dict(schema=1, unit="mm", revision="A", type="sheet", width_mm=45,
                       thickness_mm=1.5, k_factor=.38, runs_mm=[70, 23, 45], clearance_mm=.5,
                       bends=[dict(angle_deg=-67, inside_radius_mm=2.25), dict(angle_deg=42, inside_radius_mm=4)]))
        self.assertEqual(r["status"], "SCREENED")
        self.assertAlmostEqual(r["flat_length_mm"], 138+radians(67)*2.82+radians(42)*4.57)
        self.assertAlmostEqual(r["geometry"]["readback"]["Sheet"]["volume_mm3"],
                               45*1.5*(138+radians(67)*3+radians(42)*4.75), places=6)

    def test_contact_and_required_gap_are_distinct(self):
        request = case("collision")
        r = build(request)
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["geometry"]["solids"], 7)
        self.assertAlmostEqual(r["final_issues"][0]["overlap_mm3"], 2*2*80)
        self.assertEqual(r["native_plan"], "BLOCKED")
        request["runs_mm"][-1] = 42
        r = build(dict(request, clearance_mm=1.25))
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["geometry"]["solids"], 1)
        self.assertEqual(r["final_issues"][0]["code"], "FOLD_CLEARANCE")
        self.assertAlmostEqual(r["final_issues"][0]["gap_mm"], 1)

    def test_fold_sequence_not_just_final(self):
        req = dict(schema=1, unit="mm", revision="A", type="sheet", width_mm=60, thickness_mm=2,
                   k_factor=.42, clearance_mm=.5, runs_mm=[25, 50, 140, 50, 140, 90],
                   bends=[dict(angle_deg=a, inside_radius_mm=4) for a in (90, 120, -90, 150, 150)])
        bad = build(dict(req, fold_order=[2, 5, 4, 1, 3]))
        good = build(dict(req, fold_order=[4, 1, 2, 3, 5]))
        self.assertEqual((bad["status"], good["status"]), ("FAIL", "SCREENED"))
        self.assertEqual(bad["issues"][0]["bend_id"], 4)
        self.assertFalse(bad["final_issues"])
        self.assertEqual(bad["geometry"]["step_sha256"], good["geometry"]["step_sha256"])

    def test_mitres_hollow_rail_and_weld(self):
        with TemporaryDirectory() as root:
            out = Path(root)/"model"
            r = build(case("frame"), out=out)
            self.assertEqual((r["status"], r["geometry"]["solids"]), ("SCREENED", 5))
            self.assertEqual(r["total_weld_length_mm"], 64)
            self.assertAlmostEqual(r["welds"][0]["throat_mm"], 3/2**.5)
            self.assertEqual(r["welds"][0]["contact_mm2"], [96, 96])
            self.assertAlmostEqual(r["geometry"]["readback"]["SeamR"]["volume_mm3"], 32*3*3/2)
            with (out/"cutlist.csv").open(encoding="ascii") as stream:
                cuts = list(csv.DictReader(stream))
            self.assertEqual(len(cuts), 3)
            self.assertAlmostEqual(float(cuts[0]["long_edge_mm"]), 780+30*tan(radians(15)))
            self.assertAlmostEqual(float(cuts[2]["cut_length_mm"]), 540)
            self.assertAlmostEqual(float(cuts[2]["volume_mm3"]), 540*(60*40-54*34))
            self.assertAlmostEqual(r["geometric_volume_mm3"], (540+2*780)*564+288)

    def test_frame_change(self):
        req = case("frame")
        req["parameters"].update(H=930, W=820, t=4)
        r = build(req)
        self.assertEqual(r["status"], "SCREENED")
        self.assertAlmostEqual(r["geometry"]["readback"]["Rail"]["bounds_mm"][5], 930)
        self.assertAlmostEqual(r["geometry"]["readback"]["Rail"]["intersection_mm3"], 760*(60*40-52*32))

    def test_bad_trim_weld_and_graph(self):
        r = build(case("overlap"))
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["issues"][0]["parts"], ["Left", "Rail"])
        self.assertAlmostEqual(r["issues"][0]["overlap_mm3"], 11412)
        frame = case("frame")
        frame["welds"][0]["start_mm"][1] = -23
        r = build(frame)
        self.assertEqual({v["code"] for v in r["issues"]}, {"WELD_CONTACT", "DISCONNECTED_FRAME"})
        self.assertAlmostEqual(r["welds"][0]["contact_mm2"][0], 36*3)
        self.assertFalse(r["welds"][0]["seated"])

    def test_weld_overlap(self):
        req = case("frame")
        req["welds"].append(dict(req["welds"][0], id="Repeat"))
        r = build(req)
        self.assertEqual(r["status"], "FAIL")
        self.assertAlmostEqual(r["issues"][0]["overlap_mm3"], 144)

    def test_replay_does_not_trust_manifest_or_result(self):
        with TemporaryDirectory() as root:
            out = Path(root)/"frame"
            r = build(case("frame"), out=out)
            pin = r["manifest_sha256"]
            self.assertTrue(verify(out, expect_sha256=pin)["verified"])
            with self.assertRaises(ValueError):
                build(case("guard"), out=out)
            with self.assertRaises(ValueError):
                verify(out, expect_sha256="0"*64)
            extra = out/"unexpected"
            extra.mkdir()
            with self.assertRaises(ValueError):
                verify(out, expect_sha256=pin)
            extra.rmdir()
            step = out/"model.step"
            original = step.read_bytes()
            step.unlink()
            with self.assertRaises(ValueError):
                verify(out, expect_sha256=pin)
            step.write_bytes(original+b" ")
            ledger = out/"manifest.json"
            record = json.loads(ledger.read_bytes())
            record["files"]["model.step"] = sha256(step.read_bytes()).hexdigest()
            ledger.write_bytes((json.dumps(record, sort_keys=True, indent=2)+"\n").encode())
            with self.assertRaises(ValueError):
                verify(out, expect_sha256=sha256(ledger.read_bytes()).hexdigest())

    def test_cli_reproduces_failure(self):
        with TemporaryDirectory() as root:
            out = Path(root)/"replay"
            result = command("build", HERE/"collision.json", "--out", out)
            self.assertEqual(result.returncode, 1, result.stderr)
            pin = json.loads(result.stdout)["manifest_sha256"]
            check = command("verify", out, "--expect-sha256", pin)
            self.assertEqual(check.returncode, 1, check.stderr)
            self.assertTrue(json.loads(check.stdout)["verified"])
            (out/"input.json").write_bytes((HERE/"guard.json").read_bytes())
            with self.assertRaises(ValueError):
                verify(out, expect_sha256=pin)
