"""Audit the native form project, saved parts, relocated drawing and shutdown offline."""
import argparse
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
p = runpy.run_path(str(HERE/"package.py"))
ax = p["common"]["base"]
need, digest, scan = (p[k] for k in ("need", "digest", "scan"))
original, close, fnum = (ax[k] for k in ("original", "close", "fnum"))
build, draw, verify = p["MODES"]
parts, sheet = p["PARTS"], p["SHEET"]


class Project:
    NO_LEAD = True

    @staticmethod
    def output(mode, folder):
        need(mode in p["MODES"], "unknown form operation")
        return scan(folder, p["OUTPUTS"][mode])

    @staticmethod
    def inputs(root, data, before, checks, select):
        mode = data["operation"]
        first, = select("form_project")
        last, = select("form_end")
        old, new = before["source_sha256"], data["sha256"]
        folder = original(first["dir"])
        need(folder.name == "models" and folder.parent.name == "lab" and first["mode"] == mode
             and first["input"] == old and last == dict(mode=mode, output=new)
             and before["intake_sha256"] is None and not before["paired_parents"], "inconsistent project")
        p["check_output"](mode, new, old)
        index = root/"reviewed-index.json"
        need(original(first["source"]) == folder.parents[1]/"reviewed-copy"
             and index.read_bytes() == p["encoded"](mode, old) and digest(index) == before["change_sha256"]
             and old == scan(root/"reviewed-copy", p["INPUTS"][mode]) and
             all(checks[k] is True for k in ("copy_unchanged", "source_unchanged", "approval_unchanged")),
             "unsealed project")
        need(first["q"] == data["forms"]["dimensions_mm"] ==
             p["dimensions"](root/"lab/models"/p["SPEC"]), "dimensions mismatch")


def drawing(data, select, mode, folder, root):
    item, = select("form_sheet")
    need(item == data["forms"]["sheet"] and item["verify"] is (mode == verify)
         and item["LengthUnit"] == 0 and item["props"][4] == 1 and item["props"][2] == item["props"][3]
         and close(item["props"][5], .42) and close(item["props"][6], .297), "invalid sheet properties")
    need(select("axis_resolve_request") == [dict(drw=sheet, DocumentType=3, Silent=True,
         ReadOnly=True, ViewOnly=False, DetailingMode=False, UseLightWeightDefault=False, LightWeight=False,
         LoadModel=True)], "unresolved or lightweight drawing")
    loaded = [original(n) for n in item["loaded"]]
    need(len(loaded) == 5 and set(loaded) == {folder/n for n in [sheet]+parts}, "loaded outside project")
    notes = item["notes"]
    for key, value in [("MR_DrawingNo", "MR-P20"), ("MR_DrawingName", "参数化成形样件")]:
        need(any(n["source"] == '$PRP:"'+key+'"' and n["text"] == value for n in notes), "title reference")
    labels = [(n["text"] or "").replace(" ", "") for n in notes]
    need(all(any(s in text for text in labels) for s in
             ["禁止据此加工", "圆截面扫描", "螺旋切除", "偏心放样", "开口曲面", "非标准牙型"]), "missing notes")
    views = item["views"]
    need(len(views) == len({v["name"] for v in views}) == 4 and
         {original(v["model"]).name for v in views} == set(parts), "missing projection")
    q = data["forms"]["dimensions_mm"]
    scales = [1 if q["bend_out"]+q["bend_radius"]+q["bend_diameter"]/2 <= 66 else .5,
              2, .5 if q["loft_length"] <= 100 else 1/3, .5 if q["skin_length"] <= 100 else 1/3]
    scale_text = {2:"2:1",1:"1:1",.5:"1:2",1/3:"1:3"}
    expected = [f"正视{scale_text[scales[0]]}",
                f"直径{q['bend_diameter']:g}弯曲半径{q['bend_radius']:g}",
                f"直段{q['bend_in']:g}/{q['bend_out']:g}","转角90°","侧视2:1",
                f"外径{q['thread_diameter']:g}螺距{q['thread_pitch']:g}","单头/圆弧牙底"]
    for i, key in enumerate(("loft_", "skin_")):
        expected.extend([f"等轴测{scale_text[scales[2+i]]}",f"轴向长度{q[key+'length']:g}",
                         f"出口偏置X+{q[key+'offset']:g}"])
    for text in expected:
        need(labels.count(text) == expected.count(text), "dimension or view label mismatch")
    need(any(v["standard"] == 1 and v["name"] == item["CustomPropertyView"] for v in views),
         "drawing property source")
    for i, v in enumerate(views):
        k = parts.index(original(v["model"]).name)
        x0, y0, x1, y1 = v["box"]
        need(v["visible"] is True and v["stale"] is False and v["config"] and
             original(v["reference"]) == original(v["model"]) == folder/parts[k] and
             v["standard"] == [1, 3, 7, 7][k] and close(v["scale"], scales[k]) and
             0 < x0 < x1 < .42 and 0 < y0 < y1 < .297, "invalid referenced view")
        for u in views[:i]:
            a, b, c, d = u["box"]
            need(x1 <= a or c <= x0 or y1 <= b or d <= y0, "overlapping drawing views")
    pub = select("axis_publish")
    if mode == draw:
        need(pub == [dict(drawing=sheet, source=data["sha256"][sheet], pdf="Forms.pdf", ok=True, e=0, w=0)],
             "incorrect PDF publication source")
    else:
        need(not pub and not select("axis_property"), "unexpected edit")
    need((root/"lab/models/Forms.pdf").read_bytes().startswith(b"%PDF-"), "missing preview")
    return dict(views=len(views), local_references=True, scales=scales)


