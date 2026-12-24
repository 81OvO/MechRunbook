"""Offline mechanical checks with synthetic transforms and deliberately bad records."""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import runpy
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
AUDIT = runpy.run_path(str(ROOT/"examples/sw/axis/audit.py"))
RUN = runpy.run_path(str(ROOT/"examples/sw/advanced/run.py"))
AX = "ServoAxis.SLDASM"


def transform(deg, mm, x=0):
    c = math.cos(math.radians(deg))
    s = math.sin(math.radians(deg))
    return [c, s, 0, -s, c, 0, 0, 0, 1, x/1000, 0, mm/1000, 1, 0, 0, 0]


def followers(angle, dx):
    return [dict(id=name+"-1", pose=transform(angle, z), travel_mm=0, rotation_error_deg=0)
            for name, z in (("Coupling", -24), ("MotorShaft", -86))] + [
                dict(id=name, pose=transform(0, z+dx, x), travel_mm=dx, rotation_error_deg=0)
                for name, z, x in (("Table-1", 83, 0), ("Slider-1", 89, -42), ("Slider-2", 89, 42))]


def traces(lead):
    return [dict(file=AX, segment=n, step=s, input_pose=transform(a,12), output_pose=transform(0,100+lead*a/360),
                 theta=a, response=lead*a/360, signedError=0, leak_deg=0)
            for (n,s),a in zip(AUDIT["STEPS"],(0,5,12,20,27,27,27,23,15,7,0,0,0))]


def stop_records(lead=4, initial=0., upper=65.):
    hits, rows = [], []
    for sign, start, target in [(1, initial, 80), (-1, upper, -80)]:
        hits.append(dict(direction=sign, start=start, target=target, ok=True, name="Table-1"))
        count = math.ceil(2*abs(target-start))
        commands = [("held_"+str(k), start+(target-start)*k/count) for k in range(1, count+1)
                    if k % 20 == 0 or k == count]
        for stage, command in commands+[("released", target), ("rebuilt", target)]:
            dx = max(-65, min(upper, command))
            a = math.remainder(dx*360/lead, 360)
            rows.append(dict(direction=sign, stage=stage, command_mm=command, travel_mm=dx, angle_deg=a,
                             screw=transform(a,12), nut=transform(0,100+dx), train=followers(a,dx),
                             phase_error_deg=0, leak_deg=0))
    return rows, hits


def variant_records(previous, lead):
    events = []
    name = "D1@MR_Lead@ServoAxis.Assembly"

    def add(stage, **details):
        events.append(dict(stage="axis_"+stage, details=details))

    def read(phase, pitch):
        add("lead", phase=phase, RevolutionType=1, Reverse=False, RevolutionVal=pitch/1000,
            dims=[dict(FullName=name, SystemValue=pitch/1000)])

    read("before_variant", previous)
    for file in ("BallScrew.SLDPRT", AX):
        add("open_edit", file=file, e=0, w=32 if file == AX else 0)
        if file == AX:
            read("pre_edit", previous)
            read("pre_dimension", previous)
            add("dim_set", status=0, FullName=name, SystemValue=lead/1000)
            read("written", lead)
        add("property", key="MR_Lead_mm", code=0, value=str(lead), raw=str(lead), resolved=str(lead), linked=False)
        add("save_edit", file=file, original=checksum(file), ok=True, e=0, w=0)
    for phase in ("after_variant", "reopened", "after_motion"):
        read(phase, lead)
    return dict(previous_lead_mm_rev=previous, lead_mm_rev=lead), events


def checksum(s):
    return hashlib.sha256(s.encode()).hexdigest()


def synthetic_inventory(names):
    return {name: checksum(name) for name in names}


FOLDER = PureWindowsPath(r"D:\trial\lab\models")
BASE = AUDIT["MODELS"]
DRAWINGS = AUDIT["DRAWINGS"]
ALL = AUDIT["COMPLETE"]


def source_records(mode):
    read_only = mode in AUDIT["READ_ONLY"]
    source = synthetic_inventory(ALL if mode != "update" else BASE | DRAWINGS)
    copied = {k: h for k, h in source.items() if read_only or k not in AUDIT["PDFS"]}
    before = dict(source_sha256=source)
    data = dict(operation=mode, sha256=copied.copy())
    trace = dict(axis_copy=[dict(source=r"D:\input\lab\models", includePdf=read_only, artifacts=copied)],
                 axis_instance=[dict(file=str(FOLDER/AX), model=str(FOLDER/AX))])
    if mode == "variant":
        edits = ["BallScrew.SLDPRT", AX]
        data["incremental_edit"] = dict(before=copied.copy(), changed=edits)
        trace["axis_save_edit"] = [dict(file=k, original=copied[k], ok=True, e=0, w=0) for k in edits]
        data["sha256"].update({k: checksum("new "+k) for k in edits})
    if mode == "update":
        trace["axis_drawing_update"] = [dict(drw=k, original=copied[k], saved=True, e=0, w=0) for k in DRAWINGS]
        data["sha256"].update({k: checksum("new "+k) for k in ALL-BASE})
    return data, before, trace


