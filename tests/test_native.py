"""Synthetic receipt tests. Nothing here can launch a vendor executable."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mechrunbook import sw
from mechrunbook.sw.native import audit

ROOT = Path(__file__).resolve().parents[1]


def write(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")


def update(path, **values):
    write(path, {**json.loads(path.read_bytes()), **values})


class Evidence(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.job = self.base/"fixture"/"job.json"
        self.lab = self.base/"lab"
        self.results = self.lab/"results"
        self.results.mkdir(parents=True)

    def cli(self, *args, code=2):
        run = subprocess.run([sys.executable, "-B", "-S", "-m", "mechrunbook", "sw", *args],
                             cwd=ROOT, capture_output=True, timeout=15)
        self.assertFalse(run.stderr)
        self.assertEqual(run.returncode, code, run.stdout)
        obj = json.loads(run.stdout)
        if code == 2:
            self.assertEqual(obj["status"], "ERROR")
        return obj

    def receipt(self, operation="part", *, drive=False, hit=False):
        records = []
        folder = self.results

        def emit(name, **payload):
            records.append(name)
            write(folder/name, payload)

        if operation == "part":
            job = sw.prepare("part", dict(schema=1, part=dict(name="Test", width_mm=5, height_mm=10,
                             thickness_mm=2, holes=[])), self.job.parent)
            geometry = dict(volume_mm3=100, expected_mm3=100, centroid_mm=[2.5,5,1], holes=0)
            emit("geometry-created.json", **geometry)
            emit("open.json", read_only=True, error=0, warning=2)
            emit("geometry-reopened.json", **geometry)
            model = b"synthetic plate"
            (folder/"Test.SLDPRT").write_bytes(model)
            emit("saved.json", file="Test.SLDPRT", sha256=sha256(model).hexdigest(), reopened=True)
        else:
            src = self.base/"original"
            src.mkdir()
            for name in ("A.SLDASM", "B.SLDPRT"):
                (src/name).write_bytes(b"synthetic assembly input")
            request = sw.manifest(src, "A.SLDASM", ["B.SLDPRT"])["request"]
            if drive:
                request["driver"] = dict(name="Step", unit="deg", values=[10, 20, 10])
            job = sw.prepare(operation, request, self.job.parent)
            shutil.copytree(src, folder/"model")
            emit("open.json", read_only=True, error=0, warning=0)
            components = [dict(id=name, file="B.SLDPRT", configuration="Default",
                               translation_mm=[k,0,0], rotation=[1,0,0,0,1,0,0,0,1], constraint_code=3)
                          for k, name in enumerate(("A", "B"))]
            if drive:
                emit("initial.json", components=components)
            for index, value in enumerate([10, 20, 10] if drive else [None]):
                hits = [] if operation == "interference" else None
                if hit and index == 0:
                    hits.append(dict(members=["A", "B"], ignored=True, possible=True, volume_mm3=0.1))
                emit(f"sample-{index:04d}.json", index=index, driver="Step" if drive else None,
                     unit="deg" if drive else None, value=value, components=components, hits=hits)
            if drive:
                emit("restored.json", driver="Step", initial=10, components=components)
        shared = dict(schema=1, job_sha256=job["job_sha256"], events="UNVERIFIED",
                      settings="UNVERIFIED", engineering_release=False)
        (folder/"input.sha256").write_bytes((job["job_sha256"]+"\r\n").encode())
        component = "INTERFERENCE" if hit else "COMPONENT_FINISHED"
        write(folder/"result.json", dict(**shared, status=component, operation=operation,
              records=records, exit="UNVERIFIED", documents_remaining=0))
        shared.update(environment="isolated-vm", sw_exit_code=0)
        write(self.lab/"worker.json", dict(**shared, component=component, sw_pid=101,
              sw_start="2020-01-01T02:00:00.0000000+00:00", sw_exit="2020-01-01T02:00:01.0000000+00:00"))
        write(self.lab/"lab.json", dict(**shared, tool="sw.lab", operation=operation,
              active_job_processes=0, worker_exit_code=1 if hit else 3,
              status="INTERFERENCE" if hit else "UNVERIFIED"))

    def test_plate_and_independent_note(self):
        self.receipt()
        args = ("audit", self.job, "--results", self.lab)
        first = self.cli(*args, code=3)
        self.assertTrue(first["evidence_consistent"])
        self.assertFalse(first["cad_verified"])
        self.assertIsNone(first["hits"])
        note = self.base/"review.json"
        write(note, dict(schema=1, reviewer="Synthetic only", events="CLEAN", settings="UNCHANGED",
                         job_sha256=first["job_sha256"], evidence_sha256=first["evidence_sha256"]))
        reviewed = self.cli(*args, "--review", note, code=3)
        self.assertFalse(reviewed["engineering_release"])
        self.assertFalse(reviewed["provenance_verified"])
        update(note, settings="CHANGED")
        self.assertEqual(self.cli(*args, "--review", note, code=1)["status"], "FAIL")
        update(note, settings="UNCHANGED", events="ERROR")
        self.assertEqual(audit(self.job, self.lab, note)["status"], "FAIL")
        update(self.results/"open.json", warning=32)
        with self.assertRaises(ValueError):
            audit(self.job, self.lab, note)

    def test_bad_plate_or_hash(self):
        self.receipt()
        part = self.results/"Test.SLDPRT"
        part.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)
        part.write_bytes(b"synthetic plate")
        update(self.results/"geometry-reopened.json", volume_mm3=101)
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)

    def test_failed_close_or_failure_marker(self):
        self.receipt()
        update(self.lab/"lab.json", active_job_processes=1)
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)
        update(self.lab/"lab.json", active_job_processes=0)
        write(self.results/"failure.json", {})
        self.cli("audit", self.job, "--results", self.lab)

    def test_contradictory_receipt(self):
        self.receipt()
        update(self.lab/"worker.json", error="failed to exit")
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)

    def test_missing_file(self):
        self.receipt()
        (self.results/"saved.json").unlink()
        self.cli("audit", self.job, "--results", self.lab)

    def test_driven_hit_and_reordered_values(self):
        self.receipt("interference", drive=True, hit=True)
        doc = self.cli("audit", self.job, "--results", self.lab, code=1)
        self.assertEqual((doc["status"], doc["hits"], doc["positions"]), ("INTERFERENCE", 1, 3))
        update(self.results/"sample-0001.json", value=10)
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)

    def test_false_no_hit(self):
        self.receipt("interference", hit=True)
        update(self.results/"sample-0000.json", hits=[])
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)

    def test_non_interference_requires_null_hits(self):
        self.receipt("inspect")
        self.assertIsNone(audit(self.job, self.lab)["hits"])
        update(self.results/"sample-0000.json", hits=[])
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)

    def test_manifest_and_separate_copy(self):
        self.receipt("rebuild")
        self.assertEqual(audit(self.job, self.lab)["positions"], 1)
        (self.results/"model"/"B.SLDPRT").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)

    def test_unchanged_pose_and_rigid_rotation(self):
        self.receipt("drive", drive=True)
        self.assertEqual(audit(self.job, self.lab)["positions"], 3)
        path = self.results/"restored.json"
        for key, value in [("translation_mm", [0, 1, 0]), ("rotation", [-1,0,0,0,1,0,0,0,1]),
                           ("configuration", "Other"), ("id", "B"), ("constraint_code", 99)]:
            with self.subTest(key=key):
                doc = json.loads((self.results/"initial.json").read_bytes())
                doc["components"][0][key] = value
                update(path, **doc)
                with self.assertRaises(ValueError):
                    audit(self.job, self.lab)

    def test_environment_and_worker_status(self):
        self.receipt("interference")
        self.assertEqual(audit(self.job, self.lab)["hits"], 0)
        update(self.lab/"worker.json", environment="controlled-local")
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)
        update(self.lab/"lab.json", environment="controlled-local")
        self.assertEqual(audit(self.job, self.lab)["environment"], "controlled-local")
        update(self.lab/"worker.json", sw_exit_code=False)
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)

    def failure(self, *, legacy=False, timeout=False):
        self.receipt()
        (self.lab/"lab.json").unlink()
        (self.lab/"worker.json").unlink()
        common = dict(schema=1, tool="sw.lab", status="ERROR", environment="controlled-local",
                      engineering_release=False)
        worker = self.lab/"worker-error.json"
        if legacy:
            write(worker, dict(common, error=dict(type="InvalidDataException", message="abnormal SW shutdown")))
            return
        common.update(job_sha256=sha256(self.job.read_bytes()).hexdigest(), operation="part",
                      observed="2026-04-10T00:01:00.0000000Z")
        write(worker, dict(common, sw_pid=20, sw_start="2026-04-10T08:00:00.0000000+08:00",
              sw_exit=None if timeout else "2026-04-10T08:00:10.1234567+08:00",
              sw_exit_code=None if timeout else -1073741819, sw_exit_hex=None if timeout else "0xC0000005",
              stage="shutdown", timed_out=timeout, close_posted=True, component_complete=True,
              recorded_component="COMPONENT_FINISHED",
              error=dict(type="TimeoutException" if timeout else "InvalidDataException", hresult=-1,
                         message="SW shutdown exceeded 30 seconds" if timeout else "nonzero SW exit code")))
        write(self.lab/"lab-error.json", dict(common, worker_pid=10,
              worker_start="2026-04-10T07:59:59.1111111+08:00", worker_exit="2026-04-10T08:00:55.2222222+08:00",
              worker_exit_code=2, timed_out=False, stage="worker_result",
              error=dict(type="InvalidDataException", hresult=-2, message="worker failure")))

    def test_legacy_failure_has_no_known_exit_code(self):
        self.failure(legacy=True)
        receipt = self.cli("audit", self.job, "--results", self.lab)
        self.assertEqual(receipt["shutdown"], "FAILED")
        self.assertTrue(receipt["component_complete"])
        self.assertTrue(receipt["part_evidence"]["opened"]["read_only"])
        self.assertTrue(receipt["part_evidence"]["saved"]["reopened"])
        for key in ("sw_pid", "sw_exit_code", "sw_start", "sw_exit", "timed_out"):
            self.assertIsNone(receipt[key])
        update(self.results/"saved.json", reopened=False)
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)

    def test_process_failure_distinct_from_controller_code(self):
        self.failure()
        doc = self.cli("audit", self.job, "--results", self.lab)
        self.assertEqual(doc["shutdown"], "FAILED")
        self.assertEqual(doc["sw_exit_code"], -1073741819)
        self.assertEqual(doc["sw_exit_hex"], "0xC0000005")
        self.assertEqual(doc["supervisor_error"]["worker_exit_code"], 2)
        self.assertFalse(doc["timed_out"])
        self.assertFalse(doc["engineering_release"])
        note = self.base/"review.json"
        write(note, dict(schema=1, job_sha256=doc["job_sha256"], evidence_sha256=doc["evidence_sha256"],
                         reviewer="Synthetic review", events="CLEAN", settings="UNCHANGED"))
        self.assertEqual(audit(self.job, self.lab, note)["status"], "ERROR")
        update(self.lab/"worker-error.json", sw_exit_hex="0x00000000")
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)

    def test_timeout_no_invented_exit(self):
        self.failure(timeout=True)
        doc = self.cli("audit", self.job, "--results", self.lab)
        self.assertTrue(doc["timed_out"])
        self.assertIsNone(doc["sw_exit_code"])
        self.assertIsNone(doc["sw_exit"])
        self.assertEqual(doc["sw_pid"], 20)
        self.assertEqual(doc["shutdown"], "FAILED")
        update(self.lab/"worker-error.json", component_complete=False)
        with self.assertRaises(ValueError):
            audit(self.job, self.lab)

    def test_supervisor_timeout_incomplete(self):
        self.failure(timeout=True)
        (self.lab/"worker-error.json").unlink()
        (self.results/"result.json").unlink()
        update(self.lab/"lab-error.json", stage="worker_wait", worker_exit=None, worker_exit_code=None,
               timed_out=True, error=dict(type="TimeoutException", hresult=-3, message="worker timeout"))
        doc = self.cli("audit", self.job, "--results", self.lab)
        self.assertFalse(doc["component_complete"])
        self.assertFalse(doc["evidence_consistent"])
        self.assertIsNone(doc["sw_exit_code"])
        self.assertTrue(doc["timed_out"])

    def test_never_activate(self):
        self.receipt()
        dest = self.base/"never"
        args = ("execute", self.job, "--app", self.base/"missing.exe", "--lab", self.base/"missing-lab.exe",
                "--out", dest, "--sha256", "0"*64)
        self.cli(*args)
        self.cli(*args, "--isolated-vm", "--controlled-local")
        for mode in ("--isolated-vm", "--controlled-local"):
            err = self.cli(*args, mode)
            self.assertIn("digest", err["error"]["message"])
        self.cli("validate", self.job, "--validator", self.base/"missing.exe")
        self.cli("isolation-test", "--lab", self.base/"missing.exe", "--out", dest)
        self.assertFalse(dest.exists())
