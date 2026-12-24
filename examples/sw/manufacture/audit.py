"""Compare one controlled MR-240 A native run to regenerated review drawings. Offline only."""
import argparse
from hashlib import sha256
import json
from math import prod
from os.path import abspath
from pathlib import Path
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[2]))
from mechrunbook.manufacture import verify

common = runpy.run_path(str(HERE.parent/"axis/audit.py"))
need, digest, decode, fnum, original = (common[k] for k in ("need", "digest", "decode", "fnum", "original"))
BASE, RIB, TOP = "MR-240-01.SLDPRT", "MR-240-02.SLDPRT", "MR-240-00.SLDASM"
SHEETS = ("MR-240-01.SLDDRW", "MR-240-00.SLDDRW")
PDFS = ("MR-240-01.pdf", "MR-240-00.pdf")
FILES = {BASE, RIB, TOP, *SHEETS, *PDFS}
LABELS = ("底板加工图", "焊接底座")


def read(p):
    return decode(p.read_bytes())


def near(a, b, tol=1e-8):
    return abs(fnum(a)-b) <= tol


def vector(values, expected):
    return len(values) == len(expected) and all(near(v,t) for v,t in zip(values, expected))


def on_sheet(position):
    x, y, z = map(fnum, position)
    return .01 < x < .41 and .01 < y < .287


def check_part(part, row):
    size = [row[k+"_mm"] for k in "xyz"]
    need(part["file"] == row["part"]+".SLDPRT" and part["material"] == row["material"]
         and part["faces"] == 6 and near(part["volume_mm3"], prod(size), .01)
         and vector(part["centroid_mm"], [v/2 for v in size]), "stock identity, centroid or volume")


def check_instances(entries, design):
    for entry, target in zip(entries, design["instances"], strict=True):
        xyz = [target[k+"_mm"]/1000 for k in "xyz"]
        need(entry["file"] == target["part"]+".SLDPRT"
             and entry["instance"] == target["part"]+"-"+target["id"][1:]
             and vector(entry["pose"], [1,0,0, 0,1,0, 0,0,1, *xyz, 1,0,0,0]), "assembly pose or instance")
        check_part(entry["part"], design["bom"][target["item"]-1])


def check_bill(bill, design, folder, feature, columns):
    check_instances(bill["instances"], design)
    need(len(bill["rows"]) == len(bill["balloons"]) == 2 and feature, "incomplete BOM")
    for item in design["bom"]:
        key, code = str(item["item"]), item["part"]
        row, = [r for r in bill["rows"] if r["number"] == key]
        balloon, = [b for b in bill["balloons"] if b["number"] == key]
        names = sorted(i["instance"] for i in bill["instances"] if i["file"] == code+".SLDPRT")
        values = {202:key, 201:code, 203:str(item["qty"]), 0:item["material"], 204:item["material"]}
        need(row["part"] == code and row["instances"] == names and type(row["count"]) is int
             and row["count"] == len(names) == item["qty"] and row["cells"] == [values[c] for c in columns],
             "quantity, material or part reference")
        need(balloon["linked"] is True and balloon["table"] == feature and balloon["text"] == key
             and balloon["instance"] in names and original(balloon["target"]) == folder/(code+".SLDPRT")
             and on_sheet(balloon["position"]), "balloon reference")