def drawing_records():
    data = dict(operation="inspect-drawings", sha256=synthetic_inventory(ALL), axis_drawings_verify=[])
    events = []

    def add(stage, **kw):
        events.append(dict(stage="axis_"+stage, details=kw))

    for part, file in ((True, "BallScrew.SLDPRT"), (False, AX)):
        stem = file.partition(".")[0]
        drw, pdf = stem+".SLDDRW", stem+".pdf"
        add("drawing_start", file=file, drw=drw, pdf=pdf, mode="verify", leadMm=4)
        start = len(events)
        loaded = [str(FOLDER/n) for n in sorted(({file} if part else BASE) | {drw})]
        add("sheet", phase="reopened", file=file, loaded=loaded, props=[8,12,1,1 if part else 2,1,.42,.297,1],
            LengthUnit=0, views=4, CustomPropertyView="front")
        notes = [dict(text="MR-P01" if part else "MR-A01", source='$PRP:"MR_DrawingNo"'),
                 dict(text="滚珠丝杠" if part else "伺服直线模组", source='$PRP:"MR_DrawingName"'),
                 dict(text="1:1" if part else "1:2", source='$PRP:"SW-图纸比例(Sheet Scale)"'),
                 dict(text="导程 4 mm/转", source='导程 $PRPSHEET:"MR_Lead_mm" mm/转'),
                 dict(text="材料及公差未定，禁止据此加工。", source="")]
        mass = .396 if part else 4.418
        notes.append(dict(text=str(mass), source='$PRPSHEET:"质量"'))
        add("title_mass", file=file, total=mass-.0003, titleMass=mass, instances=1 if part else 13,
            source='$PRPSHEET:"质量"')
        add("sheet_notes", phase="reopened", file=file, leadMm=4, raw="4", resolved="4",
            evaluated=True, linked=False, notes=notes)
        add("section_hatches", file=file, phase="reopened", types=[2]*(1 if part else 14))
        for i, name in enumerate(("front", "side", "iso", "section")):
            cut = dict(label="A", partial=False, auto_hatch=True, hatches=1 if part else 14,
                       line=[0,-.061,0,0,-.048,0,0,.055,0,0,.042,0]) if i == 3 else None
            scale = (1/3 if part else .25) if i == 2 else (1 if part else .5)
            add("sheet_view", name=name, orientation=name, type=2 if cut else 7, scale=scale,
                loaded_model=str(FOLDER/file), reference=str(FOLDER/file), visible=True, stale=False,
                box=[.03+.08*i,.12,.09+.08*i,.17], cut=cut, bom_link=not part and i in (1,3), bom_name="BOM")
        for end, group in [(True, [16,24] if part else [120]), (False, [4,26,246] if part else [318])]:
            for value in group:
                add("sheet_dimension", view="front" if end else "side", FullName="D"+str(value), mm=value,
                    overridden=False, dangling=False, Type2=6 if part and end else 2, attachments=2 if part and not end else 1)
        if not part:
            add("sheet_bom", Name="BOM", cols=[202,201,0,203], RowCount=12, TableType=1, AnchorType=1,
                position=[.286,.247,0], widths=[.015,.047,.026,.015], heights=[.0075]*12, property="MR_Lead_mm")
            add("sheet_bom_cells", i=0, count=0, cells=["序号","零件代号","导程 / mm","数量"])
            for i, leaf in enumerate(sorted(k for k in BASE if k.endswith(".SLDPRT")), 1):
                code, n = leaf.split(".")[0], str(i)
                parts = [dict(instance=k, path=str(FOLDER/v)) for k,v in AUDIT["OCCURRENCES"].items() if v == leaf]
                row = dict(i=i, count=len(parts), number=n, partNumber=code,
                           cells=[n,code,"4" if code=="BallScrew" else "",str(len(parts))])
                add("sheet_bom_cells", **row)
                add("sheet_bom_row", components=parts, **row)
                add("sheet_balloon", number=n, text=n, style=2, attachments=1, linked=True, dangling=False,
                    view="side", targets=[str(FOLDER/leaf)])
        audit = AUDIT["sheet_trace"](events[start:], file, drw, "reopened", FOLDER, 4)
        data["axis_drawings_verify"].append(dict(model=file, drw=drw, pdf=pdf, sha256=data["sha256"][drw],
                                                 pdf_sha256=data["sha256"][pdf], audit=copy.deepcopy(audit)))
    add("drawing_findings", mode="verify", issues=[])
    return data, events


