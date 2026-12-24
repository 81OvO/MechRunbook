"""Recompute native axis observations without opening SOLIDWORKS."""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
import math
from pathlib import Path, PureWindowsPath
import re

AX = "ServoAxis.SLDASM"
PART = "BallScrew.SLDPRT"
STEPS = [(0, "initial")] + [(i, s) for i in (1, 2) for s in
                           ("held_5", "held_10", "held_15", "held_20", "released", "rebuilt")]


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def fnum(x):
    need(type(x) in (int, float) and math.isfinite(x), "non-finite or missing number")
    return x


def unique(items):
    obj = dict(items)
    need(len(obj) == len(items), "duplicate JSON key")
    return obj


def decode(data):
    return json.loads(data, object_pairs_hook=unique,
                      parse_constant=lambda _: need(False, "non-finite JSON"))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


GRAPH = decode(Path(__file__).with_name("graph.json").read_bytes())
FRAME = "AxisFrame.SLDASM"
OCCURRENCES = dict(GRAPH["assemblies"][AX])
OCCURRENCES.update({"AxisFrame-1/" + k: v for k, v in GRAPH["assemblies"][FRAME].items()})
MODELS = set(OCCURRENCES.values()) | {AX}
DRAWINGS = set(GRAPH["drawings"])
PDFS = {PureWindowsPath(p).stem + ".pdf" for p in DRAWINGS}
COMPLETE = MODELS | DRAWINGS | PDFS
READ_ONLY = {"verify", "inspect-drawings"}
DRAW_MODES = {"verify": "verify", "inspect-drawings": "verify", "draw": "create", "update": "update"}


def original(path):
    """Parse a recorded local path without probing it on the machine doing the audit."""
    need(isinstance(path, str) and re.match(r"^[A-Za-z]:\\", path), "absolute local Windows path required")
    p = PureWindowsPath(path)
    need(str(p) == path and all(not re.search(r'[<>:"|?*\x00-\x1f]|[ .]$', c)
                                for c in p.parts[1:]), "non-canonical recorded path")
    return p


def model_folder(select):
    paths = [i[key] for i in select("axis_instance") for key in ("file", "model")]
    paths.extend(p for s in select("axis_sheet") for p in s["loaded"] if p)
    parents = {original(p).parent for p in paths}
    need(len(parents) == 1, "mixed or missing native load directories")
    folder = parents.pop()
    need(folder.name == "models" and folder.parent.name == "lab", "unexpected native load directory")
    return folder


def inventory(folder):
    folder = folder.absolute()
    need(folder.is_dir() and folder.resolve() == folder and not folder.is_symlink(), "invalid model folder")
    files = {}
    for p in folder.iterdir():
        need(p.name in COMPLETE and p.is_file() and not p.is_symlink() and p.resolve() == p
             and 0 < p.stat().st_size <= 64 << 20, "unexpected model file")
        files[p.name] = digest(p)
    return files


def check_intake(mode, before, checks, intake=None, manifest=None, expect_sha256=None):
    pin = before.get("intake_sha256")
    supplied = any(x is not None for x in (intake, manifest, expect_sha256))
    if pin is None:
        need(not supplied and "index_unchanged" not in checks, "missing intake receipt")
        return
    need(mode in READ_ONLY and isinstance(pin, str) and re.fullmatch("[0-9a-f]{64}", pin)
         and set(before["source_sha256"]) == COMPLETE and checks.get("index_unchanged") is True,
         "invalid intake operation, index or file set")
    if supplied:
        need(intake and manifest and expect_sha256 == pin, "intake requires folder, manifest and matching trusted pin")
        path = manifest.absolute()
        need(path.is_file() and path.resolve() == path and not path.is_symlink() and path.stat().st_size < 8192,
             "invalid intake manifest")
        raw = path.read_bytes()
        need(sha256(raw).hexdigest() == pin, "intake manifest digest")
        index = decode(raw)
        need(set(index) == {"schema", "files"} and type(index["schema"]) is int and index["schema"] == 1 and
             index["files"] == before["source_sha256"] == inventory(intake), "intake contents or schema")


def check_pair(before, checks, lead):
    parents = before.get("paired_parents")
    keys = ["variant_parent_unchanged", "drawings_parent_unchanged"]
    if not parents:
        need(not any(k in checks for k in keys), "missing parents")
        return
    need(before["axis"] == "update" and not before.get("intake_sha256") and
         set(parents) == {"variant", "drawings"} and all(checks.get(k) is True for k in keys),
         "missing or modified paired source")
    variant, drawings = parents["variant"], parents["drawings"]
    need(original(variant["run"]) != original(drawings["run"]) and variant["operation"] == "variant"
         and drawings["operation"] in DRAW_MODES and close(lead, variant["lead_mm"])
         and not close(lead, drawings["lead_mm"]), "invalid drawing origin or pitch")
    files, originals = variant["files"], drawings["files"]
    need(set(files) == MODELS and set(originals) == COMPLETE
         and {k for k in MODELS if files[k] != originals[k]} == {PART, AX}
         and {**files, **{k: originals[k] for k in DRAWINGS}} == before["source_sha256"],
         "pair differs from original drawings or incremental model")
    for rec in parents.values():
        records = rec["evidence_sha256"]
        need(set(records) == {"before.json", "after.json", "checked.json", "lab/supervisor.json",
             "lab/worker.json", "lab/events.jsonl", "lab/results.json"} and
             all(re.fullmatch(r"[a-f0-9]{64}", h) for h in [*records.values(), *rec["files"].values()]),
             "paired source evidence digest")


def check_source(data, before, checks, select):
    mode, current, old = data["operation"], data["sha256"], before["source_sha256"]
    copies = select("axis_copy")
    if mode in ("probe", "build"):
        expected = MODELS if mode == "build" else {AX, PART, "DriveBearing.SLDPRT", "BallNut.SLDPRT"}
        need(not copies and old == {} and set(current) == expected, "wrong initial inventory")
        return
    need(mode in READ_ONLY | {"draw", "update", "variant"} and checks.get("source_unchanged") is True and
         len(copies) == 1 and set(old) in (MODELS, MODELS | DRAWINGS, COMPLETE) and
         all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in old.values()), "invalid upstream receipt")
    copy = copies[0]
    source = original(copy["source"])
    folder = model_folder(select)
    need(source != folder and source not in folder.parents and folder not in source.parents, "not a separate copy")
    read_only = mode in READ_ONLY
    copied = {k: h for k, h in old.items() if read_only or k not in PDFS}
    need(copy["includePdf"] is read_only and copy["artifacts"] == copied, "copy trace differs from upstream")
    if read_only:
        need(current == old and (set(old) == COMPLETE or mode == "verify" and set(old) == MODELS),
             "relocation changed bytes or missing drawings")
        need(not any(select(k) for k in ("save", "save_request", "axis_open_edit", "axis_save_edit",
                 "axis_drawing_open_copy", "axis_drawing_update", "axis_modify", "axis_dim_set",
                 "axis_property", "new_doc", "axis_drawing_view", "axis_bom_create", "axis_publish")), "write in read-only session")
    elif mode == "variant":
        edit = data["incremental_edit"]
        need(edit["before"] == copied and copied.keys() == current.keys() and edit["changed"] == [PART, AX]
             and {k for k in copied if copied[k] != current[k]} == {PART, AX}, "variant before/after identity")
        saves = select("axis_save_edit")
        need([s["file"] for s in saves] == [PART, AX] and all(s["original"] == copied[s["file"]] and
             s["ok"] is True and s["e"] == s["w"] == 0 for s in saves), "unverified edit targets")
    else:
        need(set(current) == COMPLETE and all(current[k] == old[k] for k in MODELS), "drawing work altered model")
        updates = select("axis_drawing_update")
        if mode == "draw":
            need(set(copied) == MODELS and not updates, "unexpected existing drawings")
        else:
            need(set(copied) == MODELS | DRAWINGS and Counter(u["drw"] for u in updates) == Counter(DRAWINGS)
                 and all(u["original"] == copied[u["drw"]] != current[u["drw"]] and u["saved"] is True
                         and u["e"] == u["w"] == 0 for u in updates), "drawing update not based on originals")


