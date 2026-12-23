"""Offline tests. Never request a license or start the solver in the test suite."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mechrunbook import adams, api, artifacts
from mechrunbook.adams import solver
from mechrunbook.adams.evidence import diagnostics, observe
from mechrunbook.adams.model import decks, ROCKER, SLIDER


TEST = {"id": "fixture", "period_s": 1, "mechanism": "slider_crank", "steps": 4,
        "parameters": {"crank": [3, "mm"], "rod": [5, "mm"]}}


def synthetic(case):
    """An ideal 3-4-5 triangle at quadrature, explicitly synthetic fixture."""
    model = decks(case)
    title = model["model.adm"].decode().splitlines()[0]
    simulate = model["model.acf"].decode().splitlines()[2]
    msg = f"""Version: {solver.VERSION}
command: FILE/MODEL=model.adm, OUTPUT_PREFIX=model
{title}
command: {simulate}
Begin Simulation
End Simulation
command: STOP
Finished -----
""".encode()
    rows = [" A.R3    2001-01-01 00:00:00    0  0   3D", title,
            "1  MMKGS_N_RACA 1.000000000000000E+03", "1 5 0 0 0"]
    values = [(3, 0, 0, 0, 5, 0), (0, 3, 4, 0, 4, -3), (-3, 0, 6, 0, 5, 0),
              (0, -3, 4, 0, 4, 3), (3, 0, 0, 0, 5, 0)]
    for i, row in enumerate(values):
        rows += [f"{i/4:.5E}", " ".join(f"{v:.5E}" for v in row)]
    return msg, ("\n".join(rows) + "\n").encode()


class AdamsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name) / "case"

    def test_models_only_drive_input(self):
        for case, kind in [(SLIDER, "TRANSLATIONAL"), (ROCKER, "REVOLUTE")]:
            deck = decks(case)["model.adm"].decode()
            self.assertEqual(deck.count("MOTION/"), 1)
            self.assertEqual(deck.count("TIME"), 2)   # TIME=SECOND and crank motion
            self.assertIn("MOTION/1, JOINT=2, ROTATIONAL", deck)
            self.assertIn("JOINT/3, " + kind, deck)
            self.assertIn("GCON/1, FUNCTION=DM(31,21)-", deck)
            self.assertEqual(deck.count("REQUEST/"), 1)

    def test_bad_input_rejected_before_installation(self):
        invalid = [dict(TEST, steps=True), dict(TEST, steps=3), dict(TEST, command="run"),
                   dict(TEST, id="x\nSTOP"), dict(TEST, period_s=0), dict(TEST, period_s=float("nan")),
                   dict(TEST, parameters=dict(TEST["parameters"], bias=[0,"mm"])),
                   dict(TEST, parameters=dict(TEST["parameters"], rod=[3,"mm"])),
                   dict(TEST, parameters=dict(TEST["parameters"], rod=[5,"deg"])),
                   dict(ROCKER, parameters=dict(ROCKER["parameters"], crank=[55,"mm"]))]
        with patch.object(solver, "installation") as probe:
            for case in invalid:
                with self.subTest(case=case), self.assertRaises(ValueError):
                    adams.run(case, self.folder)
            probe.assert_not_called()
        self.assertFalse(self.folder.exists())

    def test_no_solver_or_license_needed_for_build_or_probe(self):
        original = deepcopy(ROCKER)
        with patch.object(solver, "installation", return_value=None), patch.object(solver, "execute") as run:
            self.assertFalse(adams.probe()["launcher_found"])
            self.assertEqual(adams.probe()["license"], "NOT_CHECKED")
            with self.assertRaises(ValueError):
                adams.run(ROCKER, self.folder)
            summary = adams.build(ROCKER, self.folder)
            self.assertEqual(summary["status"], "PREPARED")
            self.assertFalse(any(summary["evidence"].values()))
            self.assertEqual((self.folder/"model.adm").read_bytes(), decks(original)["model.adm"])
            with self.assertRaises(FileExistsError):
                adams.build(ROCKER, self.folder)
            with self.assertRaises(ValueError):
                adams.read(self.folder)
            run.assert_not_called()
        self.assertEqual(original, ROCKER)

    def test_diagnostic_completeness(self):
        msg, _ = synthetic(TEST)
        diagnostics(msg, TEST, "model.msg")
        for altered in (msg.replace(b"STOP", b""), msg + b"fatal error\n", msg + msg,
                        msg.replace(b"STEPS=4", b"STEPS=46"), msg.replace(b"End Simulation", b"")):
            with self.assertRaises(ValueError):
                diagnostics(altered, TEST, "model.msg")

    def test_bad_times_units_angles_and_linkages(self):
        _, req = synthetic(TEST)
        lines = req.splitlines()
        for broken in [lines[:-2], lines + lines[-2:], lines[:6] + lines[8:] + lines[6:8],
                       lines[:6] + lines[4:6] + lines[8:]]:
            with self.assertRaises(ValueError):
                observe(b"\n".join(broken), TEST)
        for src, dest in [(b"2.50000E-01", b"2.00000E-01"), (b"MMKGS", b"MKS"),
                          (b"3.00000E+00", b"2.00000E+00"), (b"5.00000E+00", b"nan"),
                          (b"4.00000E+00", b"5.00000E+00"), (b"4.00000E+00", b"1.00000E+999")]:
            with self.assertRaises(ValueError):
                observe(req.replace(src, dest, 1), TEST)

    def _fixture(self, returncode=0):
        def simulate(folder, install):
            msg, req = synthetic(TEST)
            for name, data in [("model.msg", msg), ("console.log", msg), ("model.req", req)]:
                (folder / name).write_bytes(data)
            return returncode
        with patch.object(solver, "installation", return_value=Path("test")), \
             patch.object(solver, "validate_folder"), patch.object(solver, "execute", simulate):
            return adams.run(TEST, self.folder)

    def test_failed_process_never_publishes_success(self):
        with self.assertRaises(ValueError):
            self._fixture(1)
        self.assertFalse((self.folder / "manifest.json").exists())

    def test_replay_without_installation_and_reject_drift(self):
        self.assertEqual(self._fixture()["status"], "SOLVED")
        with patch.object(solver, "installation") as probe:
            case, phases, observations, evidence = adams.verified_series(self.folder)
            self.assertEqual(case, TEST)
            self.assertEqual(phases, (0, 90, 180, 270, 360))
            self.assertEqual(observations, (0, 4, 6, 4, 0))
            self.assertTrue(all(evidence.values()))
            self.assertEqual(adams.read(self.folder)["points"], 5)
            probe.assert_not_called()
        for path in self.folder.iterdir():
            contents = path.read_bytes()
            path.write_bytes(contents + b"X")
            with self.subTest(name=path.name), self.assertRaises(ValueError):
                adams.read(self.folder)
            path.write_bytes(contents)
        path = self.folder / "manifest.json"
        doc = artifacts.decode(path.read_bytes())
        del doc["manifest_sha256"]
        doc["exit_code"] = -1
        doc["manifest_sha256"] = api.digest(doc)
        path.write_bytes(artifacts._encode(doc))
        with self.assertRaises(ValueError):
            adams.read(self.folder)


if __name__ == "__main__":
    unittest.main()
