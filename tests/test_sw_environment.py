"""Synthetic release metadata and monitor behavior. Never query real installs or sessions."""

from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from examples.sw import controlled
from mechrunbook import sw
from mechrunbook.sw import environment as env, mate_host
from mechrunbook.sw.mate_evidence import _edition

ROOT = Path(__file__).resolve().parents[1]


class Releases(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.versions = {}
        versions = patch.object(env, "_version", side_effect=self.versions.get)
        self.reader = versions.start()
        self.addCleanup(versions.stop)

    def install(self, name, exe, lib):
        folder = self.root/name
        app = folder/"SLDWORKS.exe"
        dll = folder/"api"/"redist"/"SolidWorks.Interop.sldworks.dll"
        dll.parent.mkdir(parents=True)
        for path, number in ((app, exe), (dll, lib)):
            path.write_bytes(b"not executable")
            self.versions[path] = number
        return app, dll

    def test_parallel_installations_and_explicit_path(self):
        a, _ = self.install("A", "31.5.0.42", "31.5.0.19")
        b, _ = self.install("B", "32.4.0.99", "32.4.0.99")
        c, _ = self.install("C", "36.2.1.55", "36.2.1.55")
        with patch.object(env, "_candidates", return_value=[a.parent, b.parent, c.parent, b.parent]):
            result = sw.probe()
        rows = result["candidates"]
        self.assertEqual([r["app"] for r in rows], [str(a), str(b), str(c)])
        self.assertEqual([r["year"] for r in rows], [2023, 2024, 2028])
        self.assertEqual([r["service_pack"] for r in rows], [5, 4, 2])
        self.assertEqual([r["recommended"] for r in rows], [True, True, False])
        self.assertEqual([r["exact_version_match"] for r in rows], [False, True, True])
        self.assertTrue(all(r["metadata_match"] for r in rows))
        self.assertFalse(result["live_ready"])
        self.assertEqual(result["recommended_versions"], ["2023 SP5", "2024 SP4"])
        with patch.object(env, "_candidates", side_effect=AssertionError("unexpected discovery")):
            self.assertEqual(sw.probe(b.parent)["candidates"], [rows[1]])
            self.assertEqual(sw.probe(b)["candidates"], [rows[1]])
            self.assertTrue(sw.probe(c)["available"])
            self.assertEqual(env.application(c)["year"], 2028)

    def test_version_mismatch_missing_and_unknown(self):
        a, b = self.install("misleading 2023", "32.4.0.1", "31.5.0.2")
        for version in ("31.5.0.2", "32.3.0.1"):
            self.versions[b] = version
            row = sw.probe(a)["candidates"][0]
            self.assertFalse(row["metadata_match"])
            self.assertEqual(row["interop_version"], version)
            self.assertEqual(env.application(a)["year"], 2024)
        b.unlink()
        row = sw.probe(a)["candidates"][0]
        self.assertFalse(row["interop_found"])
        self.assertIsNone(row["metadata_match"])
        for bad in (None, "", "32", "32.4.0", "0.0.0.0", "65536.0.0.1", "x.y.z.w"):
            with self.subTest(bad=bad):
                self.versions[a] = bad
                row = sw.probe(a)["candidates"][0]
                self.assertIsNone(row["recommended"])
                self.assertIsNone(row["year"])
                with self.assertRaisesRegex(ValueError, "settings year"):
                    env.application(a)
        with self.assertRaises(ValueError):
            env.application(self.root)
        with self.assertRaises(ValueError):
            sw.probe("//not-local/share/SLDWORKS.exe")

    def test_synthetic_registry(self):
        a, _ = self.install("A", "31.5.0.2", "31.5.0.1")
        b, _ = self.install("B", "32.4.0.3", "32.4.0.2")
        names = ["SOLIDWORKS 2023", "Other", "SOLIDWORKS 2022", "SolidWorks 2024"]

        def query(key, label):
            if not label:
                return f'"{a}"', 1
            if "2022" in key:
                raise OSError("one unavailable key")
            return ("%Folder%", 2) if "2024" in key else (str(a.parent), 1)

        registry = SimpleNamespace(KEY_READ=1, HKEY_LOCAL_MACHINE=0, REG_EXPAND_SZ=2,
            OpenKey=lambda root, key, reserved, access: nullcontext(key),
            QueryInfoKey=lambda key: (len(names),0,0), EnumKey=lambda key,i: names[i],
            QueryValueEx=query, ExpandEnvironmentStrings=lambda value: str(b.parent))
        self.assertEqual(list(env._registered(registry, 256)), [a.parent, a.parent, b.parent])

    def test_explicit_cli_never_falls_back(self):
        args = [sys.executable, "-B", "-S", "-X", "utf8", "-m", "mechrunbook", "sw", "probe"]
        app = self.root/"absent"/"SLDWORKS.exe"
        result = subprocess.run([*args,"--app",app], cwd=ROOT, capture_output=True, check=True, timeout=20)
        data = json.loads(result.stdout)
        self.assertEqual([r["app"] for r in data["candidates"]], [str(app)])
        self.assertFalse(data["available"] or data["live_ready"])
        for invalid in (["--app", self.root], ["--home", self.root, "--app", app]):
            self.assertEqual(subprocess.run(args+invalid, cwd=ROOT, capture_output=True, timeout=20).returncode, 2)

    def test_registry_and_event_scope(self):
        seen = []

        def open_key(parent, path):
            seen.append(path)
            return nullcontext(path)

        fake = SimpleNamespace(HKEY_CURRENT_USER=1, OpenKey=open_key,
            QueryInfoKey=lambda key: (1,1,0), EnumKey=lambda key,i:"addin",
            EnumValue=lambda key,i:("Units Type",3,1), QueryValueEx=lambda key,value:(0,1))
        with patch.dict(sys.modules, winreg=fake):
            settings = controlled.snapshot(2024)
        self.assertEqual(set(settings), {"AddInsStartup","General","Colors","Feature Colors"})
        base = "Software\\SolidWorks\\"
        self.assertEqual(seen[:2], [base+"AddInsStartup", "addin"])
        self.assertEqual(seen[2:], [base+"SOLIDWORKS 2024\\"+s for s in ("General","Colors","Feature Colors")])
        with self.assertRaises(ValueError):
            controlled.snapshot(None)
        with patch.dict(controlled.os.environ, {"SystemRoot":str(self.root)}), \
                patch.object(controlled.subprocess,"run") as run:
            run.return_value = SimpleNamespace(returncode=0,stderr=b"",stdout=b'{"year":2024}')
            self.assertEqual(controlled.query(controlled.now(),17,year=2024)["year"], 2024)
            self.assertEqual(run.call_args.args[0][-4:], ["-OwnerPID","17","-ReleaseYear","2024"])
            with self.assertRaisesRegex(ValueError, "monitor year"):
                controlled.query(controlled.now(),year=2025)

    def test_controlled_dry_run_uses_selected_executable(self):
        app, _ = self.install("selected", "32.4.0.2", "31.5.0.1")
        args = SimpleNamespace(job=app, validator=app, lab=app, template=None,
                               app=app, approved_local=False, sha256="h")
        pre = dict(status="VALIDATED", job_sha256="h",job_operation="inspect")
        with patch.object(controlled,"cli",return_value=(0,pre)) as cli, \
                patch.object(controlled,"snapshot",return_value={}) as settings, \
                patch.object(controlled,"query",return_value=dict(hits=[],cad_pids=[])) as query:
            code, data = controlled.controlled(args)
            self.assertEqual((code, data["status"], data["application"]["year"]), (0, "PREFLIGHT_ONLY", 2024))
            self.assertEqual(cli.call_count, 1)
            self.assertEqual(settings.call_args_list, [call(2024)])
            self.assertEqual(query.call_args.kwargs, {"year":2024})
            self.versions[app] = None
            with self.assertRaisesRegex(ValueError, "settings year"):
                controlled.controlled(args)
            self.assertEqual(query.call_count, 1)
            self.assertEqual(settings.call_count, 1)

    def test_missing_post_release_keeps_observations_but_cannot_certify(self):
        app, _ = self.install("demo", "32.4.0.2", "32.4.0.2")
        job = self.root/"job"/"job.json"
        args = SimpleNamespace(job=job, validator=app, lab=app, template=None, out=self.root/"session",
                               app=app, approved_local=True, sha256="h")
        pre = dict(status="VALIDATED", job_sha256="h", job_operation="inspect")
        logs = dict(year=2024,hits=[],cad_pids=[],through=(controlled.now()+timedelta(seconds=19)).isoformat())
        with patch.object(controlled,"cli",side_effect=[(0,pre),(3,{})]), \
                patch.object(controlled,"application",side_effect=[env.application(app), ValueError("unknown")]), \
                patch.object(controlled.time,"sleep"), \
                patch.object(controlled,"snapshot",return_value={}) as settings, \
                patch.object(controlled,"query",return_value=logs) as query:
            with self.assertRaisesRegex(ValueError,"follow-up failed"):
                controlled.controlled(args)
        self.assertEqual(settings.call_args_list,[call(2024),call(2024)])
        self.assertEqual([c.kwargs["year"] for c in query.call_args_list],[2024,2024])
        post = json.loads((args.out/"after.json").read_bytes())
        self.assertEqual(post["logs"], logs)
        for field in ("application","selected_unchanged","events_clean"):
            self.assertIsNone(post[field])
        self.assertFalse((args.out/"monitor.json").exists())

    def test_mates_uses_same_edition_before_and_after(self):
        app, _ = self.install("chosen", "35.1.0.2", "35.1.0.2")
        lab, validator, template = [self.root/name for name in ("MateLab.exe","MateCheck.exe","a.asmdot")]
        for path in (lab, validator, template):
            path.write_bytes(b"synthetic")
        job = self.root/"job"/"job.json"
        target = self.root/"s"
        start = datetime.now(timezone.utc)
        monitor = dict(now=lambda:start, application=env.application, snapshot=Mock(return_value={}),
                       query=Mock(return_value=dict(year=2027,hits=[],cad_pids=[])))
        with patch.object(mate_host,"_job",return_value=(job,dict(parts=[]),"h")), \
                patch.object(mate_host,"mate_validate",return_value=dict(job_sha256="h",generated=0)), \
                patch.object(mate_host.runpy,"run_path",return_value=monitor), \
                patch.object(mate_host,"_invoke",return_value=(3,{})), \
                patch.object(mate_host.time,"sleep"), \
                patch.object(mate_host,"mate_audit",return_value=dict(job_sha256="h",status="UNVERIFIED")):
            mate_host.mate_execute(job,validator,lab=lab,app=app,assembly_template=template,
                                   sha256="h",out=target,expect_dof=1,approved_local=True)
        self.assertEqual(monitor["snapshot"].call_args_list, [call(2027),call(2027)])
        self.assertEqual(monitor["query"].call_args_list,
                         [call(start-timedelta(seconds=2),year=2027),call(start-timedelta(seconds=2),0,year=2027)])
        before = json.loads((target/"before.json").read_bytes())
        after = json.loads((target/"after.json").read_bytes())
        self.assertEqual(before["application"]["file_version"], "35.1.0.2")
        _edition(before,after)
        for override in (dict(application=None),dict(logs={}),dict(logs=dict(year=2024)),
                         dict(application=env.describe_version("35.1.0.1"))):
            with self.assertRaises(ValueError):
                _edition(before,dict(after,**override))