def close(a, b, tol=1e-8):
    return abs(fnum(a) - fnum(b)) < tol


def pose(v):
    need(len(v) == 16 and all(math.isfinite(fnum(x)) for x in v), "invalid transform")
    a = math.atan2(v[1], v[0])
    c, s = math.cos(a), math.sin(a)
    rot = [c, s, 0, -s, c, 0, 0, 0, 1]
    need(all(close(v[i], r, 1e-6) for i, r in enumerate(rot)) and close(v[12], 1), "non-rigid transform or tilt")
    return math.degrees(a), *[x * 1000 for x in v[9:12]]


def motion(rows, lead):
    need(.5 <= fnum(lead) <= 20, "pitch outside supported range")
    need([(r["segment"], r["step"]) for r in rows] == STEPS, "sample order or count")
    a0, _, _, z0 = pose(rows[0]["input_pose"])
    b0, _, _, out0 = pose(rows[0]["output_pose"])
    prev = 0
    peaks = []
    errors, leaks = [], []
    for row in rows:
        need(row["file"] == AX, "wrong axis")
        a, x, y, z = pose(row["input_pose"])
        b, u, v, w = pose(row["output_pose"])
        da, dx, leak = a-a0, w-out0, b-b0
        e = dx - da*lead/360
        need(max(map(abs, (x, y, u, v, z-z0, z-12))) < .0001 and abs(b) < .001 and abs(leak) < .001,
             "shaft drift or nut rotation")
        need(abs(e) < .0001 and close(da, row["theta"]) and close(dx, row["response"])
             and close(leak, row["leak_deg"]) and close(e, row["signedError"]), "bad measured travel or summary")
        if row["step"].startswith("held_"):
            need((da-prev) * (1 if row["segment"] == 1 else -1) > .2, "missing or reversed travel")
        if row["step"] == "released":
            need(close(da, prev, .01), "pose jumped on release")
        if row["step"] == "rebuilt":
            need(close(da, prev, .01), "pose changed on rebuild")
            peaks.append((da, dx))
        errors.append(abs(e))
        leaks.append(abs(leak))
        prev = da
    (p, q), (r, s) = peaks
    need(p > 20 and p-r > 20 and abs(r) < 5, "incomplete bidirectional drag")
    return dict(samples=len(rows), forward_deg=p, forward_mm=q, reverse_deg=r-p, reverse_mm=s-q,
                forward_mm_rev=360*q/p, reverse_mm_rev=360*(s-q)/(r-p),
                max_error_mm=max(errors), max_nut_rotation_deg=max(leaks))


def train(entries, theta, dx, rotor=None):
    locations = {"Table-1": (0, 83), "Slider-1": (-42, 89), "Slider-2": (42, 89),
                 "MotorShaft-1": (0, -86), "Coupling-1": (0, -24)}
    if rotor is not None:
        del locations["MotorShaft-1"]
        locations[rotor[0]] = (0, rotor[1])
    need(len(entries) == len(locations) and {p["id"] for p in entries} == locations.keys(), "incomplete drive train")
    for entry in entries:
        angle, x, y, z = pose(entry["pose"])
        x0, z0 = locations[entry["id"]]
        rot = z0 < 0
        err = math.remainder(angle - (theta if rot else 0), 360)
        need(abs(err) < .001 and close(z-z0, 0 if rot else dx, .0001) and close(x, x0, .0001) and abs(y) < .0001
             and close(err, entry["rotation_error_deg"]) and close(z-z0, entry["travel_mm"]), "broken rigid train")


def stop_commands(sample, sign, hit, last):
    """Reconstruct AxisStops' half-millimetre increments and every sampled pointer command."""
    target = 80 * sign
    need(len(sample) >= 5, "incomplete stop test")
    if hit is not None:
        start = fnum(hit["start"])
        need(hit["ok"] is True and hit["name"] == "Table-1" and hit["direction"] == sign
             and close(hit["target"], target) and close(start, last, .0001), "table pick or stop origin")
        # Use the recorded unrounded start. A few ulps above 65 mm give 291 steps, not 290.
        count = math.ceil(abs(target-start)*2)
    else:
        # Standalone sample inspection lacks the pick events. Infer the origin from
        # the first intermediate command, then verify all remaining samples.
        match = re.fullmatch(r"held_([1-9][0-9]{1,2})", sample[-3]["stage"])
        need(match and 20 < int(match[1]) <= 291, "missing final held sample")
        count = int(match[1])
        start = (fnum(sample[0]["command_mm"])*count-20*target)/(count-20)
        need(count-1-1e-8 <= abs(target-start)*2 <= count+1e-8
             and (last is None or close(start, last, .0001)), "inconsistent stop origin")
    need(abs(start) <= 65.001, "stop origin outside travel")
    expected = [("held_"+str(k), start+k*(target-start)/count)
                for k in [*range(20, count, 20), count]]
    expected.extend([("released", target), ("rebuilt", target)])
    need(len(sample) == len(expected) and all(row["stage"] == stage and close(row["command_mm"], command)
         for row, (stage, command) in zip(sample, expected)), "stop sample order or command")
    return start


