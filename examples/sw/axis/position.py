"""Recheck nonzero axis edits and fresh-process readbacks. No CAD startup or receipt writes."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import runpy

ax = runpy.run_path(str(Path(__file__).with_name("audit.py")))
AX, PART, MODELS, OCC = (ax[k] for k in ("AX", "PART", "MODELS", "OCCURRENCES"))
need, number, same, original, decode, inventory = (ax[k] for k in
    ("need", "fnum", "close", "original", "decode", "inventory"))
DIM = "D1@MR_Lead@ServoAxis.Assembly"
EDIT, CHECK = "position", "position-check"


def reading(row, lead):
    theta, x, y, z = ax["pose"](row["screw"])
    nut, u, v, w = ax["pose"](row["nut"])
    displacement = w-100
    residual = math.remainder(theta-displacement*360/lead, 360)
    need(same(lead, row["lead_mm_rev"]) and max(map(abs, (x, y, z-12, u, v))) < .0001 and
         abs(residual) < .01 and abs(nut) < .001 and abs(displacement) < 65 and
         same(residual, row["phase_error_deg"], 1e-6) and same(theta, row["angle_deg"]) and
         same(displacement, row["travel_mm"]) and same(nut, row["leak_deg"]), "pitch or summary")
    ax["train"](row["train"], theta, displacement)
    return displacement, theta, residual


def drag_motion(data, events, worker):
    drag = data["viewport_drag"]
    view = drag["view"]
    lead = number(view["lead_mm_rev"])
    need(.5 <= lead <= 20 and same(lead, data["requested_lead_mm_rev"]) and
         drag["input"] == "private_WM_MOUSE" and drag["messages"] == 76 and
         drag["manual_drag_verified"] is data["manual_drag_verified"] is data["engineering_release"] is False,
         "scope")
    need(view["file"] == "ServoAxis.SLDASM" and view["driver"] == "Table-1" and
         view["pid"] == worker["sw_pid"] and view["tid"] == worker["window_thread_id"] and
         view["frame"] == worker["frame"] and view["hwnd"] != 0 and view["frame"] != view["hwnd"],
         "private viewport identity")
    left, top, width, height = view["rect"]
    need(left == top == 0 and 320 <= width < 32768 and 240 <= height < 32768, "client bounds")
    pitch = (view["axis"][0]-view["centre"][0])*view["factor"]
    need(number(view["factor"]) > 0 and same(view["centre"][0]*view["factor"], width/2) and
         same(view["centre"][1], view["axis"][1], .01) and same(pitch, view["pitch_pixels"]) and same(pitch, width/4.5, 2) and
         same(view["centre"][1]*view["factor"], height/2, 5), "projection")
    relevant = [e for e in events if e["stage"].startswith("axis_viewport_")]
    samples = drag["samples"]
    need(len(samples) == 21 and len(relevant) == 25, "sample count")
    seq = iter(relevant)

    def take(stage):
        e = next(seq)
        need(e["stage"] == "axis_viewport_"+stage, "event sequence")
        return e["details"]

    need(take("sample") == samples[0] and take("window") == view and
         samples[0]["stage"] == "initial" and samples[0]["direction"] == samples[0]["command_mm"] == 0, "home")
    travel, theta, residual = reading(samples[0], lead)
    need(same(travel, 0, .0001), "off-centre")
    max_residual = abs(residual)
    index = 0
    legs = []
    for direction, steps, target in ((1, 24, 1.2*lead), (-1, 40, -.8*lead)):
        hit = take("hit")
        origin = travel
        x, y = hit["xy"]
        need(hit["direction"] == direction and hit["ok"] is True and hit["steps"] == steps and
             hit["name"] == "Table-1" and same(hit["start"], origin) and same(hit["target"], target) and
             type(x) is type(y) is int and 3 <= x < width-3 and 3 <= y < height-3 and
             same(x, width/2+origin*pitch/lead, .51) and same(y, view["centre"][1]*view["factor"], .51),
             "pick or origin")
        rotation = 0
        path = [("held_"+str(k), origin+(target-origin)*k/steps) for k in range(4, steps+1, 4)]
        for stage, command in path + [("released", target), ("rebuilt", target)]:
            index += 1
            row = take("sample")
            need(row == samples[index] and row["stage"] == stage and row["direction"] == direction and
                 same(row["command_mm"], command), "trace or command")
            measured, azimuth, residual = reading(row, lead)
            delta = math.remainder(azimuth-theta, 360)
            if stage.startswith("held_"):
                need(.025 < direction*(measured-travel)/lead < .45 and
                     same(delta, 360*(measured-travel)/lead, .02), "reversed, stationary or ambiguous step")
            else:
                need(same(measured, travel, .0001) and same(measured, target, .2*lead), "release or rebuild")
            rotation += delta
            max_residual = max(max_residual, abs(residual))
            travel, theta = measured, azimuth
        legs.append(dict(mm=travel-origin, degrees=rotation, mm_rev=(travel-origin)*360/rotation))
    need(same(travel, drag["travel_mm"]) and same(theta, drag["angle_deg"]), "final position")
    need(take("sample")["stage"] == "position_read", "missing post-save readback")
    return dict(samples=len(samples), legs=legs, travel_mm=travel,
                final_angle_deg=theta, max_phase_error_deg=max_residual)


def instance_checks(select, edit, travel, lead):
    phases = (["variant_before", "variant_edit", "position_edit"] if edit else []) + ["position_read"]
    rows = select("axis_instance")
    folder = ax["model_folder"](select)
    need([r["phase"] for r in rows] == [p for p in phases for _ in OCC], "instance phases")
    static = {"AxisFrame-1": (0, 0), "DriveBearing-1": (0, 0), "GuideRail-1": (-42, 0),
              "GuideRail-2": (42, 0), "EndBearing-1": (0, 208), "BasePlate-1": (0, -86),
              "ServoMotor-1": (0, -86)}
    rotary = {"BallScrew-1": 12, "MotorShaft-1": -86, "Coupling-1": -24}
    linear = {"BallNut-1": (0, 100), "Slider-1": (-42, 89), "Slider-2": (42, 89), "Table-1": (0, 83)}
    configs = {}
    for phase in phases:
        group = [r for r in rows if r["phase"] == phase]
        need({r["id"] for r in group} == OCC.keys(), "missing or duplicate instance")
        offset = travel if phase == "position_read" else 0
        for r in group:
            name = r["id"]
            part = name.split("/")[-1]
            parent = "AxisFrame-1" if "/" in name else None
            need(original(r["model"]) == original(r["file"]) == folder/OCC[name] and r["parent"] == parent
                 and r["suppression"] in (2, 3) and r["fixed_to_parent"] is (part in static)
                 and isinstance(r["config"], str) and r["config"] and
                 configs.setdefault(name, r["config"]) == r["config"], "instance reference or configuration")
            angle, x, y, z = ax["pose"](r["pose"])
            if part in static:
                x0, z0 = static[part]
            elif part in rotary:
                x0, z0 = 0, rotary[part]
            else:
                x0, z0 = linear[part]
                z0 += offset
            expected = 360*offset/lead if part in rotary else 0
            need(max(abs(x-x0), abs(y), abs(z-z0)) < .0001 and
                 abs(math.remainder(angle-expected, 360)) < .01, "wrong pose of "+name)
    return {r["id"]: r["pose"] for r in rows if r["phase"] == "position_read"}


def document_steps(events, edit, lead, old):
    tags = [e["stage"] for e in events]
    start = tags.index("ready")+1
    end = tags.index("document_scope_drained")
    sequence = ["axis_copy"]
    opened = ["open_request", "open", "rebuild"]
    instances = ["axis_instance"]*len(OCC)
    mates = ["axis_read_mate"]*len(ax["AXIS_MATES"])
    sample = "axis_viewport_sample"
    if edit:
        sequence += opened+instances+mates+["axis_lead", "close_doc",
            "axis_open_edit", "rebuild", "axis_property", "rebuild", "axis_save_edit", "close_doc",
            "axis_open_edit", "rebuild"]+instances+["axis_lead", "axis_lead", "axis_dim_set",
            "rebuild", "axis_lead", "axis_property", "rebuild", "axis_save_edit", "close_doc"]
        sequence += opened+["axis_lead"]+mates+["close_doc", "axis_open_edit", "rebuild"]+instances
        sequence += ["axis_lead", sample, "axis_viewport_window"]
        for count in (6, 10):
            sequence += ["axis_viewport_hit"]+[sample]*(count+1)+["rebuild", sample]
        sequence += ["rebuild", "axis_save_edit", "close_doc"]
    sequence += opened+instances+["axis_part"]*(len(OCC)-1)+["axis_lead", sample]+mates+["axis_read_mate"]*len(ax["FRAME_MATES"])
    sequence += ["axis_limits", "axis_interference", "close_doc"]
    need(tags[start:end] == sequence and all(t not in sequence for t in tags[:start]+tags[end:]) and
         not set(tags).intersection(("new_doc", "save_request", "save", "axis_drawing_update", "axis_modify",
                                     "axis_modified", "axis_create_lead", "axis_drawing_open_copy", "axis_publish")),
         "unexpected document, edit or viewport sequence")
    edits = iter([PART, AX, AX])
    pitches = iter((["before_variant", "pre_edit", "pre_dimension", "written", "after_variant", "viewport_start"]
                    if edit else [])+["position_read"])
    active = None
    for e in events[start:end]:
        tag, r = e["stage"], e["details"]
        if tag == "open_request":
            need(r == AX, "wrong assembly")
        elif tag in ("open", "axis_open_edit"):
            active = AX if tag == "open" else next(edits)
            mask = 2 | 32 | (8192 if tag == "axis_open_edit" else 0)
            need(r["file"] == active and r["e"] == 0 and type(r["w"]) is int and not r["w"] & ~mask,
                 "open error or warning")
        elif tag == "close_doc":
            need(r["title"] in (active, Path(active).stem), "wrong close")
        elif tag == "rebuild":
            need(r["ok"] is True and r["pending"] == 0 and r["doc"] in (active, Path(active).stem),
                 "failed or wrong rebuild")
        elif tag == "axis_save_edit":
            need(r["file"] == active and r["ok"] is True and r["e"] == r["w"] == 0, "save error")
        elif tag == "axis_property":
            need(r["key"] == "MR_Lead_mm" and r["code"] == 0 and r["linked"] is False and
                 r["value"] == r["raw"] == r["resolved"] and same(float(r["value"]), lead), "lead property")
        elif tag == "axis_dim_set":
            need(r["status"] == 0 and r["FullName"] == DIM and same(r["SystemValue"], lead*.001, 1e-9),
                 "pitch dimension edit")
        elif tag == "axis_lead":
            phase = next(pitches)
            pitch = old if phase in ("before_variant", "pre_edit", "pre_dimension") else lead
            dim, = r["dims"]
            need(r["phase"] == phase and r["RevolutionType"] == 1 and r["Reverse"] is False and
                 dim["FullName"] == DIM and same(dim["SystemValue"], pitch*.001, 1e-9) and
                 same(r["RevolutionVal"]*1000, pitch), "pitch readback")


# Check the analytic envelopes and material inputs of this particular axis.
# The identities come from the assembly graph, not the occurrence order.
GEOMETRY = {
    "BallNut": ((32, 30, 26), (32*30-math.pi*8.1**2)*26, 7850),
    "BallScrew": ((24, 24, 246), math.pi*(64*246+80*4), 7850),
    "DriveBearing": ((44, 51, 12), (44*51-64*math.pi)*12, 7850),
    "BasePlate": ((120, 10, 318), 120*10*318, 2700),
    "GuideRail": ((14, 13, 220), 14*13*220, 7850),
    "ServoMotor": ((60, 63, 60), (60*63-16-64*math.pi)*60, 4100),
    "Table": ((110, 10, 60), 110*10*60, 2700),
    "Slider": ((22, 42, 48), (22*36+2*4*6)*48, 7850),
    "Coupling": ((28, 28, 20), 132*math.pi*20, 2700),
    "MotorShaft": ((16, 16, 72), 64*math.pi*72, 7850),
}
GEOMETRY["EndBearing"] = GEOMETRY["DriveBearing"]


def geometry(parts, poses):
    need(len(parts) == len(OCC)-1 and {p["id"] for p in parts} == OCC.keys()-{"AxisFrame-1"}, "part identities")
    for p in parts:
        name = p["id"]
        stem = Path(OCC[name]).stem
        dimensions, volume, density = GEOMETRY[stem]
        body = p["body_properties_si"]
        diameter = {"BallScrew": 16, "MotorShaft": 16, "Coupling": 28}.get(stem, 0)
        role = "rotary" if diameter else "linear" if stem in ("Table", "Slider", "BallNut") else "fixed"
        need(OCC[name] == p["file"] and p["pose"] == poses[name] and p["motion"] == role and
             len(p["dimensions_mm"]) == 3 and all(same(x, y, .0001) for x, y in zip(dimensions, p["dimensions_mm"]))
             and same(p["length_mm"], dimensions[-1], .0001) and same(p["diameter_mm"], diameter, .0001)
             and same(p["volume_mm3"], volume, .02) and same(body[3]*1e9, volume, .02)
             and same(density, p["density_kg_m3"]) and same(density, p["document_density_kg_m3"])
             and same(body[5], volume*density*1e-9, 1e-7) and same(body[5], p["mass_kg"])
             and same(body[8], p["inertia_kg_m2"], 1e-12) and body[8] > 0, "part geometry or mass "+name)


RECORDS = {"before.json", "after.json", "checked.json", "lab/supervisor.json", "lab/worker.json",
           "lab/events.jsonl", "lab/results.json"}


class Package:
    @staticmethod
    def output(mode, folder):
        need(mode in (EDIT, CHECK), "not a positioning run")
        return inventory(folder)

    @staticmethod
    def inputs(root, data, before, checks, select):
        parent = before["position_parent"]
        copy, = select("axis_copy")
        src, dst = original(copy["source"]), ax["model_folder"](select)
        old, new = before["source_sha256"], data["sha256"]
        records = parent["evidence_sha256"]
        need(src == original(parent["run"])/"lab"/"models" and
             src.parents[1] != dst.parents[1] and src.parents[1] not in dst.parents and
             dst.parents[1] not in src.parents and copy["includePdf"] is False and
             checks["source_unchanged"] is checks["position_parent_unchanged"] is True and
             old == parent["files"] == copy["artifacts"] and old.keys() == new.keys() == MODELS and
             records.keys() == RECORDS and all(re.fullmatch("[a-f0-9]{64}", h)
                                              for h in [*records.values(), *old.values(), *new.values()]),
             "source snapshot, relocation or inventory")
        lead = data["requested_lead_mm_rev"]
        if data["operation"] == EDIT:
            edit = data["incremental_edit"]
            saves = select("axis_save_edit")
            need(parent["operation"] in ("build", "variant") and .5 <= number(parent["lead_mm"]) <= 20 and
                 not same(parent["lead_mm"], lead, 1e-5) and same(edit["previous_lead_mm_rev"], parent["lead_mm"]) and
                 same(edit["lead_mm_rev"], lead) and edit["before"] == old and edit["changed"] == [PART, AX] and
                 {f for f in old if old[f] != new[f]} == {PART, AX} and len(saves) == 3 and
                 [r["original"] for r in saves[:2]] == [old[PART], old[AX]] and
                 re.fullmatch("[a-f0-9]{64}", saves[2]["original"]) and
                 saves[2]["original"] not in (old[AX], new[AX]), "wrong pitch edit or save identity")
        else:
            need(parent["operation"] == EDIT and new == old and same(parent["lead_mm"], lead) and
                 same(parent["travel_mm"], data["position"]["travel_mm"]) and
                 not ({"incremental_edit", "viewport_drag"} & data.keys()), "modified read-only relocation")


def verify_parent(parent, folder):
    """Optional explicit cross-check. Never dereference paths embedded in logs."""
    folder = Path(os.path.abspath(folder))
    need(folder.resolve() == folder and not folder.is_symlink() and
         all((folder/f).resolve() == folder/f and (folder/f).is_file() for f in RECORDS) and
         parent["evidence_sha256"] == {f: ax["digest"](folder/f) for f in RECORDS}, "parent receipt differs")
    result = audit(folder) if parent["operation"] == EDIT else ax["audit"](folder)
    worker = decode((folder/"lab/worker.json").read_bytes())
    need(result["operation"] == parent["operation"] and result["host_pid"] == parent["host_pid"] and
         worker["job"] == parent["job"] and same(result["requested_mm_rev"], parent["lead_mm"]) and
         inventory(folder/"lab/models") == parent["files"] and
         (parent["operation"] != EDIT or same(parent["travel_mm"], result["travel_mm"])), "parent linkage")


def audit(root: Path, parent=None):
    """Strict only. A nonzero host exit is never eligible for use as a parent."""
    return _review(root, parent, False)


def audit_functional(root: Path, parent=None):
    """Separate a fully evidenced late access violation from the mechanical result."""
    return _review(root, parent, True)


def _review(root, parent, functional):
    root = Path(os.path.abspath(root))
    need(root.resolve() == root and not root.is_symlink(), "unexpected run directory")
    data, events, pid, report = ax["_session"](root, None, None, None, functional, package=Package)
    read = lambda path: decode((root/path).read_bytes())
    worker, supervisor = read("lab/worker.json"), read("lab/supervisor.json")
    before, after = read("before.json"), read("after.json")
    if not functional:
        report = ax["functional_exit"](root, supervisor, worker, before, after, events, False)
    source = before["position_parent"]
    if parent is not None:
        verify_parent(source, parent)
    select = lambda stage: [e["details"] for e in events if e["stage"] == stage]
    need(type(source["host_pid"]) is int and pid != source["host_pid"] > 0 and worker["job"] != source["job"] and
         re.fullmatch("MR_[a-f0-9]{32}", source["job"]) and worker["sw_visible"] is True and
         select("document_scope_drained") == [{"documents": 0}] and
         all(w["document_scope_drained"] is True and w["application_rcw_remaining"] == 0 and
             w["manual_drag_verified"] is w["engineering_release"] is False
             for w in (worker, supervisor)), "process, Job or cleanup")
    mode, position = data["operation"], data["position"]
    edit = mode == EDIT
    lead, travel = data["requested_lead_mm_rev"], number(position["travel_mm"])
    need(position["edited"] is edit and same(position["lead_mm_rev"], lead) and
         .5 <= lead <= 20 and -lead < travel < -.6*lead, "operation or nonzero target")
    document_steps(events, edit, lead, source["lead_mm"])
    poses = instance_checks(select, edit, travel, lead)
    need(select("axis_part") == position["parts"], "part trace")
    geometry(position["parts"], poses)
    mates, frame = position["mates"], position["frame"]
    ax["mate_links"](mates, ax["AXIS_MATES"])
    ax["mate_links"](frame, ax["FRAME_MATES"])
    need(select("axis_read_mate") == mates*(3 if edit else 1)+frame, "mate topology changed")
    lower, upper = position["limits"]
    limit, = select("axis_limits")
    need(limit["IsAdvancedMate"] is True and limit["FlipDimension"] is False and limit["MateAlignment"] == 1
         and same(lower, -65) and same(upper, 65) and same(limit["MinimumDistance"]*1000-88, lower)
         and same(limit["MaximumDistance"]*1000-88, upper) and
         same(limit["Distance"]*1000, 88+travel, .0001), "stroke limits or saved distance")
    check, = position["interference"]
    need(select("axis_interference") == [check] and check["count"] == check["returned"] == 0 and
         check["stage"] == "position_read" and same(check["travel_mm"], travel, .0001) and
         check["TreatCoincidenceAsInterference"] is check["TreatSubAssembliesAsComponents"] is False,
         "sampled interference")
    final = select("axis_viewport_sample")[-1]
    measured, angle, residual = reading(final, lead)
    need(final["direction"] == 0 and final["stage"] == "position_read" and
         same(final["command_mm"], travel) and same(measured, travel, .0001) and
         poses["BallScrew-1"] == final["screw"] and poses["BallNut-1"] == final["nut"] and
         all(poses[f["id"]] == f["pose"] for f in final["train"]), "reopened pose mismatch")
    result = dict(operation=mode, requested_mm_rev=lead, travel_mm=travel, host_pid=pid,
                  readback_mm=measured, readback_deg=angle, phase_error_deg=residual,
                  parent_pid=source["host_pid"], parent_replayed=parent is not None,
                  mates=len(mates)+len(frame), instances=len(poses), files=len(data["sha256"]),
                  continuous=False, manual_drag_verified=False, engineering_release=False)
    if edit:
        result["motion"] = drag_motion(data, events, worker)
        need(same(result["motion"]["travel_mm"], travel), "drag differs from saved pose")
    else:
        need(all(same(w["expected_position_mm"], travel) for w in (worker, supervisor)), "wrong saved position")
    return {**result, **report}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--parent", type=Path, help="Also recheck the explicit parent run and evidence hashes")
    parser.add_argument("--functional", action="store_true", help="Separate the motion and exit verdicts")
    args = parser.parse_args()
    review = audit_functional if args.functional else audit
    print(json.dumps(review(args.root, args.parent), indent=2, allow_nan=False))
