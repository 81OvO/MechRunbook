"""SYNTHETIC data only. No interop, session discovery, process launch or CAD files."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mechrunbook.sw import mate_prepare, mate_audit, mate_execute, mate_resolve

EX = Path(__file__).resolve().parents[1]/"examples/sw/mates"


def write(path, obj):
    path.write_text(json.dumps(obj),encoding="utf-8")


def read(path):
    return json.loads(path.read_bytes())


class SyntheticMateEvidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.session = self.base/"session"
        self.lab = self.session/"lab"
        self.out = self.lab/"results"
        self.out.mkdir(parents=True)
        self.job = self.base/"job"/"job.json"

    def synthetic(self,case="rocker"):
        spec = read(EX/(case+".json"))
        op = spec["operation"]
        assemble = op=="assemble"
        digest = mate_prepare(spec,self.job.parent)["job_sha256"]
        common = dict(schema=1,job_sha256=digest)
        code = 3
        self.meta = dict(common, environment="controlled-local", engineering_release=False,
                         sw_exit_code=0, events="UNVERIFIED", settings="UNVERIFIED")
        lab = dict(self.meta, tool="sw.lab",status="UNVERIFIED",operation=op,
                   worker_exit_code=code,active_job_processes=0)
        write(self.lab/"lab.json",lab)
        write(self.session/"execute.json",lab)
        stamp = lambda n:f"2026-01-01T10:10:{n:02d}+00:00"
        write(self.lab/"worker.json", dict(self.meta,sw_pid=123,component="COMPONENT_FINISHED",
                                          sw_start=stamp(4),sw_exit=stamp(11)))
        logs = {"from":stamp(0),"through":stamp(3),"hits":[],"cad_pids":[],
                "channels":{"Application":{},"System":{}}}
        prefs = {k:dict(sha256="b"*64,count=1) for k in ("AddInsStartup","General","Colors","Feature Colors")}
        write(self.session/"before.json",dict(common, environment="controlled-local", expect_dof=int(assemble),
                                              preflight=logs,settings_before=prefs))
        write(self.session/"after.json",dict(schema=1,sw_pid=123,host_exit=3,host_returned=stamp(12),
                                            logs=dict(logs,through=stamp(30)),settings_after=prefs))
        names = [p["file"] for p in spec["parts"]]
        entry = spec["name"]+".SLDASM" if assemble else None
        if entry:
            names.append(entry)
        files = {}
        for folder in (("package","relocated") if assemble else ("model",)):
            root = self.out/folder
            root.mkdir()
            for file in names:
                data = b"synthetic evidence only "+file.encode()
                (root/file).write_bytes(data)
                files[file] = sha256(data).hexdigest()
        states = [dict(Id=b["id"],Name="Occurrence"+str(k),File=b["file"],Config="Default",
                       Fixed=k==0,Constraint=3 if k==0 else 2,Origin=b["origin_mm"], Rotation=b["rotation"])
                  for k,b in enumerate(spec["instances"])]
        catalog = dict(read(EX/"catalog.json"),**common)
        phases = ["inserted","catalog"]
        write(self.out/"catalog.json",catalog)
        write(self.out/"inserted.json",dict(common,instances=states,mates=[]))
        if assemble:
            phases.extend(["assembled","saved","reopened","rebuilt","interference"])
            mates = []
            for step,pair in zip(spec["mates"],mate_resolve(spec,catalog)["bindings"],strict=True):
                mates.append(dict(Id=step["id"],Kind=step["kind"],First=pair["a"]["instance"],
                                  Second=pair["b"]["instance"],KeyA=pair["a"]["key"],KeyB=pair["b"]["key"],
                                  Locked=False,Alignment=int(step["alignment"]=="opposed")))
            for k in phases[2:-1]:
                write(self.out/(k+".json"),dict(common,instances=states,mates=mates))
            write(self.out/"interference.json",dict(common,initial=0,relocated=0,full_travel_checked=False))
        write(self.out/"result.json",dict(common,records=[k+".json" for k in phases],files=files,open_warnings=dict.fromkeys(files,32),
              status="COMPONENT_FINISHED",operation=op,assembly=entry,relocated_reopen=assemble,
              instantaneous_dof=int(assemble),documents_remaining=0,initial_interferences=0 if assemble else None,
              client_drag_verified=False,engineering_release=False,exit="UNVERIFIED"))

    def audit(self):
        return mate_audit(self.job,self.session)

    def test_synthetic_never_releases(self):
        self.synthetic()
        result=self.audit()
        self.assertEqual((result["status"],result["instances"],result["mates"]),("UNVERIFIED",4,7))
        self.assertFalse(result["engineering_release"] or result["client_drag_verified"] or result["provenance_verified"])

    def test_open_warning_retained(self):
        self.synthetic()
        self.assertEqual(self.audit()["open_warnings"]["LongBar.SLDPRT"],32)
        p=self.out/"result.json"
        doc=read(p)
        doc["open_warnings"]["LongBar.SLDPRT"]=64
        write(p,doc)
        with self.assertRaisesRegex(ValueError,"open warning"):
            self.audit()

    def test_discovery(self):
        self.synthetic("discover")
        result=self.audit()
        self.assertIsNone(result["package"])
        self.assertFalse(result["relocated_reopen"])

    def test_independent_readback(self):
        self.synthetic()
        for phase in ("assembled","saved","reopened","rebuilt"):
            path = self.out/(phase+".json")
            orig = read(path)
            for mutate in (
                lambda x:x["mates"][0].update(First="Rocker"),
                lambda x:x["mates"][1].update(KeyB="different plane"),
                lambda x:x["mates"][0].update(Locked=True),
                lambda x:x["mates"].pop(),
                lambda x:x["instances"][2].update(Fixed=True),
                lambda x:x["instances"][3].update(Constraint=4),
                lambda x:x["instances"][2].update(Config="other"),
                lambda x:x["instances"][2]["Rotation"].__setitem__(0,0.2),
                lambda x:x["instances"][2]["Origin"].__setitem__(2,5.02),
            ):
                changed=deepcopy(orig)
                mutate(changed)
                write(path,changed)
                with self.subTest(phase=phase,change=mutate), self.assertRaises(ValueError):
                    self.audit()
            write(path,orig)

    def test_relocated_model_hash(self):
        self.synthetic()
        (self.out/"relocated"/"LongBar.SLDPRT").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"file changed"):
            self.audit()

    def test_shutdown_failure(self):
        self.synthetic()
        failure=dict(self.meta)
        for k in ("events","settings"):
            failure.pop(k)
        failure.update(operation="assemble",tool="sw.lab",status="ERROR",stage="shutdown",timed_out=False,
                       observed="2026-01-01T10:10:12+00:00",sw_pid=123,sw_exit_code=9,sw_exit_hex="0x00000009",
                       sw_start="2026-01-01T10:10:04+00:00",sw_exit="2026-01-01T10:10:11+00:00",
                       close_posted=True,component_complete=True,recorded_component="COMPONENT_FINISHED",
                       error=dict(type="InvalidDataException",message="nonzero SW exit code",hresult=1))
        write(self.lab/"worker-error.json",failure)
        result=self.audit()
        self.assertEqual((result["status"],result["shutdown"],result["sw_exit_code"]),("ERROR","FAILED",9))

        self.assertIsNone(result["open_warnings"])
        self.assertTrue(result["selected_settings_unchanged"])
        write(self.out/"failure.json",dict(schema=1,job_sha256=self.meta["job_sha256"],status="ERROR",
              stage="rebuild",error="first failure",open_warnings={"RockerDrive.SLDASM":32}))
        after=self.session/"after.json"
        doc=read(after)
        doc["logs"]["hits"]=[{"event":1000}]
        doc["settings_after"]["General"]={}
        write(after,doc)
        result=self.audit()
        self.assertEqual((result["component_error"],result["event_hits"],result["shutdown"]),
                         ("first failure",1,"FAILED"))
        self.assertEqual(result["open_warnings"],{"RockerDrive.SLDASM":32})
        self.assertIsNone(result["selected_settings_unchanged"])
        after.unlink()
        self.assertIsNone(self.audit()["event_hits"])

    def test_event_or_settings_mismatch(self):
        self.synthetic()
        p=self.session/"after.json"
        original=read(p)
        for bad in (dict(original,settings_after={}),dict(original,logs=dict(original["logs"],hits=[1000])),
                    dict(original,host_exit=2),dict(original,sw_pid=567),
                    dict(original,host_returned="2026-01-01T10:10:25+00:00")):
            write(p,bad)
            with self.assertRaises(ValueError):
                self.audit()

    def test_without_authorization(self):
        with patch("mechrunbook.sw.mate_host._invoke") as mock:
            with self.assertRaisesRegex(ValueError,"explicit authorization"):
                mate_execute(self.job,"",lab="",app="",assembly_template="",sha256="",out="",expect_dof=1)
            mock.assert_not_called()

    def test_execution_stops_before_monitoring(self):
        self.synthetic()
        with patch("mechrunbook.sw.mate_host._invoke") as mock, patch("runpy.run_path") as monitor:
            with self.assertRaisesRegex(ValueError,"SHA-256 mismatch"):
                mate_execute(self.job,"",lab="",app="",assembly_template="",sha256="0"*64,out="",expect_dof=1,
                             approved_local=True)
            mock.assert_not_called()
            monitor.assert_not_called()