def stops(rows, lead, hits=None, initial=None, rotor=None):
    need(.5 <= fnum(lead) <= 20 and {fnum(r["direction"]) for r in rows} == {-1, 1} and
         rows == sorted(rows, key=lambda r: -r["direction"]), "missing stop direction or invalid lead")
    if hits is not None:
        need(len(hits) == 2 and initial is not None, "missing table pick")
    residual = 0
    for i, sign in enumerate((1, -1)):
        sample = [r for r in rows if r["direction"] == sign]
        last = stop_commands(sample, sign, None if hits is None else hits[i], initial)
        for r in sample:
            theta, x, y, z = pose(r["screw"])
            b, u, v, w = pose(r["nut"])
            dx = w - 100
            phase = math.remainder(theta - dx*360/lead, 360)
            need(max(map(abs, (x, y, z-12, u, v))) < .0001 and abs(b) < .001 and abs(dx) <= 65.001
                 and close(r["travel_mm"], dx) and close(r["angle_deg"], theta) and close(r["leak_deg"], b)
                 and close(phase, r["phase_error_deg"], 1e-6) and abs(phase) < .01
                 and (dx-last)*sign >= -.001, "back-drive mismatch")
            last = dx
            train(r["train"], theta, dx, rotor)
            residual = max(residual, abs(phase))
        need(all(close(s["travel_mm"], 65*sign, .001) for s in sample[-3:])
             and close(sample[-2]["travel_mm"], sample[-1]["travel_mm"], .001), "limit retention")
        initial = next(t["travel_mm"] for t in sample[-1]["train"] if t["id"] == "Table-1")
    return dict(samples=len(rows), limits_mm=[-65, 65], max_phase_error_deg=residual)


# AxisTrain and AxisBuild define the intended constraints independently of the
# serialized mate list. The two entities may be enumerated in either order.
BEARING = "AxisFrame-1/DriveBearing-1"
AXIS_MATES = {
    "MR_Radial": (1, BEARING, "BallScrew-1"),
    "MR_Axial": (0, BEARING, "BallScrew-1"),
    "MR_AntiRotate": (3, BEARING, "BallNut-1"),
    "MR_Lead": (17, "BallScrew-1", "BallNut-1"),
    "MR_OutputHub": (16, "BallScrew-1", "Coupling-1"),
    "MR_InputHub": (16, "Coupling-1", "MotorShaft-1"),
    "MR_NutFlange": (16, "BallNut-1", "Table-1"),
    "MR_SaddleL": (16, "Table-1", "Slider-1"),
    "MR_SaddleR": (16, "Table-1", "Slider-2"),
    "MR_Travel": (5, BEARING, "BallNut-1"),
}
FRAME_MATES = {
    "MR_MotorMount": (16, "BasePlate-1", "ServoMotor-1"),
    "MR_RailL": (16, "BasePlate-1", "GuideRail-1"),
    "MR_RailR": (16, "BasePlate-1", "GuideRail-2"),
    "MR_DriveMount": (16, "BasePlate-1", "DriveBearing-1"),
    "MR_EndMount": (16, "BasePlate-1", "EndBearing-1"),
}


def mate_links(rows, expected):
    need(len(rows) == len(expected) and {m["name"] for m in rows} == expected.keys(), "wrong mate names")
    for mate in rows:
        kind, a, b = expected[mate["name"]]
        need(type(mate["type"]) is int and mate["type"] == kind and mate["refs"] in ([a, b], [b, a]),
             "wrong mate topology "+mate["name"])


def travel_limits(mode, select, summary):
    inputs, reads = select("axis_limit_input"), select("axis_limits")
    built = int(mode == "build")
    need(len(inputs) == built and len(reads) == 1+built, "incomplete travel limit evidence")
    for row in inputs+reads:
        need(row["IsAdvancedMate"] is True and close(row["Distance"]*1000, 88)
             and close(row["MinimumDistance"]*1000-88, summary["min_mm"])
             and close(row["MaximumDistance"]*1000-88, summary["max_mm"]), "travel limit distance")
    need(all(r["FlipDimension"] is False and type(r["MateAlignment"]) is int and r["MateAlignment"] == 1
             for r in reads), "travel limit direction")


def mechanism(data, select, lead):
    m = data["mechanism"]
    parts = m["parts"]
    rows = data[AX+"_motion"]
    need(m["assembly"] == AX and m["pitch_mate"] == "MR_Lead" and m["axis"] == "Z"
         and close(m["lead_mm_rev"], lead) and close(m["min_mm"], -65) and close(m["max_mm"], 65)
         and close(m["angle_deg"], rows[6]["theta"]) and close(m["travel_mm"], rows[6]["response"]), "mechanism mapping")
    need(len(parts) == len({p["id"] for p in parts}) == 13 and parts == select("axis_part"), "part inventory")
    for part in parts:
        need(part["file"] in data["sha256"] and close(part["density_kg_m3"], part["document_density_kg_m3"])
             and close(part["volume_mm3"] * part["density_kg_m3"] * 1e-9, part["mass_kg"])
             and close(part["body_properties_si"][8], part["inertia_kg_m2"], 1e-12), "mass properties")
    folder = model_folder(select)
    phases = ["reopened", "after_motion"]
    if data["operation"] == "variant":
        phases[:0] = ["variant_before", "variant_edit"]
    all_instances = select("axis_instance")
    need([i["phase"] for i in all_instances] == [p for p in phases for _ in OCCURRENCES], "instance phase order")
    need({p["id"]: p["file"] for p in parts} == {k: v for k, v in OCCURRENCES.items() if v != FRAME},
         "wrong part identifiers")
    for phase in phases:
        instances = [i for i in all_instances if i["phase"] == phase]
        need(len(instances) == len({i["id"] for i in instances}) == 14 and
             {i["id"] for i in instances} == {p["id"] for p in parts} | {"AxisFrame-1"}, "missing occurrences")
        for i in instances:
            parent = "AxisFrame-1" if "/" in i["id"] else None
            need(original(i["file"]) == original(i["model"]) == folder / OCCURRENCES[i["id"]]
                 and i["parent"] == parent and i["suppression"] in (2, 3), "wrong occurrence reference")
    mates = m["mates"]
    need(select("axis_read_mate") == mates * (3 if data["operation"] == "variant" else 1)
         + m["frame_mates"] + mates, "mate history differs from reopened mechanism")
    mate_links(mates, AXIS_MATES)
    mate_links(m["frame_mates"], FRAME_MATES)
    travel_limits(data["operation"], select, m)
    for row in rows:
        train(row["train"], row["theta"], row["response"])
    interference = m["interference"]
    expected = {"home": 0, "after_rotation": rows[-1]["response"]}
    if data["operation"] == "verify":
        expected.update(upper=65, lower=-65)
    need(interference == select("axis_interference") and len(interference) == len(expected)
         and {s["stage"] for s in interference} == expected.keys()
         and all(s["count"] == s["returned"] == 0 and s["TreatCoincidenceAsInterference"] is False
                 and s["TreatSubAssembliesAsComponents"] is False
                 and close(s["travel_mm"], expected[s["stage"]], .001) for s in interference), "interference evidence")
    return dict(instances=len(parts), mates=len(mates)+len(m["frame_mates"]),
                sampled_interference_mm=list(expected.values()), continuous=False)


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    need(parsed.utcoffset() is not None, "missing timestamp offset")
    return parsed


