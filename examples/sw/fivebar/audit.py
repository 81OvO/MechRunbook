"""Audit a five-bar capture, its CAD input lineage and native motion offline."""
import argparse
import json
from pathlib import Path
from math import pi
import runpy

HERE = Path(__file__).resolve().parent
p = runpy.run_path(str(HERE/"package.py"))
ax = p["common"]["base"]
need, digest, scan = (p[k] for k in ("need", "digest", "scan"))
original, close = (ax[k] for k in ("original", "close"))
build, draw, verify = p["MODES"]
rigid, flex, sheet = "FiveRigid.SLDASM", "FiveBar.SLDASM", p["SHEET"]
parts = {f for f in p["MODELS"] if f.endswith(".SLDPRT")}


class Project:
    NO_LEAD = True

    @staticmethod
    def output(mode, folder):
        need(mode in p["MODES"], "unknown five-bar operation")
        return scan(folder, p["OUTPUTS"][mode])

    @staticmethod
    def inputs(root, data, before, checks, select):
        mode = data["operation"]
        first, = select("five_project")
        last, = select("five_end")
        old, new = before["source_sha256"], data["sha256"]
        folder = original(first["dir"])
        need(folder.name == "models" and folder.parent.name == "lab" and first["mode"] == mode
             and first["input"] == old and last == dict(mode=mode, output=new)
             and new[rigid] != new[flex] and before["intake_sha256"] is None and
             not before["paired_parents"], "inconsistent project or mode")
        p["check_output"](mode, new, old)
        if mode in (build, p["ISSUE"]):
            need(first["source"] is None and before["change_sha256"] is None
                 and not (root/"reviewed-copy").exists() and not (root/"reviewed-index.json").exists(),
                 "unrequested build input")
        else:
            index = root/"reviewed-index.json"
            need(original(first["source"]) == folder.parents[1]/"reviewed-copy"
                 and index.read_bytes() == p["encoded"](mode, old) and digest(index) == before["change_sha256"]
                 and old == scan(root/"reviewed-copy", p["INPUTS"][mode]) and
                 all(checks[k] is True for k in ("copy_unchanged", "source_unchanged", "approval_unchanged")),
                 "unsealed project")


def drawing(data, select, mode, folder, root):
    item, = select("five_sheet")
    need(item == data["five"]["sheet"] and item["verify"] is (mode in (verify, p["REOPEN"]))
         and item["LengthUnit"] == 0 and item["props"][4] == 1 and item["props"][2] == item["props"][3]
         and close(item["props"][5], .42) and close(item["props"][6], .297), "invalid sheet properties")
    need(select("axis_resolve_request") == [dict(drw=sheet, DocumentType=3, Silent=True,
         ReadOnly=True, ViewOnly=False, DetailingMode=False, UseLightWeightDefault=False, LightWeight=False,
         LoadModel=True)], "unresolved or lightweight drawing")
    loaded = [original(n) for n in item["loaded"]]
    expected = p["MODELS"] - {rigid} | {sheet}
    need(len(loaded) == len(expected) and {n.name for n in loaded} == expected,
         "incomplete resolved document set")
    need(all(n.parent == folder and n.name in p["FULL"] for n in loaded) and folder/flex in loaded,
         "drawing resolved outside the project")
    notes = item["notes"]
    for key, value in [("MR_DrawingNo", "MR-F05"), ("MR_DrawingName", "平面五杆机构")]:
        need(any(n["source"] == '$PRP:"'+key+'"' and n["text"] == value for n in notes), "title reference")
    need(any("禁止据此加工" in n["text"] for n in notes), "absent limitation")
    labels = {(n["text"] or "").replace(" ", "") for n in notes}
    parameters = ({"机构参数/mm固定轴距120曲柄中心距40连杆中心距100"} if mode in p["DELIVERY"] else
                  {"固定轴距120曲柄中心距40","连杆中心距100初角30°/150°"})
    need(parameters | {"正视图1:1","左视图1:1","等轴测1:2"} <= labels
         and any(n["text"] == "0.152" and n["source"] == '$PRPSHEET:"质量"' for n in notes)
         and any(n["text"] == "1:1" and "(Sheet Scale)" in n["source"] for n in notes), "title mass, scale or notes")
    views = item["views"]
    need(any(v["standard"] == 1 and v["name"] == item["CustomPropertyView"] for v in views)
         and len({v["config"] for v in views}) == 1, "drawing reference configuration")
    need(sorted(v["standard"] for v in views) == [1, 3, 7] and len({v["name"] for v in views}) == 3,
         "missing views")
    for v in views:
        x0, y0, x1, y1 = v["box"]
        need(v["visible"] is True and v["stale"] is False and v["config"] and
             original(v["reference"]) == original(v["model"]) == folder/flex and
             close(v["scale"], .5 if v["standard"] == 7 else 1) and 0 < x0 < x1 < .42 and 0 < y0 < y1 < .297,
             "invalid referenced view")
    for i, u in enumerate(views):
        x, y, a, b = u["box"]
        for v in views[:i]:
            X, Y, A, B = v["box"]
            need(a <= X or A <= x or b <= Y or B <= y, "overlapping drawing views")
    pub = select("axis_publish")
    if mode in (draw, p["ISSUE"]):
        need(pub == [dict(drawing=sheet, source=data["sha256"][sheet], pdf="FiveBar.pdf", ok=True, e=0, w=0)],
             "incorrect PDF publication source")
    else:
        need(not pub and not select("axis_property") and not select("axis_open_edit"), "unexpected edit")
    need((root/"lab/models/FiveBar.pdf").read_bytes().startswith(b"%PDF-"), "missing preview")
    return dict(views=3, first_angle=True, millimetres=True, manual_dimensions=True)


