"""Offline examples. No desktop, CAD invocation or manufactured session receipt."""
import copy
import hashlib
import json
import math
from pathlib import Path
import runpy
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
P = runpy.run_path(str(HERE.parent / "examples/sw/axis/position.py"))
A = P["ax"]
OLD = runpy.run_path(str(HERE/"test_servo_axis.py"))
AX, PART = P["AX"], P["PART"]
BASE = r"C:\private\input"
OUT = r"C:\private\copy\lab\models"


def sample(lead, sign, step, command, mm):
    degrees = math.remainder(mm/lead*360, 360)
    return dict(direction=sign, stage=step, lead_mm_rev=lead, command_mm=command, travel_mm=mm,
                angle_deg=degrees, leak_deg=0, phase_error_deg=0, screw=OLD["transform"](degrees, 12),
                nut=OLD["transform"](0, 100+mm), train=OLD["followers"](degrees, mm))


def motion(lead):
    events = []
    rows = []
    view = dict(file=AX, driver="Table-1", pid=30, tid=40, frame=100, hwnd=101, lead_mm_rev=lead,
                rect=[0, 0, 900, 640], factor=.8, centre=[562.5, 400, 0], axis=[812.5, 400, 0], pitch_pixels=200)

    def emit(name, row):
        events.append(dict(stage="axis_viewport_"+name, details=row))
        if name == "sample":
            rows.append(row)

    emit("sample", sample(lead, 0, "initial", 0, 0))
    emit("window", view)
    start = 0
    for sign, count, target in [(1, 24, 1.2*lead), (-1, 40, -.8*lead)]:
        emit("hit", dict(direction=sign, steps=count, target=target, start=start, name="Table-1",
                         ok=True, xy=[round(450+start*200/lead), 320]))
        for k in range(4, count+1, 4):
            mm = start+(target-start)*k/count
            emit("sample", sample(lead, sign, "held_"+str(k), mm, mm-.025*lead*sign))
        start = target-.025*lead*sign
        for stage in ("released", "rebuilt"):
            emit("sample", sample(lead, sign, stage, target, start))
    drag = dict(view=view, input="private_WM_MOUSE", messages=76, manual_drag_verified=False,
                samples=rows[:], travel_mm=start, angle_deg=rows[-1]["angle_deg"])
    emit("sample", sample(lead, 0, "position_read", start, start))
    data = dict(requested_lead_mm_rev=lead, manual_drag_verified=False, engineering_release=False, viewport_drag=drag)
    return data, events, dict(sw_pid=30, window_thread_id=40, frame=100)


def package(edit=True):
    files = {k: hashlib.sha256(k.encode()).hexdigest() for k in P["MODELS"]}
    hashes = {k: hashlib.sha256(k.encode()).hexdigest() for k in P["RECORDS"]}
    parent = dict(run=BASE, operation="build" if edit else "position", files=files, evidence_sha256=hashes,
                  lead_mm=4 if edit else 5, host_pid=42, job="MR_"+"b"*32)
    before = dict(position_parent=parent, source_sha256=files)
    checks = dict(source_unchanged=True, position_parent_unchanged=True)
    data = dict(operation="position" if edit else "position-check", requested_lead_mm_rev=5,
                sha256=dict(files), position=dict(travel_mm=-3.9))
    rows = dict(axis_sheet=[], axis_copy=[dict(source=BASE+r"\lab\models", includePdf=False, artifacts=files)],
                axis_instance=[dict(file=OUT+"\\"+PART, model=OUT+"\\"+PART)])
    if edit:
        data["incremental_edit"] = dict(previous_lead_mm_rev=4, lead_mm_rev=5, before=files, changed=[PART, AX])
        data["sha256"].update({PART: "a"*64, AX: "b"*64})
        rows["axis_save_edit"] = [dict(original=h) for h in (files[PART], files[AX], "c"*64)]
    else:
        parent["travel_mm"] = -3.9
    return data, before, checks, rows