def functional_exit(root, s, w, before, after, events, warning):
    """Require two independent exit observations and an intact, ordered close sequence."""
    lab = root/"lab"
    read = lambda p: decode(p.read_bytes())
    exe, owner, ready = read(root/"execute.json"), read(lab/"owner.json"), read(lab/"ready.json")
    select = lambda name: [e["details"] for e in events if e["stage"] == name]
    pid = s["sw_pid"]
    code = 2 if warning else 3
    need(exe["code"] == s["worker_exit_code"] == code and exe["stderr"] == "" and decode(exe["stdout"]) == s
         and s["worker_exit_hex"] == f"0x{code:08X}" and s["worker_exit_confirmed"] is True
         and s["worker_wait_result"] == 0 and s["worker_exit_reason"] == "signaled_and_timed"
         and s["native_component_passed"] is (not warning)
         and s["status"] == w["status"] == ("ERROR" if warning else "UNVERIFIED"), "native return mismatch")
    if warning:
        need(not (root/"checked.json").exists(), "late exit cannot have a strict receipt")
        for record, message in ((w, "nonzero application exit"), (s, "private worker failed")):
            error = record.get("error") or {}
            need(error.get("type") == "InvalidDataException" and error.get("message") == message
                 and error.get("hresult") == -2146233087, "unexpected native failure")
    need(owner == s["owner"] and owner["dry_run"] is False and re.fullmatch(r"MR_[a-f0-9]{32}", owner["job"])
         and owner["started_utc_ticks"] == w["sw_started_utc_ticks"] > 0
         and s["worker_pid"] == w["pid"] > 0 and len({pid, w["pid"], s["pid"]}) == 3
         and s["window_thread_id"] == w["window_thread_id"] > 0 and w["frame"] != 0
         and ready["stage"] == "ready" and ready["dry_run"] is False and ready["session"] is None
         and ready["sw_pid"] == pid and select("ready") == [ready["details"]]
         and select("rot_bound") == [dict(pid=pid)] and select("rot_identity") == [dict(pid=pid)]
         and select("verified_window") == [dict(pid=pid, window_thread_id=w["window_thread_id"],
                                                sw_visible=w["sw_visible"])], "host identity mismatch")
    for record in (s, w):
        need(record["dry_run"] is record["session_before_close"] is False and record["exit_mode"] == "wm"
             and record["sw_wait_result"] == 0 and record["sw_exit_reason"] == "signaled_and_timed"
             and all(record[k] is True for k in ("close_posted", "component_complete", "documents_closed",
                                                  "save_reopen_verified", "session_removed"))
             and not any(k.endswith("_error") or k in ("failed_stage", "sw_observed_after_job_dispose",
                         "worker_observed_after_job_dispose") for k in record)
             and record.get("bytes_unchanged", warning) is True, "incomplete operation or cleanup")
    need(not (lab/"session/session.json").exists() and not (lab/"abort.go").exists()
         and w["load_code"] is None and w["unload_code"] is None and s["sw_command_line"] == w["sw_command_line"]
         and select("spawning") == [w["sw_command_line"]]
         and s["sw_arguments"] == w["sw_arguments"] == ["/r", "/b", "/ForceSoftwareOGL"], "session or launch mismatch")
    stages = [e["stage"] for e in events]
    startup = ["private_worker", "spawning", "spawned", "rot_identity", "rot_bound", "verified_window",
               "modules_startup", "ready"]
    need([stage for stage in stages if stage in startup] == startup
         and all(type(i) is int and i > 0 for i in (pid, w["pid"], s["pid"], w["window_thread_id"])),
         "unexpected startup or process identity")
    tail = ["modules_pre_shutdown", "preclose_settle", "preclose_settle_done", "shutdown_guard",
            "modules_pre_close", "close_request", "wait_exit", "exit_observed"] + ([] if warning else ["complete"])
    need(stages[-len(tail):] == tail and all(stages.count(stage) == 1 for stage in tail)
         and stages.count("complete") == int(not warning) and "close_doc" in stages
         and "modules_startup" in stages and stages.index("modules_startup") < stages.index("ready") < stages.index("close_doc")
         and not any(stage.startswith("dual_") for stage in stages)
         and all(a["offset_ms"] <= b["offset_ms"] for a,b in zip(events, events[1:])), "shutdown trace order")
    for phase in ("startup", "pre_shutdown", "pre_close"):
        snap = read(lab/("modules-"+phase+".json"))
        names = [n.casefold() for n in snap["names"]]
        index = stages.index("modules_"+phase)
        need(snap["phase"] == phase and snap["pid"] == pid and snap["started_utc_ticks"] == owner["started_utc_ticks"]
             and snap["frame"] == w["frame"] and snap["window_thread_id"] == w["window_thread_id"]
             and timestamp(events[index-1]["utc"]) <= timestamp(snap["utc"]) <= timestamp(events[index]["utc"])
             and select("modules_"+phase) == [dict(count=len(names))]
             and "sldworks.exe" in names and "mechrunbook.addin.dll" not in names, "unexpected module or process")
    pre, post = before["observed"], after["logs"]
    channels = {"Application": [1000, 1001, 1002, 1023, 1026], "System": [26]}
    need(len(before["hashes"]) == 5 and all(re.fullmatch("[a-f0-9]{64}", v) for v in before["hashes"])
         and before["preferences"] and pre["from"] == post["from"]
         and all(log["hits"] == log["cad_pids"] == [] and log["year"] == before["application"]["year"]
                 and all(log["channels"][name]["ids"] == ids for name, ids in channels.items()) for log in (pre, post)),
         "missing input, settings or incident evidence")
    for log in (pre, post):
        start = timestamp(log["from"])
        need(0 < (timestamp(log["through"])-start).total_seconds() <= 7200 and
             all(timestamp(log["channels"][k]["oldest"]) <= start and
                 type(log["channels"][k]["examined"]) is int and log["channels"][k]["examined"] >= 0
                 for k in channels), "incomplete Windows event log coverage")
    # Insert host and ready-file timestamps at their native positions between trace entries.
    times = [pre["from"], pre["through"], s["started"], s["worker_start_utc"], w["started"]]
    between = {"spawning": w["sw_start_utc"], "ready": ready["utc"], "wait_exit": w["sw_exit_utc"]}
    for event in events:
        times.append(event["utc"])
        if event["stage"] in between:
            times.append(between[event["stage"]])
    times.extend([w["finished"], s["worker_exit_utc"], s["finished"], post["through"]])
    observed = [timestamp(t) for t in times]
    need(observed == sorted(observed), "host closed early or outside the monitored interval")
    return dict(functional_status="PASS", exit_status="WARNING" if warning else "PASS",
                sw_exit_code=w["sw_exit_code"], sw_exit_hex=w["sw_exit_hex"], supervisor_exit_code=exe["code"],
                worker_exit_code=s["worker_exit_code"], native_component_passed=s["native_component_passed"],
                strict_receipt=not warning)


def session(root, intake=None, manifest=None, expect_sha256=None):
    return _session(root, intake, manifest, expect_sha256, False)[:3]