def check_sheet(info, index, folder):
    file, identifier = (BASE, TOP)[index], Path(SHEETS[index]).stem
    labels = {identifier, LABELS[index], "S235JR", ("1:1", "1:2")[index],
              identifier+"    /    "+LABELS[index]+"    ·    A",
              "第一角法    /    mm    /    S235JR", "仅供设计评审，禁止据此加工。"}
    if index:
        labels.update(("两肋各双侧连续角焊    焊脚 z4    4 × 80    沿 Y 全宽",
                       "肋板  8 × 80 × 40    中心距两端各 50", "焊缝未建实体。工艺与检验要求待定。"))
    else:
        labels.update(("底板下表面（-Z）    焊后加工    Ra ≤ 1.6 μm", "成品长度范围    239.9 至 240.2 mm"))
    need(labels <= set(info["notes"]), "missing title, unit, revision or fabrication note")
    views = {v["orientation"]:v for v in info["views"]}
    need(set(views) == ({1,7} if index else {1,3}) and len(info["views"]) == 2
         and len({v["name"] for v in views.values()}) == 2, "wrong views")
    for v in views.values():
        x1,y1,x2,y2 = map(fnum,v["box"])
        need(original(v["model"]) == original(v["reference"]) == folder/file and v["name"]
             and v["stale"] is False and v["visible"] is True and near(v["scale"], .5 if index else 1)
             and .01 < x1 < x2 < .41 and .055 < y1 < y2 < .265, "model link or view envelope")
    need(views[1]["box"][3] < views[7]["box"][1] if index else views[1]["box"][2] < views[3]["box"][0],
         "overlapping or swapped views")
    targets = [] if index else [(3,12,0,0,0), (1,80,0,0,0), (1,240,2,-.1,.2)]
    for d,(orientation,value,kind,lo,hi) in zip(info["dimensions"], targets, strict=True):
        need(d["view"] == views[orientation]["name"] and d["attachments"] == 1
             and d["overridden"] is d["dangling"] is False and d["type"] == kind
             and near(d["mm"], value) and near(d["lower_mm"],lo) and near(d["upper_mm"],hi)
             and on_sheet(d["position"]), "dimension or tolerance readback")


def check_placement(events, data):
    """Require exactly one complete, ordered trace format for the second rib."""
    legacy = any(e["stage"] == "axis_repeat" for e in events)
    actions = [e for e in events if e["stage"] in {"insert", "reuse_component", "axis_repeat"}]
    expected = [dict(file=BASE,x=0,y=0,z=0,ground=True), dict(file=RIB,x=46,y=0,z=12,ground=True)]
    stages = ["insert", "insert"]
    if legacy:
        stages.append("axis_repeat")
        last = data[TOP][-1]
        expected.append(dict(file=RIB, instance=last["instance"], pose=last["pose"]))
    else:
        stages.extend(["reuse_component", "insert"])
        expected.extend([dict(file=RIB, sha256=data["sha256"][RIB], instances=1),
                         dict(file=RIB,x=186,y=0,z=12,ground=True)])
    need([e["stage"] for e in actions] == stages, "missing, mixed or out-of-order placement")
    for event, target in zip(actions, expected, strict=True):
        row = event["details"]
        if event["stage"] == "axis_repeat":
            need(row["file"] == target["file"] and row["instance"] == target["instance"]
                 and vector(row["pose"], target["pose"]), "repeat pose or instance")
        elif event["stage"] == "insert":
            need(row == target and row["ground"] is True and
                 all(type(row[k]) in (int, float) for k in ("x","y","z")), "fixed placement")
        else:
            need(row == target and type(row["instances"]) is int, "reused rib identity or count")
    return "axis_repeat" if legacy else "reuse_component insert"