def documents(mode, select):
    opened, saved = select("open_request"), select("save_request")
    need([r["file"] for r in select("open")] == opened and [r["file"] for r in select("save")] == saved and
         all(r["e"] == 0 and r["w"] in (0, 2, 32, 34) for r in select("open")) and
         all(r["ok"] is True and r["e"] == r["w"] == 0 for r in select("save")) and
         select("rebuild") and all(r["ok"] is True and r["pending"] == 0 for r in select("rebuild")),
         "document I/O or rebuild mismatch")
    if mode == build:
        need(len(saved) == 7 and set(saved) == p["MODELS"]-{flex} and opened[-2:] == [rigid, flex] and
             len(opened) == 8 and set(opened) == p["MODELS"] and select("new_doc") == [1]*5+[2]*2 and
             len(select("five_initial_placement")) == 4 and not select("five_sheet") and not select("axis_publish"),
             "incomplete five-bar construction")
    elif mode == draw:
        need(saved == [sheet] and opened == [flex, sheet] and select("new_doc") == [3]
             and not select("axis_save_edit") and not select("five_edit_copy") and not select("five_set_flexible"), "drawing sequence")
    else:
        need(not saved and opened == [sheet, rigid, flex] and
             not select("new_doc") and not select("five_initial_placement"), "migration must be read-only")


def rebuilds(events, mode):
    # Match the native work to each rebuild, including the first drawing open.
    stages = [r["stage"] for r in events]
    expected = []
    if mode == build:
        expected = ["axis_property"]*5 + ["open"]*3 + ["mate"] + ["open"]*3 + ["mate",
                    "five_edit_copy", "rebuild", "five_set_flexible"]
    if mode == draw:
        expected = ["open", "axis_placed", "rebuild"]
    if mode != build:
        expected += ["open", "rebuild"]
    if mode != draw:
        expected += ["open"] + ["five_residual"]*2 + ["open"] + ["five_residual"]*5
    indices = [i for i, k in enumerate(stages) if k == "rebuild"]
    need([stages[i-1] for i in indices] == expected, "incomplete or misordered rebuilds")
    for i in indices:
        title = events[i]["details"]["doc"]
        need(isinstance(title,str) and title, "missing document title")
        if stages[i-1] == "open":
            f = events[i-1]["details"]["file"]
            need(Path(f).stem in title, "reopened wrong document")
        elif stages[i-1] == "rebuild":
            need(title == events[i-1]["details"]["doc"], "unexpected document switch")
        elif stages[i-1] in ("five_edit_copy","five_set_flexible"):
            need(Path(flex).stem in title, "wrong flexible copy")
        elif stages[i-1] == "five_residual":
            f = rigid if events[i-1]["details"]["phase"] == "rigid" else flex
            need(Path(f).stem in title, "wrong mechanism after release")