def _session(root, intake, manifest, expect_sha256, functional, *, package=None):
    lab = root / "lab"
    read = lambda p: decode(p.read_bytes())
    supervisor, worker = [read(lab / (k + ".json")) for k in ("supervisor", "worker")]
    warning = (functional and supervisor.get("sw_exit_code") == worker.get("sw_exit_code") == -1073741819
               and supervisor.get("sw_exit_hex") == worker.get("sw_exit_hex") == "0xC0000005")
    need(warning or (supervisor.get("sw_exit_code") == worker.get("sw_exit_code") == 0
         and supervisor.get("sw_exit_hex") == worker.get("sw_exit_hex") == "0x00000000"
         and supervisor.get("worker_exit_code") == 3 and supervisor.get("native_component_passed") is True
         and not supervisor.get("error") and not worker.get("error")), "failed native run or abnormal exit")
    data = read(lab/"results.json")
    before, after = [read(root / (k + ".json")) for k in ("before", "after")]
    operation = data["operation"]
    lead = fnum(data["requested_lead_mm_rev"])
    need(supervisor["sw_pid"] == worker["sw_pid"] == after["pid"] == supervisor["owner"]["pid"] > 0
         and supervisor["job"] == worker["job"] == supervisor["owner"]["job"]
         and worker["stage"] == ("exit_observed" if warning else "complete") and worker["session_removed"] is True
         and (warning or worker["bytes_unchanged"] is True)
         and supervisor["template_sha256"] == worker["template_sha256"] == before["hashes"][2:]
         and supervisor["sw_exit_utc"] == worker["sw_exit_utc"]
         and supervisor["sw_exit_confirmed"] is worker["sw_exit_confirmed"] is True
         and supervisor["job_empty"] is worker["documents_closed"] is worker["save_reopen_verified"] is True
         and supervisor["load_mode"] == worker["load_mode"] == "none"
         and supervisor["axis_mode"] == worker["axis_mode"] == before["axis"] == operation
         and supervisor["lead_mm_rev"] == worker["lead_mm_rev"] == before["lead_mm"] == lead,
         "operation, ownership, shutdown or reopen mismatch")
    need(data["manual_drag_verified"] is False and data["engineering_release"] is False, "release flags")
    if not warning:
        checked = read(root/"checked.json")
        need(checked["evidence_sha256"] == digest(lab/"results.json") and checked["native_examples_verified"] is True,
             "receipt")
    checks = after["checks"]
    need(all(checks.get(k) is True for k in ("no_incident", "no_cad", "same_settings", "unregistered",
         "unchanged", "no_session")) and all(x is True for x in checks.values())
         and before["preferences"] == after["preferences"] and before["registered"] is False
         and not after["logs"]["hits"] and not after["logs"]["cad_pids"], "postflight")
    observed = inventory(lab/"models") if package is None else package.output(operation, lab/"models")
    need(data["sha256"] == observed, "model files changed")
    events = [decode(l) for l in (lab/"events.jsonl").read_bytes().splitlines()]
    select = lambda stage: [e["details"] for e in events if e["stage"] == stage]
    need(all(v["frame"] == worker["frame"] and v["frameThread"] == worker["window_thread_id"]
             for v in select("view_window")), "viewport does not belong to verified host frame")
    need(events and events[-1]["stage"] == worker["stage"] and not any("failure" in e["stage"] for e in events)
         and select("spawned") == [supervisor["owner"]] and select("ready") == [{"mode": operation, "lead_mm_rev": lead}]
         and len(select("exit_observed")) == 1 and select("exit_observed")[0]["exited"] is True
         and select("exit_observed")[0]["removed"] is True, "incomplete trace or mismatched owner")
    check_pair(before, checks, lead)
    check_intake(operation, before, checks, intake, manifest, expect_sha256)
    if package is None:
        check_source(data, before, checks, select)
    else:
        package.inputs(root, data, before, checks, select)
    report = functional_exit(root, supervisor, worker, before, after, events, warning) if functional else None
    return data, events, supervisor["sw_pid"], report


def title_block(notes, part, lead, changed=False):
    codes = [n["text"] for n in notes if n["source"] == '$PRP:"MR_DrawingNo"']
    names = [n["text"] for n in notes if n["source"] == '$PRP:"MR_DrawingName"']
    scales = [n["text"].replace(" ", "") for n in notes
              if re.fullmatch(r'\$PRP:"SW-[^"]*\(Sheet Scale\)"', n["source"] or "")]
    linked = [n["text"].replace(" ", "") for n in notes
              if (n["source"] or "").replace(" ", "") == '导程$PRPSHEET:"MR_Lead_mm"mm/转']
    need(set(codes) == {"MR-P01" if part else "MR-A01"} and set(names) == {"滚珠丝杠" if part else ("丝杠直线模组" if changed else "伺服直线模组")}
         and set(scales) == {"1:1" if part else "1:2"} and linked == ["导程"+lead+"mm/转"]
         and any("材料及公差未定，禁止据此加工" in n["text"] for n in notes)
         and not any("图样名称" in n["text"] or "图样代号" in n["text"] for n in notes), "wrong or detached title/lead")


def bill_links(bill, views, balloons, folder, lead, instances=OCCURRENCES):
    need(bill["name"] and bill["instances"] == 13 and bill["property"] == "MR_Lead_mm" and
         len(bill["rows"]) == 11 and sorted(bill["columns"]) in ([0, 201, 202, 203], [201, 202, 203, 204]), "wrong BOM")
    cols = bill["columns"]
    custom, = [j for j, key in enumerate(cols) if key in (0, 204)]
    numbered = {}
    for i, row in enumerate(bill["rows"], 1):
        n, code, cells = row["number"], row["partNumber"], row["cells"]
        file = code + ".SLDPRT"
        occurrences = [key for key, value in instances.items() if value == file]
        need(occurrences and row["i"] == i and n == str(i) and file not in numbered.values()
             and len(cells) == 4 and cells[cols.index(202)] == n and cells[cols.index(201)] == code
             and cells[cols.index(203)] == str(len(occurrences)) and row["count"] == len(occurrences)
             and cells[custom] == (lead if file == PART else "")
             and Counter(c["instance"] for c in row["components"]) == Counter(occurrences)
             and all(original(c["path"]) == folder/file for c in row["components"]), "wrong BOM item, instance, lead or quantity")
        numbered[n] = file
    need(Counter(b["number"] for b in balloons) == Counter(numbered.keys()), "missing or duplicate balloon")
    links = {v["name"] for v in views if v["bom_link"] is True and v["bom_name"] == bill["name"]}
    for b in balloons:
        need(b["view"] in links and b["linked"] is True and b["dangling"] is False and b["style"] == 2
             and b["text"] == b["number"] and b["attachments"] == len(b["targets"]) == 1
             and original(b["targets"][0]) == folder/numbered[b["number"]], "detached or mislabelled balloon")