def probe_evidence(warning):
    """Synthetic single-operation records for testing the offline reader."""
    t = "2025-01-01T00:00:00Z"
    job = "MR_"+"b"*32
    owner = dict(pid=30, started_utc_ticks=5, job=job, dry_run=False)
    request = dict(mode="probe", lead_mm_rev=4)
    hashes = [checksum(str(i)) for i in range(5)]
    code = 2 if warning else 3
    common = dict(sw_pid=30, job=job, axis_mode="probe", lead_mm_rev=4, load_mode="none", dry_run=False,
                  sw_exit_code=-1073741819 if warning else 0, sw_exit_hex="0xC0000005" if warning else "0x00000000",
                  template_sha256=hashes[2:], window_thread_id=40, exit_mode="wm", sw_wait_result=0,
                  sw_exit_reason="signaled_and_timed", sw_exit_confirmed=True, sw_exit_utc=t, started=t, finished=t,
                  session_before_close=False, session_removed=True, close_posted=True, component_complete=True,
                  documents_closed=True, save_reopen_verified=True, status="ERROR" if warning else "UNVERIFIED",
                  sw_arguments=["/r","/b","/ForceSoftwareOGL"], sw_command_line="synthetic")
    w = dict(common, pid=20, stage="exit_observed" if warning else "complete", load_code=None, unload_code=None,
             frame=100, sw_visible=True, sw_start_utc=t, sw_started_utc_ticks=5)
    s = dict(common, pid=10, owner=owner, worker_pid=20, worker_exit_confirmed=True, worker_exit_code=code,
             worker_exit_hex=f"0x{code:08X}", worker_wait_result=0, worker_exit_reason="signaled_and_timed",
             job_empty=True, worker_start_utc=t, worker_exit_utc=t, native_component_passed=not warning)
    if warning:
        for record, msg in ((s, "private worker failed"), (w, "nonzero application exit")):
            record["error"] = dict(type="InvalidDataException", message=msg, hresult=-2146233087)
    else:
        s["bytes_unchanged"] = w["bytes_unchanged"] = True
    log = {"from":"2024-12-31T23:59:58Z", "through":t, "year":2023, "hits":[], "cad_pids":[],
           "channels":{name:dict(ids=ids, oldest="2024-12-31T20:00:00Z", examined=0)
                       for name, ids in (("Application",[1000,1001,1002,1023,1026]),("System",[26]))}}
    before = dict(axis="probe", lead_mm=4, application={"year":2023}, hashes=hashes, observed=log, registered=False,
                  preferences={"General":{}}, source_sha256={})
    after = dict(pid=30, preferences={"General":{}}, logs=copy.deepcopy(log), checks=dict(no_incident=True, no_cad=True,
                 same_settings=True, unregistered=True, unchanged=True, no_session=True))
    files = synthetic_inventory([AX, "BallScrew.SLDPRT", "DriveBearing.SLDPRT", "BallNut.SLDPRT"])
    data = dict(operation="probe", requested_lead_mm_rev=4, sha256=files,
                manual_drag_verified=False, engineering_release=False)
    data[AX+"_motion"] = traces(4)
    records = {"lab/worker":w, "lab/supervisor":s, "before":before, "after":after, "lab/results":data,
               "lab/owner":owner, "lab/ready":dict(details=request, stage="ready", sw_pid=30, session=None,
                                                  dry_run=False, utc=t)}
    for phase in ("startup", "pre_shutdown", "pre_close"):
        records["lab/modules-"+phase] = dict(phase=phase, frame=100, started_utc_ticks=5, pid=30, utc=t,
                                             window_thread_id=40, names=["SLDWORKS.exe"])
    events = []

    def add(name, details=None):
        events.append(dict(stage=name, details=details, utc=t, offset_ms=len(events)))

    add("private_worker")
    add("spawning", "synthetic")
    add("spawned", owner)
    add("rot_identity", {"pid":30})
    add("rot_bound", {"pid":30})
    add("verified_window", dict(pid=30, window_thread_id=40, sw_visible=True))
    add("modules_startup", {"count":1})
    add("ready", request)
    for file in files:
        if file != AX:
            add("save_request", file)
            add("save", dict(file=file, ok=True, e=0, w=0))
    for file in files:
        if file != AX:
            add("open_request", file)
            add("open", dict(file=file, e=0, w=0))
            add("rebuild", dict(doc=file, ok=True, pending=0))
    pitch = dict(RevolutionType=1, Reverse=False, RevolutionVal=.004)
    add("axis_create_lead", pitch)
    add("save_request", AX)
    add("save", dict(file=AX, ok=True, e=0, w=0))
    add("open_request", AX)
    add("open", dict(file=AX, e=0, w=32))
    add("rebuild", dict(doc=AX, ok=True, pending=0))
    add("axis_lead", dict(pitch, phase="reopened"))
    add("view_window", dict(frame=100, hwnd=101, tid=40, owner=30, pid=30, frameThread=40, ownFrame=30,
                            child=True, sized=True, rect=[0,0,800,600]))
    add("viewport", dict(file=AX, pid=30, tid=40, rect=[0,0,800,600], c=[400,300,0], scale=1, px=32,
                         xAxis=[720,300,0], yAxis=[400,-20,0]))
    for row in traces(4):
        if row["step"] == "held_5":
            add("hit", dict(ok=True, name="BallScrew-1", input="BallScrew-1", file=AX, xy=[400,124]))
        if row["step"] == "rebuilt":
            add("rebuild", dict(doc=AX, ok=True, pending=0))
        add("viewport_sample", row)
    add("close_doc", {"title":AX})
    add("modules_pre_shutdown", {"count":1})
    for stage in ("preclose_settle", "preclose_settle_done", "shutdown_guard"):
        add(stage)
    add("modules_pre_close", {"count":1})
    add("close_request")
    add("wait_exit")
    add("exit_observed", dict(exited=True, removed=True))
    if not warning:
        add("complete")
    return records, events


class FunctionalExitTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root/"lab/models").mkdir(parents=True)

    def store(self, records, events):
        s = records["lab/supervisor"]
        records["execute"] = dict(code=s["worker_exit_code"], stdout=json.dumps(s), stderr="")
        for key, obj in records.items():
            (self.root/(key+".json")).write_text(json.dumps(obj), encoding="utf-8")
        for name in records["lab/results"]["sha256"]:
            (self.root/"lab/models"/name).write_bytes(name.encode())
        (self.root/"lab/events.jsonl").write_text("".join(json.dumps(e)+"\n" for e in events), encoding="utf-8")

    def test_warning_preserves_strict_rejection(self):
        self.store(*probe_evidence(True))
        snapshot = {p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = AUDIT["audit_functional"](self.root)
        self.assertEqual((result["functional_status"], result["exit_status"], result["sw_exit_hex"]),
                         ("PASS", "WARNING", "0xC0000005"))
        self.assertEqual(result["supervisor_exit_code"], 2)
        self.assertFalse(result["strict_receipt"])
        with self.assertRaises(ValueError):
            AUDIT["audit"](self.root)
        with self.assertRaises((ValueError, RuntimeError)):
            RUN["checked_parent"](self.root, AUDIT)
        self.assertEqual(snapshot, {p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_clean_session_still_requires_receipt(self):
        self.store(*probe_evidence(False))
        with self.assertRaises(FileNotFoundError):
            AUDIT["audit_functional"](self.root)
        receipt = dict(native_examples_verified=True, evidence_sha256=AUDIT["digest"](self.root/"lab/results.json"))
        (self.root/"checked.json").write_text(json.dumps(receipt), encoding="utf-8")
        result = AUDIT["audit_functional"](self.root)
        self.assertEqual(result["exit_status"], "PASS")
        self.assertTrue(result["strict_receipt"])
        self.assertEqual(result["motion"], AUDIT["audit"](self.root)["motion"])

    def test_reject_unrelated_failures(self):
        for name, key, value in (
                ("lab/supervisor", "job_empty", False), ("lab/supervisor", "worker_pid", 25),
                ("lab/worker", "component_complete", False), ("lab/worker", "documents_closed", False),
                ("lab/worker", "operation_error", {"message":"write failed"}), ("lab/worker", "stage", "failure"),
                ("lab/worker", "bytes_unchanged", False), ("lab/worker", "sw_exit_confirmed", False),
                ("lab/worker", "error", {"message":"unrelated"}), ("lab/worker", "load_mode", "addin"),
                ("lab/modules-pre_close", "names", ["MechRunbook.Addin.dll"]), ("lab/modules-startup", "pid", 31),
                ("after", "preferences", {"General":{"changed":True}}), ("after", "pid", 40),
                ("before", "registered", True), ("before", "hashes", ["0"*64]*5)):
            with self.subTest(record=name, field=key):
                records, events = probe_evidence(True)
                records[name][key] = value
                self.store(records, events)
                with self.assertRaises(ValueError):
                    AUDIT["audit_functional"](self.root)

    def test_document_viewport_and_timeline(self):
        for tag, field, value in (
                ("open","e",4), ("open","w",8192), ("open","file",AX), ("save","ok",False),
                ("rebuild","ok",False), ("rebuild","pending",2), ("rebuild","doc","different.sldasm"),
                ("view_window","pid",10), ("view_window","owner",10), ("view_window","child",False),
                ("view_window","frame",999), ("view_window","frameThread",99), ("view_window","ownFrame",10),
                ("viewport","pid",20), ("viewport","tid",15), ("viewport","rect",[0,0,600,400]),
                ("viewport","scale",0), ("hit","xy",[5000,50])):
            with self.subTest(tag=tag, field=field):
                records, events = probe_evidence(True)
                next(e["details"] for e in events if e["stage"] == tag)[field] = value
                self.store(records, events)
                with self.assertRaises(ValueError):
                    AUDIT["audit_functional"](self.root)
        for case in ("viewport", "open_request", "rebuild", "released", "wait_exit", "Application", "System"):
            with self.subTest(case=case):
                records, events = probe_evidence(True)
                if case in ("Application", "System"):
                    log = records["after"]["logs"]
                    log["channels"][case]["oldest"] = log["through"]
                elif case == "wait_exit":
                    next(e for e in events if e["stage"] == case)["utc"] = "2025-01-01T00:00:01Z"
                elif case == "released":
                    i = next(i for i,e in enumerate(events)
                             if e["stage"]=="viewport_sample" and e["details"]["step"]=="released")
                    events.pop(i+1)
                else:
                    events.remove(next(e for e in events if e["stage"] == case))
                self.store(records, events)
                with self.assertRaises(ValueError):
                    AUDIT["audit_functional"](self.root)

    def test_reject_changed_operation_and_exit(self):
        for case in ("exit", "early", "incident", "inputs", "models", "trace", "order"):
            with self.subTest(case=case):
                records, events = probe_evidence(True)
                if case == "exit":
                    for key in ("lab/worker", "lab/supervisor"):
                        records[key].update(sw_exit_code=-1073740940, sw_exit_hex="0xC0000374")
                elif case == "early":
                    for key in ("lab/worker", "lab/supervisor"):
                        records[key]["sw_exit_utc"] = "2024-12-31T23:59:59Z"
                elif case == "incident":
                    records["after"]["logs"]["hits"] = ["incident"]
                elif case == "inputs":
                    records["after"]["checks"]["unchanged"] = False
                elif case == "models":
                    records["lab/results"]["sha256"][AX] = checksum("altered")
                elif case == "trace":
                    next(e for e in events if e["stage"] == "viewport_sample")["details"]["theta"] = 1
                else:
                    events[-3]["stage"] = "failure"
                self.store(records, events)
                with self.assertRaises(ValueError):
                    AUDIT["audit_functional"](self.root)


class AxisEvidenceTest(unittest.TestCase):
    def test_update_pair(self):
        # Synthetic file contents and upstream summaries exercise the join independently
        # of the CAD trajectories. The actual parent auditor is tested separately.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            a = argparse.Namespace(axis="update", controlled_local=True, lead_mm=7.5, out=root/"out",
                                   source=root/"variant", drawings_from=root/"sheets")
            api = RUN["axis_audit"]()
            original = synthetic_inventory(BASE)

            def parent(folder, names, operation, pitch):
                lab = folder/"lab"
                models = lab/"models"
                models.mkdir(parents=True)
                for name in names:
                    changed = operation == "variant" and name in (AX, "BallScrew.SLDPRT")
                    (models/name).write_bytes((("new " if changed else "")+name).encode())
                for file in ("before.json", "after.json", "checked.json", "lab/events.jsonl",
                             "lab/supervisor.json", "lab/worker.json"):
                    (folder/file).write_text("{}", encoding="utf-8")
                data = dict(operation=operation, requested_lead_mm_rev=pitch, sha256=api["inventory"](models))
                if operation == "variant":
                    data["incremental_edit"] = dict(previous_lead_mm_rev=3, lead_mm_rev=pitch, before=original)
                else:
                    data["axis_drawings_verify"] = []
                (lab/"results.json").write_text(json.dumps(data), encoding="utf-8")

            parent(a.source, BASE, "variant", 7.5)
            parent(a.drawings_from, ALL, "verify", 3)
            # With the production checker, placeholder evidence must stop before staging.
            with self.assertRaises(ValueError):
                RUN["axis_args"](a)
            self.assertFalse(a.out.exists())

            def summary(folder):
                data = RUN["read"](folder/"lab/results.json")
                return dict(operation=data["operation"], requested_mm_rev=data["requested_lead_mm_rev"])

            with patch.dict(RUN["axis_args"].__globals__, axis_audit=lambda: dict(api, audit=summary)):
                for mode in ("draw", "verify", "variant", "inspect-drawings", "build", "probe"):
                    with self.assertRaises(ValueError):
                        RUN["axis_args"](argparse.Namespace(**{**vars(a), "axis": mode}))
                for key, value in (("source", None), ("lead_mm", 3), ("drawings_from", a.source),
                                   ("out", a.source/"nested"), ("intake", root/"mixed")):
                    with self.assertRaises(ValueError):
                        RUN["axis_args"](argparse.Namespace(**{**vars(a), key: value}))
                parents = {}
                args, hashes = RUN["axis_args"](a, parents)
                stage = a.out/"paired-input"
                self.assertEqual(args[-2:], ["--source", str(stage)])
                self.assertEqual(set(hashes), BASE | DRAWINGS)
                self.assertEqual(hashes[AX], checksum("new "+AX))
                self.assertEqual(hashes["ServoAxis.SLDDRW"], checksum("ServoAxis.SLDDRW"))
                self.assertFalse(a.out.exists())
                # A different baseline, even for just one of the 13 parts/assemblies, must fail.
                model = a.drawings_from/"lab/models/GuideRail.SLDPRT"
                result = a.drawings_from/"lab/results.json"
                old = result.read_bytes()
                obj = json.loads(old)
                model.write_bytes(b"other guide")
                with self.assertRaises(ValueError):
                    RUN["axis_args"](a)
                obj["sha256"][model.name] = AUDIT["digest"](model)
                result.write_text(json.dumps(obj), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "exact models"):
                    RUN["axis_args"](a)
                model.write_bytes(model.name.encode())
                obj = json.loads(old)
                obj["requested_lead_mm_rev"] = 2.5
                result.write_text(json.dumps(obj), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "exact models"):
                    RUN["axis_args"](a)
                result.write_bytes(old)
                a.out.mkdir()
                RUN["stage_pair"](parents, stage, hashes)
                self.assertEqual(api["inventory"](stage), hashes)
                self.assertTrue(all(RUN["paired_checks"](parents, stage, hashes).values()))
                for folder, name, key in ((stage, AX, "source_unchanged"),
                        (model.parent, model.name, "drawings_parent_unchanged"),
                        (a.source, "lab/events.jsonl", "variant_parent_unchanged")):
                    file = folder/name
                    contents = file.read_bytes()
                    file.write_bytes(b"modified")
                    checks = RUN["paired_checks"](parents, stage, hashes)
                    self.assertEqual([k for k, v in checks.items() if not v], [key])
                    file.write_bytes(contents)

    def test_two_source_audit(self):
        records = synthetic_inventory(["before.json", "after.json", "checked.json", "lab/supervisor.json",
                                      "lab/worker.json", "lab/events.jsonl", "lab/results.json"])
        old = synthetic_inventory(ALL)
        variant = synthetic_inventory(BASE)
        variant.update({k: checksum("new "+k) for k in [AX, "BallScrew.SLDPRT"]})
        parents = {"variant": dict(run=r"D:\new", operation="variant", files=variant,
                                   evidence_sha256=records, lead_mm=5),
                   "drawings": dict(run=r"D:\old", operation="verify", files=old,
                                    evidence_sha256=records.copy(), lead_mm=4)}
        before = dict(axis="update", paired_parents=parents,
                      source_sha256={**variant, **{k: old[k] for k in DRAWINGS}})
        checks = dict(variant_parent_unchanged=True, drawings_parent_unchanged=True)
        AUDIT["check_pair"](before, checks, 5)
        for item, field, value in [(parents["variant"], "lead_mm", 4), (parents["drawings"], "operation", "variant"),
                                   (old, "ServoAxis.SLDDRW", checksum("old")), (checks, "variant_parent_unchanged", False),
                                   (records, "before.json", "invalid"), (before, "axis", "verify")]:
            prev = item[field]
            item[field] = value
            with self.assertRaises(ValueError):
                AUDIT["check_pair"](before, checks, 5)
            item[field] = prev

    def test_failed_run_has_no_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)/"lab"
            lab.mkdir()
            for exit_code in (-1073741819, -1073740940, 0):
                failed = dict(sw_exit_code=exit_code, sw_exit_hex=f"0x{exit_code & 0xffffffff:08X}",
                              worker_exit_code=2, native_component_passed=False)
                for name in ("worker.json", "supervisor.json"):
                    (lab/name).write_text(json.dumps(failed), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "failed native run"):
                    AUDIT["session"](lab.parent)

    def test_source_receipts(self):
        def check(records):
            data, before, trace = records
            AUDIT["check_source"](data, before, {"source_unchanged":True}, lambda k: trace.get(k, []))

        for mode in ("variant", "update", "verify", "inspect-drawings"):
            records = source_records(mode)
            check(records)
            for field in ("before", "copy", "bytes", "path", "same"):
                with self.subTest(mode=mode, field=field):
                    data, before, trace = copy.deepcopy(records)
                    if field == "before":
                        before["source_sha256"][AX] = checksum("other source")
                    elif field == "copy":
                        trace["axis_copy"][0]["artifacts"][AX] = checksum("wrong copy")
                    elif field == "bytes":
                        data["sha256"]["GuideRail.SLDPRT"] = checksum("edited")
                    elif field == "same":
                        trace["axis_copy"][0]["source"] = str(FOLDER)
                    else:
                        trace["axis_instance"][0]["file"] = str(PureWindowsPath(r"D:\wrong\lab\models")/AX)
                    with self.assertRaises(ValueError):
                        check((data, before, trace))
        records = source_records("variant")
        records[0]["incremental_edit"]["before"][AX] = checksum("replaced")
        with self.assertRaises(ValueError):
            check(records)
        records = source_records("update")
        records[2]["axis_drawing_update"][0]["original"] = checksum("new")
        with self.assertRaises(ValueError):
            check(records)
        records = source_records("update")
        records[0]["sha256"]["BallScrew.SLDDRW"] = records[1]["source_sha256"]["BallScrew.SLDDRW"]
        with self.assertRaises(ValueError):
            check(records)
        records = source_records("update")
        records[0]["sha256"][AX] = checksum("replaced assembly")
        with self.assertRaises(ValueError):
            check(records)
        records = source_records("verify")
        records[2]["axis_publish"] = [dict(pdf="BallScrew.pdf")]
        with self.assertRaises(ValueError):
            check(records)

    def test_recorded_paths(self):
        for path in (r"models\ServoAxis.SLDASM", r"D:\trial\..\lab\models\Test", r"\\server\data\models\x",
                     r"C:\x\lab\models\file:stream", r"C:\x\lab\models\.\y"):
            with self.assertRaises(ValueError):
                AUDIT["original"](path)

    def test_reconstructed_sheets(self):
        data, events = drawing_records()
        self.assertEqual(AUDIT["drawings"](data, 4, events)["balloons"], 11)
        for tag, field, value in (
                ("section_hatches", "types", [1]),
                ("title_mass", "instances", 2),
                ("title_mass", "total", .394),
                ("title_mass", "titleMass", .395),
                ("sheet", "CustomPropertyView", "iso"),
                ("sheet", "loaded", [str(FOLDER/AX)]),
                ("sheet_view", "reference", r"C:\old\lab\models\BallScrew.SLDPRT"),
                ("sheet_view", "scale", .5),
                ("sheet_dimension", "overridden", True),
                ("sheet_notes", "resolved", "5"),
                ("sheet_bom", "property", "Description"),
                ("sheet_bom_cells", "cells", ["序号","零件代号","备注","数量"]),
                ("sheet_bom", "position", [.180,.247,0]),
                ("sheet_bom_row", "components", [dict(instance="x", path=str(FOLDER/"BallNut.SLDPRT"))]),
                ("sheet_balloon", "targets", [r"D:\old\lab\models\BallNut.SLDPRT"]),
                ("sheet_balloon", "text", "11"),
                ("sheet_balloon", "style", 1),
                ("sheet_balloon", "view", "front")):
            with self.subTest(tag=tag, field=field):
                bad = copy.deepcopy(events)
                detail = next(r["details"] for r in bad if r["stage"] == "axis_"+tag)
                detail[field] = value
                with self.assertRaises(ValueError):
                    AUDIT["drawings"](data, 4, bad)
        for i in range(5):
            bad = copy.deepcopy(events)
            notes = next(r["details"]["notes"] for r in bad if r["stage"] == "axis_sheet_notes")
            notes.pop(i)
            with self.assertRaises(ValueError):
                AUDIT["drawings"](data, 4, bad)
        bad = copy.deepcopy(events)
        row = next(r["details"] for r in bad if r["stage"] == "axis_sheet_bom_row")
        row["components"][0]["path"] = str(PureWindowsPath(r"D:\another\lab\models")/(row["partNumber"]+".SLDPRT"))
        with self.assertRaisesRegex(ValueError, "BOM item"):
            AUDIT["drawings"](data, 4, bad)
        data["axis_drawings_verify"][1]["audit"]["balloons"][0]["linked"] = False
        with self.assertRaisesRegex(ValueError, "summary"):
            AUDIT["drawings"](data, 4, events)

    def test_read_only_intake(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder, index = root/"reviewed", root/"index.json"
            folder.mkdir()
            hashes = synthetic_inventory(ALL)
            for file in hashes:
                (folder/file).write_bytes(file.encode())
            index.write_text(json.dumps(dict(schema=1, files=hashes)), encoding="utf-8")
            pin = AUDIT["digest"](index)
            before = dict(source_sha256=hashes, intake_sha256=pin)
            args = argparse.Namespace(intake=folder, manifest=index, expect_sha256=pin, out=root/"out",
                                      source=None, lead_mm=4, controlled_local=True)

            def both(ok):
                for check in (lambda: RUN["axis_args"](args)[1],
                              lambda: AUDIT["check_intake"](args.axis, before, {"index_unchanged": True},
                                                           args.intake, args.manifest, args.expect_sha256)):
                    if ok:
                        check()
                    else:
                        with self.assertRaises(ValueError):
                            check()

            for args.axis in ("verify", "inspect-drawings"):
                both(True)
            for args.axis in ("build", "probe", "update", "draw", "variant"):
                both(False)
            args.axis = "verify"
            with self.assertRaises(ValueError):
                AUDIT["check_intake"]("verify", before, {"index_unchanged": False})
            args.expect_sha256 = checksum("different manifest")
            both(False)
            args.expect_sha256 = pin
            (folder/AX).write_bytes(b"tampered")
            both(False)
            (folder/AX).write_bytes(AX.encode())
            index.write_text(json.dumps(dict(schema=1, files={AX:hashes[AX]})), encoding="utf-8")
            both(False)
            before["intake_sha256"] = args.expect_sha256 = AUDIT["digest"](index)
            both(False)
            files = json.dumps(hashes)
            for raw in ('{"schema":true,"files":'+files+'}',
                        '{"schema":1.0,"files":'+files+'}',
                        '{"schema":1,"schema":1,"files":'+files+'}',
                        '{"schema":1,"files":{},"files":'+files+'}',
                        '{"schema":1,"files":{"'+AX+'":"bad",'+files[1:]+'}'):
                index.write_text(raw, encoding="utf-8")
                before["intake_sha256"] = args.expect_sha256 = AUDIT["digest"](index)
                both(False)


class AxisTest(unittest.TestCase):
    def test_pitch(self):
        for lead in (4,5):
            result = AUDIT["motion"](traces(lead), lead)
            for key in ("forward_mm_rev","reverse_mm_rev"):
                self.assertAlmostEqual(result[key],lead)

    def test_bad_drag(self):
        for field, bad in (("leak_deg",.1), ("segment",2), ("output_pose",transform(3,100)),
                           ("input_pose",transform(5,12.1)), ("theta",float("nan")), ("response",0)):
            rows=traces(4)
            rows[1][field]=bad
            with self.assertRaises(ValueError):
                AUDIT["motion"](rows,4)
        with self.assertRaises(ValueError):
            AUDIT["motion"](traces(4),5)
        rows=traces(4)
        rows[5:7]=[dict(r,step=s) for r,s in zip(rows[2:4], ("released","rebuilt"))]
        with self.assertRaises(ValueError):
            AUDIT["motion"](rows,4)

    def test_train(self):
        baseline=followers(27,.3)
        AUDIT["train"](baseline,27,.3)
        for index in range(5):
            altered=copy.deepcopy(baseline)
            altered[index]["pose"][11]+=.0001
            with self.assertRaises(ValueError):
                AUDIT["train"](altered,27,.3)

    def test_stop_schedule(self):
        for lead, start, upper, last in ((4, 0., 65., "held_290"), (5, .003, 65.00000000000003, "held_291"),
                                         (.5, -.01, 65., "held_290"), (20, .03, 65., "held_290")):
            rows, hits = stop_records(lead, start, upper)
            self.assertEqual(rows[-3]["stage"], last)
            result = AUDIT["stops"](rows, lead, hits, start)
            self.assertEqual(result["limits_mm"], [-65,65])
            self.assertEqual(AUDIT["stops"](rows, lead), result)
        rows, hits = stop_records()
        for key, value in [("direction", -1), ("ok", False), ("target", 79), ("start", .1), ("name", "Slider-1")]:
            altered = copy.deepcopy(hits)
            altered[0][key] = value
            with self.assertRaises(ValueError):
                AUDIT["stops"](rows, 4, altered, 0)
        with self.assertRaises(ValueError):
            AUDIT["stops"](rows, 4, hits, .1)
        for bad in (rows[:1]+rows[2:], rows[:1]+rows, rows[:-3]+rows[-2:], rows[1:]):
            for extra in ((), (hits, 0)):
                with self.assertRaises(ValueError):
                    AUDIT["stops"](bad, 4, *extra)
        for idx, key, value in [(1,"stage","held_20"), (1,"command_mm",20.1), (-5,"command_mm",-50),
                                (-1,"command_mm",-55), (-1,"nut",transform(0,34)),
                                (-1,"phase_error_deg",2), (-1,"leak_deg",1)]:
            bad = copy.deepcopy(rows)
            bad[idx][key] = value
            for extra in ((), (hits, 0)):
                with self.assertRaises(ValueError):
                    AUDIT["stops"](bad, 4, *extra)

    def test_variant_dimension(self):
        for previous, lead in ((4,5), (.5,20), (7.5,.5), (4,1), (5,3.125)):
            edit, events = variant_records(previous, lead)
            AUDIT["variant_pitch"](edit, events, lead)
        idx = next(i for i, e in enumerate(events) if e["stage"] == "axis_dim_set")
        for bad in (events[:idx]+events[idx+1:], events[:idx+1]+events[idx:],
                    events[:idx-1]+events[idx:], events[:idx-1]+[events[idx],events[idx-1]]+events[idx+1:]):
            with self.assertRaises(ValueError):
                AUDIT["variant_pitch"](edit, bad, lead)
        for field, value in (("status", 1), ("status", False), ("SystemValue", .001),
                             ("FullName", "D1@MR_Travel@ServoAxis.Assembly")):
            bad = copy.deepcopy(events)
            bad[idx]["details"][field] = value
            with self.assertRaises(ValueError):
                AUDIT["variant_pitch"](edit, bad, lead)
        for i in (idx-1, idx+1, -1):
            bad = copy.deepcopy(events)
            bad[i]["details"]["dims"][0]["SystemValue"] = .001
            with self.assertRaises(ValueError):
                AUDIT["variant_pitch"](edit, bad, lead)

    def test_native_travel_limits(self):
        limits = dict(min_mm=-65, max_mm=65)
        request = dict(IsAdvancedMate=True, MinimumDistance=.023, MaximumDistance=.153, Distance=.088)
        read = dict(request, FlipDimension=False, MateAlignment=1)
        for mode in ("build", "variant", "verify", "draw", "update"):
            trace = dict(axis_limit_input=[request] if mode == "build" else [],
                         axis_limits=[read.copy() for _ in range(2 if mode == "build" else 1)])
            AUDIT["travel_limits"](mode, trace.get, limits)
            for key, value in (("MinimumDistance", .024), ("MaximumDistance", .152), ("Distance", .087),
                               ("IsAdvancedMate", False), ("FlipDimension", True), ("MateAlignment", 0)):
                bad = copy.deepcopy(trace)
                bad["axis_limits"][-1][key] = value
                with self.assertRaises(ValueError):
                    AUDIT["travel_limits"](mode, bad.get, limits)
            trace["axis_limits"].pop()
            with self.assertRaises(ValueError):
                AUDIT["travel_limits"](mode, trace.get, limits)

    def test_variant_part_and_assembly_properties(self):
        edit, events = variant_records(5, 3.125)
        for i, event in enumerate(events):
            if event["stage"] != "axis_property":
                continue
            with self.assertRaises(ValueError):
                AUDIT["variant_pitch"](edit, events[:i]+events[i+1:], 3.125)
            for key, value in (("key", "MR_Role"), ("code", 1), ("raw", "5"), ("linked", True),
                               ("resolved", "5"), ("value", "5")):
                bad = copy.deepcopy(events)
                bad[i]["details"][key] = value
                with self.assertRaises(ValueError):
                    AUDIT["variant_pitch"](edit, bad, 3.125)
            stale = copy.deepcopy(events)
            stale[i]["details"].update(raw="5", resolved="5", value="5")
            with self.assertRaises(ValueError):
                AUDIT["variant_pitch"](edit, stale, 3.125)

    def test_mate_references(self):
        for spec in (AUDIT["AXIS_MATES"], AUDIT["FRAME_MATES"]):
            rows = [dict(name=name, type=kind, refs=[b, a]) for name, (kind, a, b) in spec.items()]
            AUDIT["mate_links"](rows, spec)
            for i in range(len(rows)):
                bad = copy.deepcopy(rows)
                bad[i]["refs"][0] = bad[i]["refs"][1]
                with self.assertRaises(ValueError):
                    AUDIT["mate_links"](bad, spec)
        anti = AUDIT["AXIS_MATES"]
        rows = [dict(name=name, type=kind, refs=[a,b]) for name, (kind,a,b) in anti.items()]
        row = next(r for r in rows if r["name"] == "MR_AntiRotate")
        self.assertEqual(row["refs"], ["AxisFrame-1/DriveBearing-1", "BallNut-1"])
        row["refs"][1] = "BallScrew-1"
        with self.assertRaisesRegex(ValueError, "MR_AntiRotate"):
            AUDIT["mate_links"](rows, anti)

    def test_copied_run(self):
        with tempfile.TemporaryDirectory() as temp:
            parent=Path(temp)/"first"
            lab=parent/"lab"
            folder=lab/"models"
            folder.mkdir(parents=True)
            file=folder/AX
            file.write_bytes(b"stub")
            result=lab/"results.json"
            result.write_text(json.dumps({"operation":"build","sha256":{AX:hashlib.sha256(b"stub").hexdigest()}}))
            (parent/"checked.json").write_text(json.dumps(dict(native_examples_verified=True,
                                                  evidence_sha256=hashlib.sha256(result.read_bytes()).hexdigest())))
            (parent/"after.json").write_text(json.dumps({"checks":{"no_incident":True}}))
            args=argparse.Namespace(source=parent,out=Path(temp)/"target",axis="verify",lead_mm=4,controlled_local=True)
            with self.assertRaises((ValueError, OSError)):
                RUN["axis_args"](args)
            file.write_bytes(b"changed")
            with self.assertRaises((ValueError, OSError)):
                RUN["axis_args"](args)

    def test_invalid_inputs(self):
        for mode,lead in (("build",float("inf")),("build",0),("verify",4),("variant",5),("draw",4)):
            args=argparse.Namespace(source=None,axis=mode,lead_mm=lead,controlled_local=True)
            with self.assertRaises(ValueError):
                RUN["axis_args"](args)
