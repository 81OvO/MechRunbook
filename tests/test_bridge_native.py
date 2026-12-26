"""Offline bridge preflight and staging only. No worker or CAD launch."""
from argparse import Namespace
from copy import deepcopy
import json
from pathlib import Path, PureWindowsPath
import runpy
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples/sw/bridge"
MOD = runpy.run_path(str(DEMO / "package.py"))
RUN = runpy.run_path(str(ROOT / "examples/sw/advanced/run.py"))
SPEC = json.loads((DEMO / "small/bridge.json").read_bytes())


def synthetic_bed(phase):
    """Two measurement contexts using only the public example's dimensions."""
    folder = PureWindowsPath("C:/example/lab") / ("models" if phase == "saved" else "relocated")
    root = "Bed-1"

    def row(name, occurrence, x, z, fixed):
        file = name.split("-")[0] + (".SLDASM" if name == root else ".SLDPRT")
        return dict(id=name, file=file, occurrence=occurrence, path=str(folder / file), model=str(folder / file),
                    parent=None, grounded=fixed, status=3, suppression=2, hidden=False, suppressed=False,
                    virtual_part=False, revision=SPEC["revision"], config="synthetic",
                    pose=[1, 0, 0, 0, 1, 0, 0, 0, 1, x / 1000, 0, z / 1000, 1, 0, 0, 0])

    local = [row("Foot-1", 1, -62, 0, True), row("Guide-1", 4, 0, 151, False),
             row("Bridge-1", 2, 0, 32, False), row("Foot-2", 3, 62, 0, False)]
    top = [row(root, 1, 0, 0, True), row("Ring-1", 2, 0, 47, False), row("Ram-1", 3, 0, 96, False)]
    top.extend(dict(deepcopy(m), id=root + "/" + m["id"], parent=root, grounded=True) for m in reversed(local))
    return dict(phase=phase, path=str(folder / "Press.SLDASM"), local_path=str(folder / "Bed.SLDASM"),
                pending=0, read_only=True, components=top, local_components=local)


def synthetic_bed_events(assembly):
    phase = assembly["phase"]
    trace = [dict(stage="bridge_local_scope", details=dict(phase=phase, path=assembly["local_path"],
                  pending=0, read_only=True, count=4))]
    for stage, field in (("bridge_local_member", "local_components"), ("bridge_member", "components")):
        trace.extend(dict(stage=stage, details=dict(phase=phase, component=deepcopy(row))) for row in assembly[field])
    return trace