def audit(root, functional=False):
    root = Path(root).absolute()
    data, events, pid, report = ax["_session"](root, None, None, None, True, package=Project)
    need(functional or report["strict_receipt"], "strict audit requires normal shutdown and receipt")
    select = lambda stage: [e["details"] for e in events if e["stage"] == stage]
    folder = original(select("five_project")[0]["dir"])
    mode = data["operation"]
    report.update(operation=mode, host_pid=pid, manual_drag=False, continuous=False,
                  files=len(data["sha256"]), rebuilds=len(select("rebuild")))
    documents(mode, select)
    rebuilds(events, mode)
    stages = [e["stage"] for e in events]
    drain = select("document_scope_drained")
    worker = ax["decode"]((root/"lab/worker.json").read_bytes())
    current = "document_scope_drained" in worker
    need(drain == ([{"documents": 0}] if current else []) and
         (not current or worker["document_scope_drained"] is True) and
         stages.index("ready") < stages.index("five_project") < stages.index("open_request") and
         stages[stages.index("five_end")+1:stages.index("modules_pre_shutdown")] ==
         (["document_scope_drained"] if current else []) and
         stages.index("five_end") > max(i for i,s in enumerate(stages) if s == "close_doc"), "project close sequence")
    if mode != build:
        report["drawing"] = drawing(data, select, mode, folder, root)
        if mode == verify:
            i = stages.index("five_sheet")
            need(stages.index("axis_resolve_request") < i < stages.index("open_request",i) and
                 "close_doc" in stages[i:stages.index("open_request",i)], "sheet was not checked in isolation")
    if mode != draw:
        need(set(data["five"]) == {"geometry", "samples", "interference", "snapshots"} |
             ({"sheet"} if mode == verify else set()), "missing or additional native records")
        report["mass_kg"] = solids(select("five_part"), mode)
        if mode == build:
            edit, = select("five_edit_copy")
            changed, = select("five_set_flexible")
            save, = select("axis_save_edit")
            need(edit["file"] == save["file"] == changed["file"] == flex and edit["source"] == rigid and
                 edit["original"] == save["original"] == data["sha256"][rigid] and edit["e"] == 0 and
                 edit["w"] in (0,2,32,34) and changed["ok"] is changed["grounded"] is True and
                 changed["solving"] == 1 and changed["ref_config"] == changed["config"] and
                 save["ok"] is True and save["e"] == save["w"] == 0, "flexible copy not derived from rigid assembly")
        else:
            need(not any(select(k) for k in ("five_set_flexible", "five_edit_copy", "axis_save_edit")),
                 "unexpected configuration edit")
        native(data["five"], select, folder, pid, mode)
        motion = runpy.run_path(str(HERE/"motion.py"))
        report["motion"] = motion["verify"](data["five"], events, mode)
    else:
        need(set(data["five"]) == {"sheet"} and not any(select(k) for k in
             ("five_snapshot", "five_sample", "five_hit", "view_window", "five_interference")), "unexpected motion")
    return report


