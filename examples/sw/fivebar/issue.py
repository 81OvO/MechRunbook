"""Offline review of a five-issue run, or of five-reopen with its issuing parent."""
import argparse
import json
import math
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
base = runpy.run_path(str(HERE/"audit.py"))
motion = runpy.run_path(str(HERE/"motion.py"))
p, ax, need, original, close = (base[k] for k in ("p", "ax", "need", "original", "close"))
issue, reopen = p["DELIVERY"]
rigid, flex, sheet, link = base["rigid"], base["flex"], base["sheet"], "CouplerR.SLDPRT"
read = lambda path: ax["decode"](path.read_bytes())


class Project(base["Project"]):
    @staticmethod
    def output(mode, folder):
        need(mode in (issue, reopen), "expected an issue or reopen operation")
        return p["scan"](folder, p["FULL"])


def depth(rows, select, create):
    stages = [("nominal", 6), ("trial", 5.5), ("restored", 6)] if create else []
    stages.append(("reopened", 6))
    need(rows == select("five_depth") and len(rows) == len(stages), "missing depth record")
    candidates = select("five_dimension_candidates")
    need([c["phase"] for c in candidates] == [s[0] for s in stages] and
         all(c["matches"]==1 and 1<=c["count"]<=16 for c in candidates), "ambiguous depth selection")
    area = 100*14 + math.pi*7**2 - 56*6 - math.pi*3**2 - 2*math.pi*4.1**2
    for row, (phase, value) in zip(rows, stages, strict=True):
        need(row["phase"] == phase and row["file"] == link and row["feature"] == "MR_Arm"
             and type(row["id"]) is int and row["id"] == rows[0]["id"]
             and row["dimension"].split("@")[:2] == rows[0]["dimension"].split("@")[:2]
             and row["dimension"].split("@")[1:2] == [row["feature"]]
             and close(row["depth_mm"], value, 1e-5) and len(row["span_mm"]) == 3
             and all(close(a,b,.0001) for a,b in zip(row["span_mm"], [114,14,value]))
             and close(row["volume_mm3"], area*value, .01), "incorrect extrusion or measured solid")
    calls = select("five_set_depth")
    need(len(calls) == (2 if create else 0), "wrong number of extrusion edits")
    for i, edit in enumerate(calls):
        need(edit["dimension"] == rows[i]["dimension"] and type(edit["status"]) is int
             and edit["status"] == 0 and close(edit["from_mm"], stages[i][1], 1e-5)
             and close(edit["to_mm"], stages[i+1][1]), "dimension write not acknowledged")


def bill(five, select, folder):
    table = five["bom"]
    header = {k:v for k,v in table.items() if k != "rows"}
    need(select("five_bom") == [table] and select("five_bom_header") == [header]
         and select("five_bom_row") == table["rows"], "missing native bill evidence")
    cols = table["columns"]
    need(table["type"] == 1 and table["property"] == "MR_Role" and table["name"]
         and table["view"] == five["sheet"]["CustomPropertyView"] and table["linked"] is True
         and table["table"] == table["name"] and table["TitleVisible"] is False and table["AnchorType"] == 1
         and sorted(cols) in ([0,201,202,203], [201,202,203,204]), "wrong parts-only bill or binding")
    item, code, qty = (cols.index(i) for i in (202,201,203))
    prop = next(i for i,v in enumerate(cols) if v in (0,204))
    x,y = table["position"][:2]
    widths, heights = table["widths"], table["heights"]
    need(len(widths)==4 and len(heights)==6 and min(widths)>.01 and min(heights)>.005
         and .025<x<x+sum(widths)<.415 and .005<y-sum(heights)<y<.292, "bill outside sheet")
    for view in five["sheet"]["views"]:
        a,b,c,d = view["box"]
        need(c<=x or a>=x+sum(widths) or d<=y-sum(heights) or b>=y, "bill overlaps a view")
    cells = select("five_bom_cells")
    roles = {r["file"]:r["role"] for r in select("five_part") if r["phase"]=="flexible"}
    members = {r["file"]:r["id"] for r in five["snapshots"][1]["components"] if r["file"] in base["parts"]}
    need([r["i"] for r in cells] == list(range(6)) and len(table["rows"]) == 5 and
         roles.keys() == members.keys() == base["parts"], "wrong bill inventory")
    items = {}
    for row in table["rows"]:
        n, part, values = row["number"], row["partNumber"]+".SLDPRT", row["cells"]
        component, = row["components"]
        need(type(row["i"]) is int and 0<=row["i"]<6 and
             {k:row[k] for k in ("i","cells","count","number","partNumber")} == cells[row["i"]]
             and re.fullmatch("[1-9][0-9]*", n) and n not in items and part in members
             and type(row["count"]) is int and row["count"] == 1 and len(values) == 4
             and values[item] == n and values[code] == row["partNumber"] and values[qty] == "1"
             and values[prop] == row["role"] == roles[part] and original(component["path"]) == folder/part
             and component["instance"] == members.pop(part), "BOM row, role, quantity or occurrence mismatch")
        items[n] = [part,row["role"],component["instance"]]
    need(not members and sum(r["count"]>0 for r in cells)==5, "incomplete BOM coverage")
    return items