class Session:
    NO_LEAD = True

    def __init__(self, design):
        self.design = design

    @staticmethod
    def output(operation, folder):
        need(operation == "manufacture" and folder.resolve(strict=True) == folder
             and {f.name for f in folder.iterdir()} == FILES, "expected seven native files")
        hashes = {}
        for f in folder.iterdir():
            need(f.is_file() and not f.is_symlink() and f.resolve() == f and f.stat().st_nlink == 1
                 and 4096 < f.stat().st_size <= 64 << 20, "irregular native output")
            raw = f.read_bytes()
            if f.name in PDFS:
                need(raw.startswith(b"%PDF-") and raw.rstrip().endswith(b"%%EOF"), "incomplete PDF")
            hashes[f.name] = sha256(raw).hexdigest()
        need(len(set(hashes.values())) == 7, "duplicate artifact")
        return hashes

    def inputs(self, root, data, before, checks, select):
        need(before["source_sha256"] == before["paired_parents"] == {} and before["change_sha256"] is None
             and before["intake_sha256"] is None, "external source")
        design, bill = self.design, data["bom"]
        folder = original(data[SHEETS[0]]["views"][0]["model"]).parent
        need(folder.name == "models" and folder.parent.name == "lab", "native directory")
        check_instances(data[TOP], design)
        parts = select("shop_part")
        for p,i in zip(parts, [0,0,1,1]+[0,1,1]*3, strict=True):
            check_part(p, design["bom"][i])
        need(parts[1] == data[BASE] and parts[3] == data[RIB]
             and parts[7:] == [v["part"] for v in data[TOP]+bill["instances"]], "part evidence")
        expected = [("MR_Stock","S235JR"),("MR_Revision","A")]*2
        for sheet,label in zip(SHEETS,LABELS):
            expected.extend([("MR_DrawingNo", Path(sheet).stem), ("MR_DrawingName", label)])
        for p,(key,value) in zip(select("axis_property"),expected,strict=True):
            need(p["key"] == key and p["raw"] == p["value"] == p["resolved"] == value
                 and p["code"] == 0 and p["evaluated"] is True, "property binding")
        need(select("shop_tolerance") == [dict(set=True,Type=2,min=-.0001,max=.0002)]
             and select("shop_sheet") == [data[name] for name in SHEETS], "sheet trace")
        for i, sheet in enumerate(SHEETS):
            check_sheet(data[sheet],i,folder)
        template, = select("axis_bom_create")
        cols, = select("axis_bom_columns")
        prop, = select("axis_bom_property")
        bound, = select("axis_bom_bound")
        columns = cols["cols"]
        need(original(template["template"]).name == "bom-standard.sldbomtbt"
             and re.fullmatch("[a-f0-9]{64}", template["sha256"]) and template["ReferencedConfiguration"]
             and cols["RowCount"] == 3 and cols["ColumnCount"] == len(columns) == 4
             and sorted(columns) in ([0,201,202,203],[201,202,203,204])
             and prop["assigned"] is True and columns[prop["custom"]] in (0,204)
             and prop["property"] == bound["property"] == "MR_Stock" and bound["values"][1:] == ["S235JR"]*2
             and select("shop_row") == bill["rows"] and select("shop_balloon") == bill["balloons"],
             "BOM evidence")
        request, = select("axis_balloons_request")
        need(request["feature"] == bound["feature"] and request["linked"] is True
             and request["view"] == next(v["name"] for v in data[SHEETS[1]]["views"] if v["orientation"] == 7)
             and select("axis_balloons_created") == [dict(layout=request["layout"],count=2)], "balloon link")
        check_bill(bill,design,folder,bound["feature"],columns)
        saved = [BASE,RIB,SHEETS[0],TOP,SHEETS[1]]
        opened = [BASE,RIB,BASE,SHEETS[0],BASE,RIB,TOP,TOP,SHEETS[1]]
        closed = [BASE,BASE,RIB,RIB,SHEETS[0],BASE,SHEETS[0],TOP,BASE,RIB,TOP,SHEETS[1],TOP,SHEETS[1]]
        for action, name in zip(select("close_doc"), closed, strict=True):
            title = action["title"]
            need(title == name or (name in SHEETS and title.startswith(Path(name).stem+" - ")), "close target")
        need(select("new_doc") == [1,1,3,2,3] and select("save_request") == saved
             and select("save") == [dict(file=n,ok=True,e=0,w=0) for n in saved]
             and select("open_request") == opened
             and len(select("rebuild")) == 17 and all(r["ok"] is True and r["pending"] == 0 for r in select("rebuild")),
             "save, close or rebuild")
        for record,name in zip(select("open"),opened,strict=True):
            need(record["file"] == name and record["e"] == 0 and record["w"] in ((0,32) if name==TOP else (0,)),
                 "unexpected reopen result")
        need(select("axis_resolve_request") == [dict(drw=n, DocumentType=3, Silent=True, ReadOnly=True,
             ViewOnly=False, DetailingMode=False, UseLightWeightDefault=False, LightWeight=False, LoadModel=True)
             for n in SHEETS] and select("axis_publish") == [dict(drawing=n,source=data["sha256"][n],pdf=pdf,
             ok=True,e=0,w=0) for n,pdf in zip(SHEETS, PDFS)], "reopen or PDF export")


