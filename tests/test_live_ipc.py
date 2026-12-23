"""Only the standalone fixture is ever compiled or started here. No vendor API."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from mechrunbook.sw import live, tools


ROOT = Path(__file__).resolve().parents[1]


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


class Gate(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.desc = dict(mode="addin", protocol=1, pid=111, started_utc_ticks=1,
                         pipe="MechLive_"+"a"*32, token="f"*64)
        self.session = write(self.root/"session.json", self.desc)
        self.req = write(self.root/"r.json", dict(op="query", body={}))

    def test_catalog(self):
        self.assertIn("live", tools()["tools"])

    def test_no_implicit_authorization(self):
        with patch("subprocess.run") as child:
            for flags in ({}, dict(controlled_local=True), dict(controlled_local=1, sha256="0"*64),
                          dict(sha256="0"*64), dict(controlled_local=True, sha256="f"*64)):
                with self.assertRaises(ValueError):
                    live(self.req, self.session, **flags)
            child.assert_not_called()

    def test_approved_request_cannot_change_backend_by_payload(self):
        write(self.req, dict(op="query", body={}, external="other.exe"))
        with self.assertRaises(ValueError):
            live(self.req, self.session, controlled_local=True, sha256="f"*64)

    def test_ambiguous_and_oversized_rejected(self):
        for data in [b'{"op":"query","op":"edit","body":{}}', b" "*1048577]:
            self.req.write_bytes(data)
            with self.assertRaises(ValueError):
                live(self.req, self.session)

    def test_session_scope(self):
        with patch("subprocess.run") as child:
            for field, value in (("pipe", r"\\host\pipe\other"), ("pid", True), ("token", None),
                                 ("mode", "other"), ("protocol", 2), ("started_utc_ticks", 0)):
                write(self.session, dict(self.desc, **{field: value}))
                with self.assertRaises(ValueError):
                    live(self.req, self.session)
            child.assert_not_called()

    def test_fixture_and_live_are_disjoint(self):
        with patch("subprocess.run") as child:
            write(self.session, dict(self.desc, mode="fixture"))
            with self.assertRaises(ValueError):
                live(self.req, self.session)
            write(self.req, dict(op="stats", body={}))
            for flags in (dict(controlled_local=True), dict(external="fake"), dict(sha256="f"*64),
                          dict(timeout_ms=1), dict(timeout_ms=600001), dict(timeout_ms=True)):
                with self.assertRaises(ValueError):
                    live(self.req, self.session, **flags)
            child.assert_not_called()


@unittest.skipUnless(os.name == "nt" and shutil.which("powershell") and
                     (Path(os.getenv("WINDIR", ""))/"Microsoft.NET/Framework64/v4.0.30319/csc.exe").is_file(),
                     "requires Windows PowerShell and .NET Framework x64")
class LocalPipe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name).resolve()
        build = cls.root/"out"
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-File", str(ROOT/"native/addin/Build.ps1"), "-Out", str(build)],
                       check=True, timeout=60, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        cls.exe = build/"MechLiveFixture.exe"
        cls.folder = cls.root/"fixture"
        cls.session = cls.folder/"session.json"
        cls.proc = subprocess.Popen([str(cls.exe), str(cls.folder)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
        cls.addClassCleanup(cls.finish)
        for _ in range(500):
            if cls.session.is_file():
                return
            if cls.proc.poll() is not None:
                raise AssertionError(cls.proc.stderr.read().decode(errors="replace"))
            time.sleep(.02)
        raise AssertionError("fixture did not publish its session")

    @classmethod
    def finish(cls):
        try:
            cls.proc.communicate(b"\n", timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.communicate()
            raise
        if cls.proc.returncode != 0 or cls.session.exists():
            raise AssertionError("unclean fixture shutdown")

    def send(self, op, body=None, timeout=5000, descriptor=None):
        path = write(self.root/(op+".json"), dict(op=op, body=body or {}))
        return live(path, descriptor or self.session, timeout_ms=timeout)

    def test_process_and_thread_persist_across_clients(self):
        body = {"gear": "杞磋疆", "payload": "a"*240000}
        a = self.send("echo", body)
        b = self.send("stats")
        self.assertEqual(a["result"]["echo"], body)
        self.assertEqual(a["session_pid"], self.proc.pid)
        self.assertEqual(a["session_pid"], b["session_pid"])
        self.assertEqual(a["result"]["thread"], b["result"]["thread"])
        self.assertEqual(a["result"]["sequence"]+1, b["result"]["sequence"])
        self.assertNotEqual(a["request_id"], b["request_id"])
        self.assertEqual(b["native_status"], "NOT_RUN")

    def test_reentry_and_other_thread_refused(self):
        data = self.send("reenter")["result"]
        self.assertIs(data["nested"], False)
        self.assertIs(data["other_thread"], False)

    def test_token_pid_and_start_time_binding(self):
        desc = json.loads(self.session.read_bytes())
        before = self.send("stats")["result"]["sequence"]
        for key, change in (("token", "0"*64), ("pid", os.getpid()),
                            ("started_utc_ticks", desc["started_utc_ticks"]+1)):
            file = write(self.root/"wrong.json", dict(desc, **{key: change}))
            result = self.send("echo", descriptor=file)
            self.assertEqual(result["status"], "ERROR")
        self.assertEqual(self.send("stats")["result"]["sequence"], before+1)

    def test_early_disconnect_is_bounded(self):
        log = self.folder/"server.jsonl"
        desc = json.loads(self.session.read_bytes())
        stale = write(self.root/"past.json", dict(desc, started_utc_ticks=desc["started_utc_ticks"]-1))
        before = self.send("stats")["result"]["sequence"]
        start = log.stat().st_size
        for _ in range(10):
            self.assertEqual(self.send("stats", descriptor=stale)["status"], "ERROR")
        time.sleep(.15)
        self.assertLess(log.stat().st_size-start, 4096)
        self.assertEqual(self.send("stats")["result"]["sequence"], before+1)

    def test_replay_blocked_by_server(self):
        # A second descriptor path bypasses create-only client logging. The
        # server still has to reject a previously dispatched request ID.
        other = write(self.root/"replay.json", json.loads(self.session.read_bytes()))
        with patch("secrets.token_hex", return_value="e"*32):
            first = self.send("stats")
            second = self.send("stats", descriptor=other)
        self.assertEqual(first["status"], "OK")
        self.assertIn("duplicate", second["result"]["error"])
        self.assertEqual(self.send("stats")["result"]["sequence"], first["result"]["sequence"]+1)

    def test_queue_timeout_is_never_executed(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            log = self.folder/"server.jsonl"
            offset = log.stat().st_size if log.exists() else 0
            first = pool.submit(self.send, "delay", {"ms": 850})
            start = time.monotonic()
            while time.monotonic()-start < 3:
                if log.exists() and any(b'"op":"delay"' in line and b'"stage":"started"' in line
                                        for line in log.read_bytes()[offset:].splitlines()):
                    break
                time.sleep(.01)
            second = self.send("echo", {"late": True}, timeout=200)
            self.assertEqual(second["status"], "ERROR")
            receipt = first.result()
        third = self.send("stats")
        self.assertEqual(third["result"]["sequence"], receipt["result"]["sequence"]+1)
        events = [json.loads(line) for line in log.read_bytes().splitlines()]
        self.assertFalse(any(e.get("id") == second["request_id"] and e["stage"] == "started" for e in events))

    def test_running_timeout_and_private_audit(self):
        result = self.send("delay", {"ms": 1500}, timeout=350)
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["outcome"], "unknown")
        journal = self.folder/("controller-"+result["request_id"]+".jsonl")
        self.assertNotIn(json.loads(self.session.read_bytes())["token"], journal.read_text())
        self.assertEqual(self.send("stats")["status"], "OK")

    def test_json_cli_exception_and_recovery(self):
        source = write(self.root/"fail.json", dict(op="fail", body={}))
        result = subprocess.run([sys.executable, "-B", "-m", "mechrunbook", "sw", "live", str(source),
                                 "--session", str(self.session)], capture_output=True, cwd=ROOT, timeout=30)
        self.assertEqual(result.returncode, 2)
        receipt = json.loads(result.stdout)
        self.assertIn("Fixture error", receipt["result"]["error"])
        self.assertEqual(self.send("stats")["status"], "OK")