def sheet_geometry(views, dims, file, folder, custom_view, hatch_count=14):
    part = file == PART
    scale = 1 if part else .5
    need(len(views) == len({v["name"] for v in views}) == 4 and custom_view == views[0]["name"]
         and [v["type"] for v in views] == [7, 7, 7, 2] and len({v["orientation"] for v in views[:3]}) == 3
         and all(v["orientation"] and v["cut"] is None for v in views[:3]), "missing or duplicate projections")
    cut = views[-1]["cut"]
    need(cut and cut["label"] == "A" and cut["partial"] is False and cut["auto_hatch"] is True
         and cut["hatches"] == (1 if part else hatch_count) and len(cut["line"]) == 12, "invalid section")
    line = cut["line"]
    need(all(close(line[i], 0) for i in (0, 2, 3, 5, 6, 8, 9, 11)) and
         line[1] < line[4] < 0 < line[10] < line[7] and line[1] < (-.018 if part else -.050)
         and line[7] > (.018 if part else .045), "section line misses centre or encroaches on end view")
    for i, v in enumerate(views):
        need(original(v["loaded_model"]) == original(v["reference"]) == folder/file and v["visible"] is True
             and v["stale"] is False and close(v["scale"], (1/3 if part else .25) if i == 2 else scale),
             "stale, mis-scaled or wrong drawing view")
        box = v["box"]
        need(len(box) == 4 and .025 < box[0] < box[2] < .415 and .005 < box[1] < box[3] < .292, "view outside sheet")
        for other in views[:i]:
            b = other["box"]
            need(box[0] > b[2] or b[0] > box[2] or box[1] > b[3] or b[1] > box[3], "overlapping views")
    required = ([16, 24], [4, 26, 246]) if part else ([120], [318])
    need(len(dims) == len({d["FullName"] for d in dims}) == sum(map(len, required)), "wrong dimension count")
    for i, expected in enumerate(required):
        group = [d for d in dims if d["view"] == views[i]["name"]]
        need(len(group) == len(expected) and all(close(x, y, .001) for x, y in zip(sorted(d["mm"] for d in group), expected))
             and all(d["overridden"] is False and d["dangling"] is False and d["Type2"] == (6 if part and not i else 2)
                     and d["attachments"] == (2 if part and i else 1) for d in group), "missing or detached dimensions")


def sheet_trace(block, file, drw, phase, folder, lead, change=None):
    # Reconstruct the readback from the trace before comparing it to results.json.
    get = lambda kind: [r["details"] for r in block if r["stage"] == "axis_sheet"+kind]
    header, = get("")
    notes, = get("_notes")
    part = file == PART
    loaded = [str(folder/name) for name in ({file} if part else (change["models"] if change else MODELS))]
    loaded.append("" if phase == "create" else str(folder/drw))
    props = header["props"]
    need(header["phase"] == notes["phase"] == phase and header["file"] == notes["file"] == file
         and Counter(header["loaded"]) == Counter(loaded) and header["views"] == 4 and header["LengthUnit"] == 0
         and props[4] == 1 and props[5:7] == [.42, .297] and fnum(props[3]) > 0
         and close(props[2], props[3]*(1 if part else .5)),
         "loaded drawing inventory, units, scale or projection")
    value = notes["resolved"]
    need(notes["evaluated"] is True and notes["linked"] is False and notes["raw"] == value and
         close(float(value), lead) and close(notes["leadMm"], lead), "unresolved lead")
    title_block(notes["notes"], part, value, change is not None)
    views, dims, balloons = get("_view"), get("_dimension"), get("_balloon")
    sheet_geometry(views, dims, file, folder, header["CustomPropertyView"], change["hatches"] if change else 14)
    tables, cells, rows = get("_bom"), get("_bom_cells"), get("_bom_row")
    bill = None
    if part:
        need(not tables and not cells and not rows and not balloons, "unexpected part BOM")
    else:
        table, = tables
        headings = {202: "序号", 201: "零件代号", 203: "数量", 0: "导程 / mm", 204: "导程 / mm"}
        need(table["TableType"] == table["AnchorType"] == 1 and table["RowCount"] == len(cells) == 12 and
             cells[0]["i"] == cells[0]["count"] == 0 and cells[0]["cells"] == [headings.get(t) for t in table["cols"]] and
             cells[1:] == [{k: v for k, v in r.items() if k != "components"} for r in rows], "BOM trace mismatch")
        x, y = table["position"][:2]
        widths, heights = table["widths"], table["heights"]
        need(len(widths) == 4 and len(heights) == 12 and min(widths) >= .012 and min(heights) >= .006 and
             .28 <= x < x+sum(widths) < .415 and .145 < y-sum(heights) < y < .26, "BOM outside reserved area")
        bill = dict(name=table["Name"], position=table["position"], widths=table["widths"], heights=table["heights"],
                    columns=table["cols"], property=table["property"], rows=rows, instances=sum(r["count"] for r in rows))
        bill_links(bill, views, balloons, folder, value, change["instances"] if change else OCCURRENCES)
    return dict(phase=phase, file=file, lead_mm=lead, lead_property=value, loaded=header["loaded"], first_angle=True,
                units="mm", props=props, notes=notes["notes"], views=views, dimensions=dims, bill=bill,
                balloons=balloons, unballooned=[])


def drawings(data, lead, events, change=None):
    mode = change["mode"] if change else DRAW_MODES[data["operation"]]
    sheets = data["axis_drawings_"+mode]
    select = lambda stage: [e["details"] for e in events if e["stage"] == stage]
    folder = model_folder(select)
    starts = select("axis_drawing_start")
    need([s["model"] for s in sheets] == [PART, AX] and len(starts) == 2 and not select("axis_drawing_issue")
         and select("axis_drawing_findings") == [{"mode": mode, "issues": []}], "incomplete drawing audit")
    blocks = []
    for e in events:
        if e["stage"] == "axis_sheet":
            blocks.append([])
        if e["stage"].startswith("axis_sheet"):
            need(bool(blocks), "sheet event without header")
            blocks[-1].append(e)
    phases = ["reopened"] if mode == "verify" else [mode, "reopened"]
    need(len(blocks) == 2*len(phases), "missing drawing pass")
    for sheet, start in zip(sheets, starts):
        name = sheet["model"]
        stem = PureWindowsPath(name).stem
        drw, pdf = stem+".SLDDRW", stem+".pdf"
        need(start == dict(file=name, drw=drw, pdf=pdf, mode=mode, leadMm=lead) and
             sheet["drw"] == drw and sheet["pdf"] == pdf and sheet["sha256"] == data["sha256"][drw]
             and sheet["pdf_sha256"] == data["sha256"][pdf], "wrong drawing references")
        for phase in phases:
            observed = sheet_trace(blocks.pop(0), name, drw, phase, folder, lead, change)
        need(observed == sheet["audit"], "drawing summary differs from reopened native trace")
    if mode != "verify":
        need(select("axis_publish") == [dict(drawing=s["drw"], source=s["sha256"], pdf=s["pdf"],
             ok=True, e=0, w=0) for s in sheets], "preview not published from sealed drawing")
    hatches = select("axis_section_hatches")
    need([(h["file"], h["phase"]) for h in hatches] == [(n, phase) for n in (PART, AX) for phase in phases]
         and all(h["types"] == [2]*(1 if h["file"] == PART else (change["hatches"] if change else 14)) for h in hatches),
         "missing native section hatches")
    masses = select("axis_title_mass")
    need([m["file"] for m in masses] == [PART, AX], "missing title masses")
    for m, sheet in zip(masses, sheets):
        part = m["file"] == PART
        notes = [n for n in sheet["audit"]["notes"] if n["source"] == m["source"]]
        need(m["instances"] == (1 if part else 13) and m["source"] == '$PRPSHEET:"质量"'
             and len(notes) == 1 and close(float(notes[0]["text"]), m["titleMass"])
             and close(m["total"], m["titleMass"], .000501), "incorrect title mass")
        if "mechanism" in data:
            total = sum(r["mass_kg"] for r in data["mechanism"]["parts"] if not part or r["file"] == PART)
            need(close(total, m["total"]), "title mass differs from assembly solids")
    return dict(sheets=2, views=8, sections=2, dimensions=7, items=11, parts=13, balloons=11,
                title_kg=[m["titleMass"] for m in masses])