def operations(mode, stages, select, q):
    # Check every form action and its place relative to a save, rebuild or close.
    names = ["form_project"]
    opened = "open_request open rebuild".split()
    drawing_open = "open_request axis_resolve_request open rebuild rebuild form_sheet".split()
    closed = [c["title"] for c in select("close_doc")]
    if mode == draw:
        names += ["new_doc","axis_property","axis_property"]
        names += (opened + ["axis_drawing_view","axis_placed"])*4
        names += ["rebuild","rebuild","save_request","save"]+["close_doc"]*5
        names += drawing_open + ["axis_publish","close_doc"]
        need(closed[0] == closed[-1] == select("rebuild")[-1]["doc"] and
             sorted(closed[1:-1]) == sorted(parts), "incorrect drawing close sequence")
        for i, (intent, done) in enumerate(zip(select("axis_drawing_view"),select("axis_placed"),strict=True)):
            view, = [v for v in select("form_sheet")[0]["views"] if original(v["model"]).name == parts[i]]
            need(intent["file"] == parts[i] and intent["orientation"] and done["name"] == view["name"] and
                 done["position"] == [intent["x"],intent["y"]] and close(intent["scale"],done["scale"])
                 and close(intent["scale"],view["scale"]) and len(done["box"]) == 4 and
                 all(close(a,b,.001) for a,b in zip(done["box"],view["box"])), "view placement")
    else:
        if mode == verify:
            names += drawing_open + ["close_doc"]
            need(closed == [select("rebuild")[0]["doc"]]+parts, "relocation close sequence")
        else:
            need(closed == [k for k in parts for _ in range(2)], "incorrect part close sequence")
            helix, = select("thread_helix")
            need(helix["pitch"] == q["thread_pitch"] and helix["diameter"] == q["thread_diameter"]
                 and helix["sense"] in (-1,1) and select("sketch") == select("boss") == ["MR_Blank"]
                 and select("path_sketch") == ["MR_BendPath","MR_HelixCircle"], "stock or path intent")
            for j, sweep in enumerate(select("path_sweep")):
                need(sweep["cut"] is bool(j) and sweep["name"] == ["MR_Bend","MR_RoundThread"][j] and
                     sweep["path"] == ["MR_BendPath","MR_LeadPath"][j] and
                     close(sweep["diameter"],.8*q["thread_pitch"] if j else q["bend_diameter"]), "sweep request")
            for i, key in enumerate(("loft_","skin_")):
                f = select("form_loft_feature")[i]
                need(f["sheet"] is bool(i) and f["kind"] == ("BlendRefSurface" if i else "Blend") and f["Name"]
                     and select("form_loft_request")[i] == dict(sheet=bool(i),length=q[key+"length"],e=q[key+"offset"]),
                     "loft creation")
                for j, plane in enumerate(select("form_loft_plane")[2*i:2*i+2]):
                    need(plane["name"] == ["MR_MiddlePlane","MR_OutletPlane"][j]
                         and close(plane["z"],(j+1)*q[key+"length"]/2)
                         and close(plane["SystemValue"]*1000,plane["z"]), "station plane")
        for i, file in enumerate(parts):
            measurement = [["path_profile","bend_geometry"],
                           ["path_profile","thread_definition","thread_solid","thread_section","thread_section"],
                           ["form_loft_body"]+["form_loft_corner"]*7+["form_loft_check"]][min(i,2)]
            if mode == build:
                names += ["new_doc","form_start"]
                if i < 2:
                    prefix = ["bend_","thread_"][i]
                    names += (["path_sketch"] if not i else ["sketch","boss","path_sketch","thread_helix"])
                    names += ["path_sweep"]
                    for step in ("before","changed","restored"):
                        names += ["rebuild"]+measurement+[prefix+step]
                else:
                    names += ["form_loft_plane"]*2+["form_loft_request","form_loft_feature","rebuild"]+measurement
                    names += (["form_loft_dimension","rebuild"]+measurement)*2+["form_loft_edit"]
                names += ["rebuild"]+measurement+["form_part","save_request","save","close_doc"]
            names += opened+measurement+["form_part","close_doc"]
    need(stages[stages.index("ready")+1:stages.index("modules_pre_shutdown")] == names+["form_end"],
         "incomplete or reordered form operations")