class NativeBridgePackageTests(unittest.TestCase):
    def setUp(self):
        space = TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.root = Path(space.name).resolve()
        self.src = self.root / "spec"
        self.src.mkdir()
        self.file = self.src / "bridge.json"
        self.file.write_bytes((DEMO / "small/bridge.json").read_bytes())
        self.manifest = self.root / "issue.json"
        self.files = MOD["inventory"](self.src)
        self.manifest.write_bytes(MOD["encoded"](self.files))
        self.a = Namespace(axis="bridge-issue", change_set=self.src, out=self.root / "session",
                           manifest=self.manifest, expect_sha256=MOD["digest"](self.manifest),
                           controlled_local=True, lead_mm=None, intake=None, source=None, drawings_from=None)

    def test_pinned_staging(self):
        self.assertIn(self.a.axis, RUN["AXIS_MODES"])
        args, files = RUN["axis_args"](self.a)
        self.assertEqual(args, ["--axis", self.a.axis, "--source", str(self.a.out / "reviewed-copy")])
        self.assertEqual(files, self.files)
        self.a.out.mkdir()
        MOD["isolate"](self.a, self.a.out, files)
        self.assertTrue(all(MOD["checks"](self.a, self.a.out, files).values()))
        self.file.write_text("{}", encoding="utf-8")
        status = MOD["checks"](self.a, self.a.out, files)
        self.assertFalse(status["source_unchanged"])
        self.assertTrue(status["copy_unchanged"])

    def test_bad_identity_and_inputs(self):
        for patch in (dict(expect_sha256="0" * 64), dict(controlled_local=False), dict(out=self.src / "new"),
                      dict(lead_mm=8), dict(source=self.src), dict(drawings_from=self.src), dict(intake=self.src)):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                RUN["axis_args"](Namespace(**{**vars(self.a), **patch}))
        self.file.write_text(json.dumps(dict(SPEC, revision="Revised")), encoding="utf-8")
        with self.assertRaises(ValueError):
            RUN["axis_args"](self.a)
        (self.src / "unexpected.dat").write_bytes(b"unknown")
        with self.assertRaises(ValueError):
            MOD["inventory"](self.src)

    def test_field_domains(self):
        self.assertEqual(MOD["validate"](SPEC), SPEC)
        for name, (lo, hi) in MOD["RANGES"].items():
            for value in (None, True, float("nan"), float("inf"), lo - .01, hi + .01):
                with self.subTest(field=name, value=value), self.assertRaises(ValueError):
                    MOD["validate"]({**SPEC, name: value})
        for patch in (dict(revision="../file"), dict(schema=True), dict(extra=10),
                      dict(revision="A\n"), dict(schema=1.0), dict(schema="1")):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                MOD["validate"]({**SPEC, **patch})

    def test_impossible_contacts(self):
        for patch in (dict(initial_mm=15), dict(gauge_mm=9.1), dict(hole_mm=30, ring_id_mm=32),
                      dict(ring_id_mm=41), dict(ram_od_mm=50), dict(sleeve_od_mm=46), dict(stroke_mm=40),
                      dict(sleeve_length_mm=55), dict(foot_width_mm=30, length_mm=120, width_mm=60, sleeve_od_mm=55),
                      dict(foot_height_mm=55, ram_height_mm=70, gauge_mm=25, ring_height_mm=40)):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                MOD["validate"]({**SPEC, **patch})

    def test_duplicate_key_before_approval(self):
        self.file.write_text('{"schema":1,' + json.dumps(SPEC)[1:], encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            MOD["inventory"](self.src)

    def test_bed_and_top_grounding_are_distinct(self):
        for phase in ("saved", "relocated"):
            a = synthetic_bed(phase)
            events = synthetic_bed_events(a)
            MOD["check_bed"](a, events, SPEC)
            for field in ("local_components", "components"):
                for i in range(len(a[field])):
                    changed = deepcopy(a)
                    member = changed[field][i]
                    member["grounded"] = not member["grounded"]
                    # Mutate trace AND result to test the actual constraint rule.
                    with self.subTest(phase=phase, field=field, i=i), self.assertRaisesRegex(ValueError, "fixed"):
                        MOD["check_bed"](changed, synthetic_bed_events(changed), SPEC)
            with self.assertRaisesRegex(ValueError, "trace"):
                MOD["check_bed"](a, events[:-1], SPEC)
            with self.assertRaisesRegex(ValueError, "independent"):
                MOD["check_bed"](a, events[1:], SPEC)

    def test_legacy_and_wrong_bed_are_rejected(self):
        a = synthetic_bed("saved")
        legacy = dict(a)
        del legacy["local_components"]
        with self.assertRaisesRegex(ValueError, "four direct"):
            MOD["check_bed"](legacy, [], SPEC)
        for patch in (dict(id="Other-1"), dict(occurrence=77), dict(config="stale"),
                      dict(status=2), dict(grounded=1), dict(parent="Bed-1")):
            changed = deepcopy(a)
            changed["local_components"][0].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                MOD["check_bed"](changed, synthetic_bed_events(changed), SPEC)
        for delete in range(4):
            changed = deepcopy(a)
            changed["local_components"].pop(delete)
            with self.subTest(delete=delete), self.assertRaisesRegex(ValueError, "four direct"):
                MOD["check_bed"](changed, synthetic_bed_events(changed), SPEC)
        changed = deepcopy(a)
        changed["local_components"][0]["grounded"] = False
        changed["local_components"][3]["grounded"] = True
        with self.assertRaisesRegex(ValueError, "fixed"):
            MOD["check_bed"](changed, synthetic_bed_events(changed), SPEC)

    def fake_files(self):
        self.a.out.mkdir()
        MOD["isolate"](self.a, self.a.out, self.files)
        lab = self.a.out / "lab"
        for folder, names in (("models", MOD["OUTPUT"]), ("relocated", MOD["OUTPUT"]),
                              ("prior", MOD["PRIOR"])):
            (lab / folder).mkdir(parents=True)
            for name in names:
                (lab / folder / name).write_bytes((name + ("-old" if folder == "prior" else "")).encode())
        model = MOD["scan"](lab / "models", MOD["OUTPUT"])
        data = dict(sha256=model, bridge=dict(input=self.files, relocated=model,
                    previous=MOD["scan"](lab / "prior", MOD["PRIOR"]), records=[], issues=[]))
        return lab, data

    def test_output_gate_rejects_pre_split_records(self):
        lab, data = self.fake_files()
        # Supply the legacy observation envelope with no direct bed readback.
        # This invokes the same output gate as the controlled host wrapper.
        trace = []
        records = data["bridge"]["records"]
        for phase in ("saved", "relocated"):
            a = synthetic_bed(phase)
            del a["local_components"], a["local_path"]
            records.append(dict(kind="assembly", data=a))
            for file in sorted(MOD["OUTPUT"]):
                if file.endswith((".SLDPRT", ".SLDDRW")):
                    records.append(dict(kind="part" if file.endswith(".SLDPRT") else "sheet",
                                        data=dict(phase=phase, file=file)))
            for stop in ("start", "lower", "upper"):
                records.append(dict(kind="interference", data=dict(phase=phase, stop=stop)))
            for sign in (-1, 1):
                samples = [dict(phase=phase, sign=sign, sample=i) for i in range(18)]
                records.append(dict(kind="drag", data=dict(phase=phase, sign=sign, begun=True, ended=True,
                                                          samples=samples, source="drag_api")))
                trace.extend(dict(stage="bridge_sample", details=s) for s in samples)
        trace.extend(dict(stage="bridge", details=r) for r in records)
        (lab / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in trace), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "four direct"):
            MOD["check_output"](self.a.out, data, self.files)

    def test_forged_copy(self):
        lab, data = self.fake_files()
        (lab / "events.jsonl").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "drag series"):
            MOD["check_output"](self.a.out, data, self.files)
        (lab / "relocated/Bridge.SLDPRT").write_bytes(b"old")
        with self.assertRaisesRegex(ValueError, "source or output"):
            MOD["check_output"](self.a.out, data, self.files)


if __name__ == "__main__":
    unittest.main()