def variant_pitch(edit, events, lead):
    """Check the dimension write between the two reads on the editable assembly."""
    previous = fnum(edit["previous_lead_mm_rev"])
    need(.5 <= previous <= 20 and .5 <= fnum(lead) <= 20 and close(edit["lead_mm_rev"], lead)
         and not close(previous, lead, 1e-5), "variant pitch unchanged or invalid")
    watched = {"axis_open_edit", "axis_property", "axis_save_edit", "axis_lead", "axis_modify",
               "axis_modified", "axis_dim_set", "axis_create_lead"}
    trace = [(e["stage"], e["details"]) for e in events if e["stage"] in watched]
    order = [d["phase"] if stage == "axis_lead" else stage for stage, d in trace]
    need(order == ["before_variant", "axis_open_edit", "axis_property", "axis_save_edit",
                   "axis_open_edit", "pre_edit", "pre_dimension", "axis_dim_set", "written",
                   "axis_property", "axis_save_edit", "after_variant", "reopened", "after_motion"],
         "variant edit history")
    dim = "D1@MR_Lead@ServoAxis.Assembly"
    targets = iter((PART, AX))
    target = None
    for stage, row in trace:
        if stage == "axis_open_edit":
            target = next(targets)
            need(row["file"] == target and row["e"] == 0 and row["w"] & ~(2 | 32 | 8192) == 0,
                 "variant edit target")
        elif stage == "axis_save_edit":
            need(row["file"] == target and row["ok"] is True and row["e"] == row["w"] == 0,
                 "variant save target")
        elif stage == "axis_property":
            need(row.get("key") == "MR_Lead_mm" and type(row.get("code")) is int and row["code"] == 0
                 and row.get("linked") is False and isinstance(row.get("value"), str)
                 and row["value"] == row.get("raw") == row.get("resolved") and close(float(row["resolved"]), lead),
                 "variant lead property "+target)
        elif stage == "axis_dim_set":
            need(type(row.get("status")) is int and row["status"] == 0 and row.get("FullName") == dim
                 and close(row.get("SystemValue"), lead*.001, 1e-9), "variant pitch dimension write")
        elif stage == "axis_lead":
            value = previous if row["phase"] in ("before_variant", "pre_edit", "pre_dimension") else lead
            dims = row.get("dims")
            need(row["RevolutionType"] == 1 and row["Reverse"] is False and close(row["RevolutionVal"]*1000, value)
                 and isinstance(dims, list) and len(dims) == 1 and dims[0].get("FullName") == dim
                 and close(dims[0].get("SystemValue"), value*.001, 1e-9), "variant pitch history")


def audit(root, intake=None, manifest=None, expect_sha256=None):
    data, events, pid = session(root, intake, manifest, expect_sha256)
    return audit_observations(root, data, events, pid)


def audit_functional(root, intake=None, manifest=None, expect_sha256=None):
    """Read-only functional verdict. Never issue a receipt or authorize an upstream input."""
    data, events, pid, report = _session(root, intake, manifest, expect_sha256, True)
    result = audit_observations(root, data, events, pid)
    return {**result, **report}


def document_actions(data, events, select):
    """Match the model and drawing opens, saves and rebuilds to the requested operation."""
    mode = data["operation"]
    sheets = ["BallScrew.SLDDRW", "ServoAxis.SLDDRW"]
    opens = select("open_request")
    saves = select("save_request")
    if mode in ("probe", "build"):
        models = set(data["sha256"])
        need(len(opens) == len(saves) == len(models) and set(opens) == set(saves) == models
             and opens[-1] == saves[-1] == AX, "incomplete build opens or saves")
    else:
        expected = {"verify": (sheets if DRAWINGS <= data["sha256"].keys() else []) + [AX],
                    "variant": [AX, AX, AX], "inspect-drawings": [AX, *sheets],
                    "draw": [AX, PART, sheets[0], AX, sheets[1], AX], "update": [AX, *sheets, AX]}
        need(opens == expected[mode] and saves == (sheets if mode == "draw" else []),
             "wrong opened or saved document sequence")
    need([r["file"] for r in select("open")] == opens and [r["file"] for r in select("save")] == saves
         and [r["file"] for r in select("axis_open_edit")] == ([PART, AX] if mode == "variant" else [])
         and [r["drw"] for r in select("axis_drawing_open_copy")] == (sheets if mode == "update" else []),
         "document request/result mismatch")
    need(all(r["ok"] is True and r["pending"] == 0 and r["doc"] for r in select("rebuild")),
         "failed or pending rebuild")
    for i, event in enumerate(events):
        tag, row = event["stage"], event["details"]
        if tag == "save":
            need(i > 0 and events[i-1]["stage"] == "save_request" and events[i-1]["details"] == row["file"]
                 and row["ok"] is True and row["e"] == row["w"] == 0, "save failed")
        if tag not in ("open", "axis_open_edit", "axis_drawing_open_copy"):
            continue
        file = row["drw"] if tag == "axis_drawing_open_copy" else row["file"]
        mask = 2 | 32 | (0 if tag == "open" else 8192)
        need(row["e"] == 0 and type(row["w"]) is int and row["w"] & ~mask == 0
             and i+1 < len(events) and events[i+1]["stage"] == "rebuild", "invalid open or missing rebuild")
        doc = events[i+1]["details"]["doc"]
        if file in DRAWINGS:
            need(i > 0 and events[i-1]["stage"] == "axis_resolve_request" and
                 events[i-1]["details"] == dict(drw=file, DocumentType=3, Silent=True, ReadOnly=tag=="open",
                 ViewOnly=False, DetailingMode=False, UseLightWeightDefault=False, LightWeight=False, LoadModel=True),
                 "drawing open options")
        stem = PureWindowsPath(file).stem
        need(doc in (file, stem) or (file in DRAWINGS and doc.startswith(stem+" - ")), "rebuilt wrong document")
        if tag == "open":
            j = i-(2 if file in DRAWINGS else 1)
            need(j >= 0 and events[j]["stage"] == "open_request" and events[j]["details"] == file,
                 "read-only open request order")