def audit(root, functional=False):
    root = Path(root).absolute()
    data, events, pid, report = ax["_session"](root, None, None, None, True, package=Project)
    need(functional or report["strict_receipt"], "strict audit requires normal shutdown and receipt")
    select = lambda stage: [e["details"] for e in events if e["stage"] == stage]
    folder = original(select("form_project")[0]["dir"])
    mode = data["operation"]
    report.update(operation=mode, host_pid=pid, files=len(data["sha256"]), rebuilds=len(select("rebuild")))
    opened, saved = select("open_request"), select("save_request")
    need([r["file"] for r in select("open")] == opened and [r["file"] for r in select("save")] == saved and
         all(r["e"] == 0 and r["w"] in (0, 2, 32, 34) for r in select("open")) and
         all(r["ok"] is True and r["e"] == r["w"] == 0 for r in select("save")) and
         select("rebuild") and all(r["ok"] is True and r["pending"] == 0 for r in select("rebuild")),
         "document I/O or rebuild mismatch")
    need(saved == {build:parts, draw:[sheet], verify:[]}[mode] and
         opened == {build:parts, draw:parts+[sheet], verify:[sheet]+parts}[mode] and
         select("new_doc") == {build:[1]*4, draw:[3], verify:[]}[mode] and
         select("form_start") == (parts if mode == build else []), "document order mismatch")
    stages = [e["stage"] for e in events]
    need(stages.index("ready") < stages.index("form_project") < stages.index("open_request") and
         stages.index("form_end") == stages.index("modules_pre_shutdown")-1 and
         stages.index("form_end") > max(i for i,s in enumerate(stages) if s == "close_doc"), "project close sequence")
    operations(mode, stages, select, data["forms"]["dimensions_mm"])
    for i, e in enumerate(events):
        if e["stage"] == "open":
            need(stages[i+1] == "rebuild" and Path(e["details"]["file"]).stem in events[i+1]["details"]["doc"],
                 "unrebuilt document")
    forms = data["forms"]
    need(set(forms) == {"dimensions_mm","parts"} | ({"sheet"} if mode != build else set())
         and forms["parts"] == select("form_part"), "unmatched form records")
    if mode != build:
        report["drawing"] = drawing(data, select, mode, folder, root)
        if mode == verify:
            i = stages.index("form_sheet")
            need(stages.index("axis_resolve_request") < i < stages.index("open_request", i) and
                 "close_doc" in stages[i:stages.index("open_request", i)], "sheet was not checked in isolation")
    else:
        need(not select("form_sheet") and not select("axis_publish"), "unexpected drawing")
    if mode != draw:
        geometry = runpy.run_path(str(HERE/"geometry.py"))
        report["geometry"] = geometry["check"](forms, events, mode == build)
    else:
        need(not forms["parts"], "unexpected part records")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("--functional", action="store_true")
    args = parser.parse_args()
    print(json.dumps(audit(args.site, args.functional), indent=2, ensure_ascii=False))