def audit(root, drawings, functional=False):
    root = Path(abspath(root))
    need(root.is_dir() and root.resolve() == root, "regular run directory required")
    for file in ("before.json", "after.json", "execute.json", "checked.json", "lab/results.json",
                 "lab/supervisor.json", "lab/worker.json", "lab/owner.json", "lab/ready.json",
                 "lab/events.jsonl", "lab/modules-startup.json", "lab/modules-pre_shutdown.json",
                 "lab/modules-pre_close.json"):
        path = root/file
        need(not path.is_symlink() and path.resolve() == path and (not path.exists() or
             (path.is_file() and path.stat().st_nlink == 1 and 0 < path.stat().st_size <= 4 << 20)),
             "unexpected evidence file")
    drawings = Path(drawings)
    design = verify(drawings)
    need(read(drawings/"input.json") == dict(schema=1,drawing="MR-240",revision="A",material="S235JR",
         length_mm=240,width_mm=80,thickness_mm=12,lower_mm=-.1,upper_mm=.2,ra_um=1.6,
         ribs=dict(offset_mm=50,thickness_mm=8,height_mm=40,leg_mm=4)), "only the fixed MR-240 A fixture matches")
    data, events, pid, report = common["_session"](root,None,None,None,functional,package=Session(design))
    if not functional:
        report = common["functional_exit"](root, read(root/"lab/supervisor.json"), read(root/"lab/worker.json"),
                                           read(root/"before.json"), read(root/"after.json"), events, False)
    if report["strict_receipt"]:
        receipt = read(root/"checked.json")
        need(receipt["engineering_release"] is receipt["manual_drag_verified"] is False, "release flags")
    placement = check_placement(events, data)
    flow = ("ready new_doc save close_doc open close_doc new_doc save close_doc open close_doc "
            "new_doc open save close_doc close_doc open shop_sheet axis_publish close_doc "
            f"new_doc open insert open insert {placement} save close_doc close_doc close_doc open close_doc "
            "new_doc open save close_doc close_doc open shop_sheet shop_row shop_row shop_balloon shop_balloon "
            "axis_publish close_doc modules_pre_shutdown").split()
    need([e["stage"] for e in events if e["stage"] in flow] == flow, "document lifecycle")
    warnings = [r["details"] for r in events if r["stage"] == "open" and r["details"]["w"]]
    return dict(report, operation=data["operation"], pid=pid, engineering_release=False,
                drawing=design["drawing"], revision=design["revision"], native_files=len(data["sha256"]),
                part_instances=len(design["instances"]), bom_rows=len(design["bom"]), balloons=2,
                length_limits_mm=[design["length_min_mm"],design["length_max_mm"]],
                underside_ra_max_um=design["inspection"][1]["maximum"], weld_total_mm=design["weld_total_mm"],
                finish_and_weld="sheet notes", open_warnings=warnings, evidence_sha256=digest(root/"lab/results.json"),
                drawing_manifest_sha256=digest(drawings/"manifest.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("run",type=Path)
    parser.add_argument("drawings",type=Path)
    parser.add_argument("--functional",action="store_true",help="report a verified late access violation separately")
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.run,args.drawings,args.functional),allow_nan=False))
    except (ValueError, KeyError, IndexError, TypeError, OSError, AttributeError, ArithmeticError, StopIteration,
            RecursionError) as exc:
        print(json.dumps(dict(status="ERROR",error=str(exc))))
        raise SystemExit(2)