def viewport_actions(events, select, pid, mode):
    need(len(select("view_window")) == len(select("viewport")) == 1, "missing or duplicate viewport")
    window, view = select("view_window")[0], select("viewport")[0]
    rect = window["rect"]
    need(window["pid"] == window["owner"] == window["ownFrame"] == view["pid"] == pid > 0
         and window["tid"] == window["frameThread"] == view["tid"] > 0
         and window["child"] is window["sized"] is True and window["frame"] and window["hwnd"]
         and window["frame"] != window["hwnd"] and view["file"] == AX and rect == view["rect"]
         and len(rect) == 4 and rect[:2] == [0,0] and 320 <= rect[2] < 32768 and 240 <= rect[3] < 32768,
         "invalid viewport identity or dimensions")
    c, scale = view["c"], fnum(view["scale"])
    need(scale > 0 and view["px"] > 0 and close(view["px"], (view["xAxis"][0]-c[0])*scale*.1)
         and view["yAxis"][1] < c[1] and close(c[0]*scale, rect[2]/2) and close(c[1]*scale, rect[3]/2, 5),
         "invalid viewport projection")
    hits = select("hit")
    need(len(hits) == 2 and all(h["ok"] is True and h["file"] == AX and
         h["name"] == h["input"] == "BallScrew-1" for h in hits), "unconfirmed input pick")
    for hit in hits + select("axis_stop_hit"):
        need(len(hit["xy"]) == 2 and all(type(p) is int and 3 <= p < limit-3
             for p, limit in zip(hit["xy"], rect[2:])), "pick outside viewport")
    stages = [e["stage"] for e in events]
    start = stages.index("view_window")
    segment = ["hit"] + ["viewport_sample"]*5 + ["rebuild", "viewport_sample"]
    sequence = ["view_window", "viewport", "viewport_sample"] + segment*2
    if mode != "probe":
        sequence.append("axis_interference")
    if mode == "verify":
        side = select("axis_side_view")
        need(len(side) == 1 and side[0]["rect"] == rect, "side viewport mismatch")
        sequence.append("axis_side_view")
        for sign in (1, -1):
            count = sum(row["direction"] == sign for row in select("axis_stop_sample"))
            sequence.extend(["axis_stop_hit"] + ["axis_stop_sample"]*(count-1) +
                            ["rebuild", "axis_stop_sample", "axis_interference"])
    need(stages[start:start+len(sequence)] == sequence
         and all(e["details"]["doc"] in (AX, PureWindowsPath(AX).stem)
                 for e in events[start:start+len(sequence)] if e["stage"] == "rebuild"),
         "missing release rebuild or wrong drag order")


def audit_observations(root, data, events, pid):
    """Recompute observations only. The caller must verify host/session evidence separately."""
    mode = data["operation"]
    lead = data["requested_lead_mm_rev"]
    result = dict(operation=mode, requested_mm_rev=lead, host_pid=pid, manual_drag=False,
                  files=len(data["sha256"]), engineering_release=False)
    select = lambda stage: [e["details"] for e in events if e["stage"] == stage]
    document_actions(data, events, select)
    if mode in ("probe", "build"):
        request, = select("axis_create_lead")
        need(request["RevolutionType"] == 1 and request["Reverse"] is False
             and close(request["RevolutionVal"]*1000, lead), "creation request")
    defs = select("axis_lead")
    need(defs and defs[-1]["RevolutionType"] == 1 and defs[-1]["Reverse"] is False and
         close(defs[-1]["RevolutionVal"]*1000, lead), "native pitch readback")
    phases = {"drawing_source": mode in ("draw", "update", "inspect-drawings"),
              "reopened": mode != "inspect-drawings",
              "after_motion": mode not in ("probe", "inspect-drawings")}
    for phase, required in phases.items():
        readback = [r for r in defs if r["phase"] == phase]
        need(len(readback) == int(required) and all(r["RevolutionType"] == 1 and r["Reverse"] is False
             and close(r["RevolutionVal"]*1000, lead) for r in readback), "missing or incorrect pitch phase")
    result["pitch_mm"] = [[d["phase"], 1000*d["RevolutionVal"]] for d in defs]
    if mode in ("probe", "build", "verify", "variant", "draw", "update"):
        viewport_actions(events, select, pid, mode)
        rows = data[AX+"_motion"]
        need(select("viewport_sample") == rows, "trace sample mismatch")
        result["motion"] = motion(rows, lead)
        if mode != "probe":
            order = [e["stage"] for e in events if e["stage"] in ("axis_limit_input", "axis_limits")
                     or (e["stage"] == "axis_lead" and e["details"]["phase"] in ("reopened", "after_motion"))]
            need(order == (["axis_limit_input", "axis_limits"] if mode == "build" else [])
                 + ["axis_lead", "axis_limits", "axis_lead"], "travel limit readback order")
            result["assembly"] = mechanism(data, select, lead)
        if mode == "verify":
            samples = data["stop_samples"]
            need(select("axis_stop_sample") == samples, "stop trace sample mismatch")
            initial = next(t["travel_mm"] for t in rows[-1]["train"] if t["id"] == "Table-1")
            result["stops"] = stops(samples, lead, select("axis_stop_hit"), initial)
            markers = [(e["stage"], e["details"]["direction"]) for e in events
                       if e["stage"] in ("axis_stop_hit", "axis_stop_sample")]
            need(markers == [(stage, sign) for sign in (1, -1) for stage in
                 ["axis_stop_hit"] + ["axis_stop_sample" for r in samples if r["direction"] == sign]],
                 "stop pick order")
    if mode in ("draw", "update", "inspect-drawings") or (mode == "verify" and "ServoAxis.SLDDRW" in data["sha256"]):
        result["drawings"] = drawings(data, lead, events)
        for file in ("BallScrew.pdf", "ServoAxis.pdf"):
            need((root/"lab/models"/file).read_bytes().startswith(b"%PDF-"), "PDF missing")
    if mode == "variant":
        edit = data["incremental_edit"]
        variant_pitch(edit, events, lead)
        result["changed"] = edit["changed"]
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("--functional", action="store_true",
                   help="report function and exit separately for one axis run, without issuing a receipt")
    p.add_argument("--intake", type=Path, help="also cross-check the separately reviewed 17-file input folder")
    p.add_argument("--manifest", type=Path, help="reviewed intake index")
    p.add_argument("--expect-sha256", help="trusted SHA-256 of the reviewed intake index")
    args = p.parse_args()
    review = audit_functional if args.functional else audit
    print(json.dumps(review(args.run, args.intake, args.manifest, args.expect_sha256), indent=2, allow_nan=False))