def solids(rows, mode):
    pin, bore = 16*pi, 4.1**2*pi
    link = 1400 + 49*pi - 56*6 - 9*pi
    arm = 640 + 64*pi - bore
    features = ["MR_Crank", "MR_ElbowPin"]
    spec = {
        "FiveFrame.SLDPRT": ("ground", ["MR_Pedestal", "MR_AxisL", "MR_AxisR"], [148,24,20],
                             (124*24 + 144*pi - 2*pi*3.3**2)*8 + pin*18),
        "CrankL.SLDPRT": ("input_L", features, [56,16,12], arm*6 + pin*6),
        "CrankR.SLDPRT": ("input_R", features, [56,16,18], arm*12 + pin*6),
        "CouplerL.SLDPRT": ("link_L", ["MR_Arm","MR_WristPin"], [114,14,12], (link-bore+pin)*6),
        "CouplerR.SLDPRT": ("link_R", ["MR_Arm"], [114,14,6], (link-2*bore)*6),
    }
    phases = (["built"] if mode == build else []) + ["rigid","flexible"]
    need(len(rows) == 5 * len(phases) and {(r["phase"], r["file"]) for r in rows} ==
         {(phase, file) for phase in phases for file in spec}, "missing solid checks")
    for r in rows:
        role, names, dims, vol = spec[r["file"]]
        raw = r["body_properties_si"]
        need(r["role"] == role and r["features"] == names and len(r["dimensions_mm"]) == 3 and
             all(close(a,b,.0001) for a,b in zip(r["dimensions_mm"],dims)) and
             close(vol, r["volume_mm3"], .01) and close(raw[3]*1e9, vol, .01) and
             close(raw[5], r["mass_kg"]) and close(raw[5], 2700*raw[3]) and r["density_kg_m3"] == 2700,
             "incorrect role, solid or physical properties")
    return sum(r["mass_kg"] for r in rows if r["phase"] == "flexible")


def native(five, select, folder, pid, mode):
    snapshots = select("five_snapshot")
    need(five["snapshots"] == snapshots and [s["file"] for s in snapshots] == [rigid, flex],
         "missing assembly state")
    need(select("five_component") == [r for s in snapshots for r in s["components"]], "component evidence")
    for s in snapshots:
        need(s["solving"] == int(s["file"] == flex), "rigid/flexible flag")
        rows = s["components"]
        need(len(rows) == 6 and {r["file"] for r in rows} == p["MODELS"]-{rigid, flex}, "component tree")
        for r in rows:
            nested = r["file"].startswith(("Crank", "FiveFrame"))
            parent = "FiveDrive-1" if nested else None
            need(r["parent"] == parent and r["suppression"] in (2,3) and
                 r["id"] == ((parent+"/") if nested else "") + Path(r["file"]).stem + "-1" and
                 (nested or r["grounded"] is (r["file"] == "FiveDrive.SLDASM")) and
                 (s["file"] != rigid or r["status"] == 3), "member hierarchy or fixture state")
            need(original(r["path"]) == original(r["model"]) == folder/r["file"] and
                 r["status"] in (2, 3) and r["config"], "solving or path")
        for name, names in (("top_mates", ["ElbowL","ElbowR","DepthL","DepthR","Closure"]),
                            ("sub_mates", ["PivotL","PivotR","SeatL","SeatR"])):
            entries = s[name]
            need(len(entries) == len(names) and {r["name"] for r in entries} == {"MR_"+n for n in names}
                 and len({r["id"] for r in entries}) == len(names), "mate graph")
            for row in entries:
                need(row["type"] == (0 if row["name"].startswith(("MR_Depth","MR_Seat")) else 1)
                     and len(row["refs"]) == 2, "invalid mate")
    windows = select("view_window")
    need(len(windows) == (0 if mode == p["REOPEN"] else 2), "missing windows")
    for v in windows:
        need(v["pid"] == v["owner"] == v["ownFrame"] == pid > 0 and v["tid"] == v["frameThread"] > 0 and
             v["child"] is v["sized"] is True and v["frame"] and v["hwnd"] and v["frame"] != v["hwnd"] and
             len(v["rect"]) == 4 and v["rect"][:2] == [0, 0] and 320 <= v["rect"][2] < 32768 and
             240 <= v["rect"][3] < 32768, "viewport identity")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--functional", action="store_true")
    args = parser.parse_args()
    print(json.dumps(audit(args.run, args.functional), indent=2, allow_nan=False))
