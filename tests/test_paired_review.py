"""Synthetic receipts exercise offline review only. No IPC or CAD."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mechrunbook.sw import compare_live
from mechrunbook import __version__


def write(path, obj):
    path.write_bytes(json.dumps(obj, sort_keys=True, allow_nan=False).encode())


class PairedReview(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.pair = self.create(1)

    def create(self, i):
        files = {"Rig.sldasm": "d"*64, "Lever.sldprt": "e"*64}
        group = []
        for backend, elapsed, overhead in (("addin", 3*i, 4), ("external", 5*i, 6)):
            base = self.folder / f"{backend}-{i}"
            req, rep = base.with_suffix(".json"), base.with_suffix(".reply")
            dest = "X:/synthetic/runs/" + base.name
            write(req, {"op":"inspect", "body":{"source":"X:/synthetic/source/Rig.sldasm",
                                                 "files":files, "out":dest}})
            instance = dict(instance="Lever-1", file="Lever.sldprt", configuration="Main", hidden=False, faces=[],
                            transform=[1,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0], fixed=True, constrained=3)
            result = dict(status="OK", output=dest, files=files, committed=True, steps=[],
                          model=dict(type="assembly", file="Rig.sldasm", configuration="Main",
                                     instances=[instance], mates=[], parts=[{"file":"Lever.sldprt"}],
                                     features=[], needs_rebuild=0),
                          metrics=dict(elapsed_ms=elapsed, stages_ms={"open":1,"read":elapsed-1},
                                       calls={"OpenDoc6":2}, rebuilds=0))
            digest = sha256(req.read_bytes()).hexdigest()
            write(rep, dict(schema=1, version=__version__, tool="sw live", op="inspect", queue_ms=0,
                            cad_started=False, status="OK", mode=backend, operation="live", native_status="UNVERIFIED",
                            request_sha256=digest, request_id=digest[:32],
                            elapsed_ms=elapsed+overhead, session_pid=17, session_started_utc_ticks=12345,
                            result=result))
            group.extend([req, rep])
        return group

    def change(self, index, field, value):
        path = self.pair[index]
        updated = current = json.loads(path.read_bytes())
        for part in field[:-1]:
            current = current[part]
        current[field[-1]] = value
        write(path, updated)

    def test_summary_and_limits(self):
        result = compare_live([self.pair, self.create(2)])
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertFalse(result["cad_started"] or result["provenance_verified"] or result["speedup_verified"])
        self.assertEqual(result["median_paired_external_minus_addin_ms"],
                         {"operation_ms":3, "controller_ms":5})
        self.assertEqual(result["medians"]["external"]["stages_ms"]["read"], 6.5)

    def test_replay(self):
        with self.assertRaises(ValueError):
            compare_live([self.pair, self.pair])

    def test_workload_changed_even_with_updated_digest(self):
        self.change(2, ("body", "source"), "X:/elsewhere/Rig.sldasm")
        self.change(3, ("request_sha256",), sha256(self.pair[2].read_bytes()).hexdigest())
        with self.assertRaisesRegex(ValueError, "workload"):
            compare_live([self.pair])

    def test_bad_measurements(self):
        for path, val in [(("status",), "ERROR"), (("mode",), "fixture"), (("request_sha256",), "1"*64),
                          (("native_status",), "PASS"), (("session_pid",), 19),
                          (("session_started_utc_ticks",), 1), (("elapsed_ms",), 1),
                          (("result", "committed"), False), (("result", "model", "configuration"), "test"),
                          (("result", "model", "instances", 0, "fixed"), False),
                          (("result", "metrics", "stages_ms", "open"), -1),
                          (("result", "metrics", "rebuilds"), 1),
                          (("result", "metrics", "calls", "OpenDoc6"), True),
                          (("result", "files", "Lever.sldprt"), "f"*64)]:
            with self.subTest(field=path):
                self.pair = self.create(1)
                self.change(3, path, val)
                with self.assertRaises(ValueError):
                    compare_live([self.pair])

    def test_batch(self):
        for i in (0, 2):
            path = self.pair[i]
            data = json.loads(path.read_bytes())
            data["op"] = "batch"
            a = dict(instance="Lever-1", face="a"*64)
            b = dict(instance="Lever-2", face="b"*64)
            data["body"]["actions"] = [dict(op="add", name="Seat", a=a, b=b, kind="coincident", alignment=1)]
            write(path, data)
            rep = self.pair[i+1]
            reply = json.loads(rep.read_bytes())
            reply["op"] = "batch"
            reply["request_sha256"] = sha256(path.read_bytes()).hexdigest()
            result = reply["result"]
            instance = dict(result["model"]["instances"][0], instance="Lever-2", fixed=False)
            result["model"]["instances"].append(instance)
            result["model"]["mates"].append(dict(name="Seat", type=0, alignment=1, error=0,
                                                warning=False, suppressed=False, sides=[a,b]))
            result["files"]["Rig.sldasm"] = str(i)*64
            result["reopened"] = True
            result["steps"] = [dict(op="add", name="Seat", index=0, status="OK", elapsed_ms=1)]
            result["metrics"]["calls"].update(ForceRebuild3=1, CreateMate=1, Save3=1, OpenDoc6=4)
            result["metrics"]["rebuilds"] = 1
            write(rep, reply)
        self.assertEqual(compare_live([self.pair])["action"], "batch")
        self.change(3, ("result","model","mates",0,"flip"), True)
        with self.assertRaises(ValueError):
            compare_live([self.pair])
        self.change(1, ("result","model","mates",0,"flip"), True)
        self.change(3, ("result","steps",0,"name"), "SomethingElse")
        with self.assertRaises(ValueError):
            compare_live([self.pair])