class PositionTests(unittest.TestCase):
    def test_bidirectional_multiple_turns_and_lead_bounds(self):
        for lead in (.5, 4, 5.75, 20):
            result = P["drag_motion"](*motion(lead))
            self.assertEqual(result["samples"], 21)
            self.assertGreater(result["legs"][0]["degrees"], 360)
            self.assertLess(result["legs"][1]["degrees"], -650)
            self.assertAlmostEqual(result["travel_mm"], -.775*lead)
            for leg in result["legs"]:
                self.assertAlmostEqual(leg["mm_rev"], lead)

    def test_refuse_wrong_window_pick_or_human_claim(self):
        for group, key, value in (("view", "frame", 101), ("view", "pid", 31),
                                  ("view", "tid", 42), ("view", "driver", "Slider-2"),
                                  ("hit", "ok", False), ("hit", "xy", [20, 20]),
                                  ("drag", "input", "API"), ("drag", "messages", 75),
                                  ("drag", "manual_drag_verified", True)):
            data, events, w = motion(5)
            drag = data["viewport_drag"]
            obj = {"view": drag["view"], "hit": events[2]["details"], "drag": drag}[group]
            obj[key] = value
            with self.subTest(group=group, key=key), self.assertRaises(ValueError):
                P["drag_motion"](data, events, w)

    def test_proportional_travel_does_not_hide_missing_turn(self):
        for mm in (0, 5.875, -.25):
            data, events, w = motion(5)
            row = data["viewport_drag"]["samples"][1]
            row.update(sample(5, 1, "held_4", 1, mm))
            with self.subTest(mm=mm), self.assertRaises(ValueError):
                P["drag_motion"](data, events, w)

    def test_refuse_slip_or_pose_jump(self):
        for part in ("nut", "screw", "slider", "coupling", "rebuild", "trace"):
            data, events, w = motion(5)
            rows = data["viewport_drag"]["samples"]
            if part in ("nut", "screw"):
                rows[2][part][11] += .001
            elif part in ("slider", "coupling"):
                rows[2]["train"][3 if part == "slider" else 0]["pose"][0] += .01
            elif part == "rebuild":
                rows[8].update(sample(5, 1, "rebuilt", 6, 6))
            else:
                events[4]["details"] = copy.deepcopy(events[5]["details"])
            with self.subTest(part=part), self.assertRaises(ValueError):
                P["drag_motion"](data, events, w)

    def test_source_and_explicit_copy(self):
        for edit in (False, True):
            data, before, checks, rows = package(edit)
            P["Package"].inputs(None, data, before, checks, rows.get)
            for problem in ("parent", "copy", "checksum", "file", "prior"):
                ds, b, cs, rs = copy.deepcopy((data, before, checks, rows))
                if problem == "parent":
                    b["position_parent"]["operation"] = "verify"
                elif problem == "copy":
                    rs["axis_copy"][0]["source"] = OUT
                elif problem == "checksum":
                    del b["position_parent"]["evidence_sha256"]["checked.json"]
                elif problem == "file":
                    ds["sha256"]["Slider.SLDPRT"] = "0"*64
                elif edit:
                    rs["axis_save_edit"][2]["original"] = ds["sha256"][AX]
                else:
                    ds["position"]["travel_mm"] = -3.2
                with self.subTest(edit=edit, problem=problem), self.assertRaises(ValueError):
                    P["Package"].inputs(None, ds, b, cs, rs.get)

    def test_no_receipt_or_abnormal_exit_never_becomes_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"lab").mkdir()
            for late in (True, False):
                records, _ = OLD["probe_evidence"](late)
                for key in ("lab/supervisor", "lab/worker"):
                    (root/(key+".json")).write_text(json.dumps(records[key]), encoding="utf-8")
                with self.subTest(late=late), self.assertRaises((ValueError, FileNotFoundError)):
                    P["audit"](root)
                self.assertFalse((root/"checked.json").exists())

    def test_read_only_rebuild_and_lead_history(self):
        def event(stage, details=None):
            return dict(stage=stage, details=details)

        pitch = dict(phase="position_read", RevolutionType=1, Reverse=False, RevolutionVal=.005,
                     dims=[dict(FullName=P["DIM"], SystemValue=.005)])
        events = [event("ready"), event("axis_copy"), event("open_request", AX),
                  event("open", dict(file=AX, e=0, w=32)), event("rebuild", dict(doc=AX, ok=True, pending=0))]
        events.extend(event("axis_instance") for _ in range(14))
        events.extend(event("axis_part") for _ in range(13))
        events.extend([event("axis_lead", pitch), event("axis_viewport_sample")])
        events.extend(event("axis_read_mate") for _ in range(15))
        events.extend([event("axis_limits"), event("axis_interference"), event("close_doc", dict(title=AX)),
                       event("document_scope_drained")])
        check = P["document_steps"]
        check(events, False, 5, 5)
        for fault in ("editing", "warning", "pending", "pitch", "mate"):
            wrong = copy.deepcopy(events)
            if fault == "editing":
                wrong.insert(-2, event("axis_save_edit"))
            elif fault == "warning":
                wrong[3]["details"]["w"] = 128
            elif fault == "pending":
                wrong[4]["details"]["pending"] = 1
            elif fault == "pitch":
                wrong[32]["details"]["dims"][0]["SystemValue"] = .004
            else:
                del wrong[-5]
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                check(wrong, False, 5, 5)

    def test_saved_copy_must_not_relink_to_source(self):
        where = {"AxisFrame-1": (0, 0), "BasePlate-1": (0, -86), "GuideRail-1": (-42, 0),
                 "GuideRail-2": (42, 0), "DriveBearing-1": (0, 0), "EndBearing-1": (0, 208),
                 "ServoMotor-1": (0, -86)}
        row = sample(5, 0, "position_read", -3.8, -3.8)
        poses = {"BallScrew-1": row["screw"], "BallNut-1": row["nut"],
                 **{f["id"]: f["pose"] for f in row["train"]}}
        rows = []
        for key, name in A["OCCURRENCES"].items():
            part = key.split("/")[-1]
            if part in where:
                x, z = where[part]
                poses[key] = OLD["transform"](0, z, x)
            file = OUT+"\\"+name
            rows.append(dict(phase="position_read", id=key, file=file, model=file, pose=poses[key],
                             parent="AxisFrame-1" if "/" in key else None, suppression=2, config="Default",
                             fixed_to_parent=part in where))
        select = lambda k: rows if k == "axis_instance" else []
        self.assertEqual(P["instance_checks"](select, False, -3.8, 5), poses)
        with self.assertRaises(ValueError):
            P["instance_checks"](select, False, 0, 5)
        rows[0]["model"] = rows[0]["file"].replace("copy", "input")
        with self.assertRaises(ValueError):
            P["instance_checks"](select, False, -3.8, 5)


if __name__ == "__main__":
    unittest.main()