def position(five, select, create):
    g = five["geometry"]
    saved, = select("five_saved")
    need(g == motion["kin"]["DEFAULT"] and five["saved"] == saved and saved["file"] == flex
         and saved["solving"] == 1, "wrong saved assembly")
    for s in five["snapshots"]:
        poses = {key: next(c["pose"] for c in s["components"] if Path(c["file"]).stem == stem)
                 for key,stem in motion["PARTS"].items()}
        motion["check_snap"](s, {"poses":poses}, s["phase"], s)
        for key in ("top_mates", "sub_mates"):
            need(all(m["healthy"] is True and m["locked"] is False for m in s[key]),
                 "unhealthy or locked pivot")
            if s["file"] == flex:
                need(s[key] == saved[key], "mates changed on reopening")
        state = motion["frame"](poses,g)
        if create or s["file"] == rigid:
            need(math.dist(state["angles"],motion["kin"]["INITIAL"]) < .001,"wrong baseline")
    final = motion["frame"](saved["poses"],g)
    if create:
        before, = select("five_before_save")
        need(before["poses"] == five["samples"][-1]["poses"], "last measured pose not saved")
        state = motion["frame"](before["poses"], g)
    else:
        need(not five["samples"] and not five["interference"] and not any(select(k) for k in
             ("five_hit","five_sample","five_interference","five_residual","five_before_save",
              "five_viewport","five_after_motion")), "unexpected motion in read-only check")
    motion["retained"](state,final,.001,.001)
    home = motion["kin"]["INITIAL"]
    need(max(abs(a-b) for a,b in zip(final["angles"],home))>1 and
         math.dist(final["tip"],motion["solve"](*home)["tip"])>.1, "saved pose is at home")
    return final


def operations(events, select, data, create):
    tags = [r["stage"] for r in events]
    start, end = tags.index("five_project"), tags.index("five_end")
    need(tags.index("ready")+1 == start < tags.index("open_request")
         and end > max(i for i,v in enumerate(tags) if v=="close_doc")
         and tags[end+1:end+3] == ["document_scope_drained","modules_pre_shutdown"]
         and select("document_scope_drained") == [{"documents":0}], "missing project or document cleanup")
    files = ["FiveFrame.SLDPRT","CrankL.SLDPRT","CrankR.SLDPRT","FiveDrive.SLDASM","CouplerL.SLDPRT",link]
    expected = files+[link,rigid,flex,flex,sheet] if create else [sheet,link,rigid,flex]
    need(select("open_request")==expected==[r["file"] for r in select("open")]
         and all(r["e"]==0 and r["w"] in (0,2,32,34) for r in select("open"))
         and all(r["ok"] is True and r["pending"]==0 for r in select("rebuild")), "open or rebuild failed")
    for i,e in enumerate(events):
        if e["stage"]=="open":
            need(tags[i+1]=="rebuild" and Path(e["details"]["file"]).stem in events[i+1]["details"]["doc"],
                 "missing reopen rebuild")
        if e["stage"]=="five_set_depth":
            need(tags[i-1:i+4]==["five_depth","five_set_depth","rebuild","five_dimension_candidates","five_depth"],
                 "missing depth rebuild")
    if not create:
        forbidden = ("new_doc","sketch","insert","mate","save","save_request","axis_save_edit","five_edit_copy",
                     "five_open_position","five_initial_placement","five_set_flexible","five_set_depth",
                     "axis_bom_create","axis_bom_bound","five_bom_link","axis_publish","axis_drawing_view")
        need(not any(select(s) for s in forbidden) and tags.index("five_bom")<tags.index("close_doc")<
             tags.index("five_depth")<tags.index("five_snapshot")<tags.index("five_saved"),
             "reopen must read the drawing first and never save")
        return
    saved = files[:3]+files[4:]+[files[3],rigid,sheet]
    need(select("save_request")==saved==[s["file"] for s in select("save")]
         and all(s["ok"] is True and s["e"]==s["w"]==0 for s in select("save"))
         and select("new_doc")==[1]*5+[2,2,3] and [s["file"] for s in select("insert")]==files
         and len(select("five_initial_placement"))==4 and len(select("mate"))==9
         and len(select("five_cylinder"))==10 and all(r["count"]==1 for r in select("five_cylinder")),
         "model creation, mate inventory or save failed")
    edit, = select("five_edit_copy")
    moved, = select("five_open_position")
    switch, = select("five_set_flexible")
    first,last = select("axis_save_edit")
    before, = select("five_before_save")
    need(edit["source"]==rigid and edit["original"]==first["original"]==data["sha256"][rigid]
         and moved["original"]==before["original"]==last["original"]
         and len({first["original"],last["original"],data["sha256"][flex]})==3
         and all(v["file"]==flex for v in (edit,moved,switch,first,last))
         and all(v["e"]==0 and v["w"] in (0,2,32,34,8192,8194,8224,8226) for v in (edit,moved))
         and all(v["ok"] is True and v["e"]==v["w"]==0 for v in (first,last))
         and switch["ok"] is switch["grounded"] is True and switch["solving"]==1
         and switch["config"]==switch["ref_config"], "unverified change to the flexible assembly")
    expected = ["five_edit_copy","five_set_flexible","axis_save_edit","five_after_motion",
                "five_open_position","five_after_motion","five_before_save","axis_save_edit","five_saved",
                "axis_bom_create","five_bom_link","five_sheet","five_bom","axis_publish"]
    need([s for s in tags if s in expected]==expected and tags[tags.index("five_before_save")+1]=="rebuild",
         "out-of-order position or drawing")
    started, = select("axis_bom_create")
    linked, = select("five_bom_link")
    need(linked["linked"] is True and linked["feature"]==data["five"]["bom"]["name"]
         and re.fullmatch("[a-f0-9]{64}",linked["sha256"]) and started["sha256"]==linked["sha256"]
         and started["template"]==linked["template"]
         and original(linked["template"]).name=="bom-standard.sldbomtbt", "BOM template or link mismatch")


def _single(root, mode, functional):
    data,events,pid,report = ax["_session"](root,None,None,None,True,package=Project)
    create = mode==issue
    need(data["operation"]==mode and (functional or report["strict_receipt"]), "wrong operation or exit warning")
    w,s = (read(root/"lab"/f"{name}.json") for name in ("worker","supervisor"))
    need(all(v["document_scope_drained"] is v["release_quiet"] is True and v["application_rcw_remaining"]==0
             and v["release_idle_ms"]>=3000 and v["release_samples"]>=4 and
             v["manual_drag_verified"] is v["engineering_release"] is False for v in (w,s)), "unsafe release")
    select = lambda name:[r["details"] for r in events if r["stage"]==name]
    folder = original(select("five_project")[0]["dir"])
    five = data["five"]
    need(set(five)=={"geometry","depth","samples","snapshots","interference","sheet","bom","saved"},
         "wrong native evidence keys")
    operations(events,select,data,create)
    depth(five["depth"],select,create)
    base["native"](five,select,folder,pid,mode)
    mass = base["solids"](select("five_part"),base["build"] if create else base["verify"])
    if create:
        report["motion"] = motion["verify"](five,events,base["build"])
    final = position(five,select,create)
    drawing = base["drawing"](data,select,mode,folder,root)
    items = bill(five,select,folder)
    report.update(operation=mode,host_pid=pid,job=w["job"],files=len(data["sha256"]),mass_kg=mass,
                  saved_deg=final["angles"],saved_tip_mm=final["tip"],drawing=drawing,bom=items,
                  manual_drag_verified=False,engineering_release=False,continuous=False)
    return report,folder,data,final,w


def same_depth(a, b):
    """Allow roundoff only in independently recomputed solid volume (mm³)."""
    return (a.keys() == b.keys() and
            all(type(a[k]) is type(b[k]) and a[k] == b[k] for k in a if k != "volume_mm3") and
            close(a["volume_mm3"], b["volume_mm3"], 1e-8))


def audit(root, parent=None, functional=False):
    """Read both complete run directories. A warning never becomes a strict receipt."""
    root = Path(root).absolute()
    if parent is None:
        return _single(root,issue,functional)[0]
    a,src,old,initial,wa = _single(Path(parent).absolute(),issue,functional)
    b,dst,new,final,wb = _single(root,reopen,functional)
    need(src!=dst and wa["job"]!=wb["job"] and wa["sw_pid"]!=wb["sw_pid"]
         and ax["timestamp"](wa["sw_exit_utc"])<ax["timestamp"](wb["started"])
         and old["sha256"]==new["sha256"] and a["bom"]==b["bom"]
         and same_depth(old["five"]["depth"][-1], new["five"]["depth"][-1]), "issue and relocation mismatch")
    for k in ("top_mates","sub_mates"):
        need(old["five"]["saved"][k]==new["five"]["saved"][k], "relocated mate changed")
    motion["retained"](initial,final,.001,.001)
    b.update(parent_pid=a["host_pid"],parent_strict_receipt=a["strict_receipt"],
             pair_strict=a["strict_receipt"] and b["strict_receipt"],parent_replayed=True)
    return b


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--parent",type=Path)
    parser.add_argument("--functional",action="store_true")
    args = parser.parse_args()
    print(json.dumps(audit(args.run,args.parent,args.functional),indent=2,allow_nan=False))
