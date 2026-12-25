"""Offline adapter for independently audited five-issue and five-reopen captures."""
import argparse
import json
from pathlib import Path, PureWindowsPath
import runpy
import sys


SOURCE = Path(__file__).resolve().parents[2]
FIVE = SOURCE/"examples/sw/fivebar"


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _snapshot(folder):
    return {name:(folder/"lab"/name).read_bytes() for name in ("results.json","events.jsonl","worker.json")}


def _load(raw, audit, operation, functional):
    data,worker = (json.loads(raw[n]) for n in ("results.json","worker.json"))
    events = [json.loads(line) for line in raw["events.jsonl"].splitlines()]
    need(data["operation"] == audit["operation"] == operation and worker["axis_mode"] == operation
         and worker["load_mode"] == "none" and worker["sw_pid"] == audit["host_pid"] and worker["job"] == audit["job"]
         and data["manual_drag_verified"] is data["engineering_release"] is False
         and audit["functional_status"] == "PASS", "unverified capture or wrong operation")
    strict = audit["strict_receipt"]
    need((strict is True and audit["exit_status"] == "PASS" and audit["sw_exit_hex"] == "0x00000000")
         or (functional and strict is False and audit["exit_status"] == "WARNING"
             and audit["sw_exit_hex"] == "0xC0000005"), "unaccepted exit state")
    need(audit["sw_exit_hex"] == worker["sw_exit_hex"],"changed host exit")

    def select(stage):
        return [e["details"] for e in events if e["stage"] == stage]

    project, = select("five_project")
    need(project["mode"] == operation,"unexpected project")
    five = data["five"]
    for k,stage in (("samples","five_sample"),("snapshots","five_snapshot"),("depth","five_depth")):
        need(five[k] == select(stage),"summary differs from events")
    for k in ("sheet","bom","saved"):
        need([five[k]] == select("five_"+k),"summary differs from event")
    need(all(e["ok"] is True and e["pending"] == 0 for e in select("rebuild")) and select("rebuild"),
         "rebuild evidence missing or failed")
    rebuilt = []
    for i,event in enumerate(events):
        if event["stage"] == "five_depth":
            prior = i-1
            if prior >= 0 and events[prior]["stage"] == "five_dimension_candidates":
                prior -= 1
            need(prior >= 0 and events[prior]["stage"] == "rebuild","missing depth rebuild")
            rebuilt.append(events[prior]["details"]["ok"])
    roles = {}
    for row in select("five_part"):
        need(roles.setdefault(row["file"],row["role"]) == row["role"],"inconsistent part role")
    return dict(data=data,worker=worker,five=five,roles=roles,root=project["dir"],strict=strict,
                rebuilt=rebuilt,commands=select("five_set_depth"),
                before=select("five_before_save"))


def _poses(transforms, keys, motion):
    result = {}
    need(set(transforms) == set(keys),"missing native transform")
    for key,values in transforms.items():
        angle,xyz = motion["pose"](values)
        if key != "sub":
            result[keys[key]] = [*xyz,angle]
    return result


def _session(capture, motion):
    data,worker,five = (capture[k] for k in ("data","worker","five"))
    root = PureWindowsPath(capture["root"])
    snapshot, = [s for s in five["snapshots"] if s["phase"] == "flexible"]
    saved = five["saved"]
    need(snapshot["solving"] == saved["solving"] == 1 and snapshot["file"] == saved["file"],
         "expected flexible solved assembly")
    components = snapshot["components"]
    by_stem = {PureWindowsPath(c["file"]).stem:c["id"] for c in components}
    keys = {k:by_stem[v] for k,v in motion["PARTS"].items()}
    instances = {}
    for c in components:
        need(PureWindowsPath(c["path"]) == PureWindowsPath(c["model"]) == root/c["file"],
             "foreign model reference")
        role = None if c["id"] == keys["sub"] else capture["roles"][c["file"]]
        instances[c["id"]] = dict(path=c["path"],role=role)
    mates = []
    for group,prefix in (("top_mates",""),("sub_mates",keys["sub"]+"/")):
        for m in saved[group]:
            need(type(m["type"]) is int and m["type"] in (0,1),"unexpected mate type")
            mates.append(dict(name=m["name"],kind=("coincident","concentric")[m["type"]],
                              refs=[prefix+k for k in m["refs"]],healthy=m["healthy"],locked=m["locked"]))

    views = []
    for v in five["sheet"]["views"]:
        need(PureWindowsPath(v["reference"]) == PureWindowsPath(v["model"]) == root/saved["file"],
             "unexpected drawing model")
        views.append(dict(name=v["name"],path=v["reference"],config=v["config"],
                          visible=v["visible"],stale=v["stale"]))
    config, = {v["config"] for v in views}
    bill = five["bom"]
    need(bill["type"] == 1 and bill["property"] == "MR_Role" and bill["linked"] is True
         and bill["table"] == bill["name"] and bill["view"] in {v["name"] for v in views},
         "missing linked parts-only bill")
    rows = []
    for r in bill["rows"]:
        ids = []
        for component in r["components"]:
            k = component["instance"]
            need(PureWindowsPath(component["path"]) == PureWindowsPath(instances[k]["path"])
                 == root/(r["partNumber"]+".SLDPRT"), "bill component points outside the assembly")
            ids.append(k)
        rows.append(dict(item=int(r["number"]),part=r["partNumber"]+".SLDPRT",role=r["role"],
                         quantity=r["count"],instances=ids))
    return keys,dict(root=capture["root"],pid=worker["sw_pid"],job=worker["job"],strict=capture["strict"],
                     plugin=worker["load_mode"] != "none",files=data["sha256"],config=config,instances=instances,
                     mates=mates,views=views,native_bom=bill["linked"],bom=rows,reopened=_poses(saved["poses"],keys,motion))


def _request(a, b, motion):
    keys,issue = _session(a,motion)
    other,reopen = _session(b,motion)
    need(keys == other and a["five"]["geometry"] == b["five"]["geometry"],"inconsistent mechanism")
    geometry = a["five"]["geometry"]
    pins = []
    for side,suffix,crank in (("left","L","a"),("right","R","b")):
        pins.extend([dict(mate="MR_Pivot"+suffix,refs=[keys["base"],keys[side]],xy_mm=[geometry[side],[0,0]]),
                     dict(mate="MR_Elbow"+suffix,refs=[keys[side],keys[side+"_link"]],
                          xy_mm=[[geometry[crank],0],[0,0]])])
    pins.append(dict(mate="MR_Closure",refs=[keys["left_link"],keys["right_link"]],
                     xy_mm=[[geometry[k],0] for k in "cd"]))
    intent = dict(assembly=a["five"]["saved"]["file"],drawing="FiveBar.SLDDRW",pdf="FiveBar.pdf",
                  auxiliary=["FiveRigid.SLDASM"],dof=2,ground=keys["base"],drivers=[keys["left"],keys["right"]],
                  pins=pins,tolerance_mm=.001,tolerance_deg=.001,min_motion_deg=1)
    depth = a["five"]["depth"]+b["five"]["depth"]
    need([x["phase"] for x in depth] == ["nominal","trial","restored","reopened","reopened"],
         "missing driving dimension readbacks")
    identities = {(r["file"],r["feature"],"@".join(r["dimension"].split("@")[:2])) for r in depth}
    need(len(identities)==1,"dimension identity changed")
    part,feature,dim = identities.pop()
    trial,restore = a["commands"]
    need(not b["commands"] and trial["status"] == restore["status"] == 0,"unexpected dimension commands")
    target = PureWindowsPath(issue["instances"][keys["right_link"]]["path"])
    intent["edit"] = dict(file=target.name,feature=trial["dimension"].split("@")[1],
                          nominal_mm=restore["to_mm"],trial_mm=trial["to_mm"])
    edit = dict(file=part,feature=feature,dimension=dim,
                samples=[dict(mm=r["depth_mm"],mm3=r["volume_mm3"],rebuilt=ok)
                         for r,ok in zip(depth,a["rebuilt"]+b["rebuilt"],strict=True)])
    measured = [s for s in a["five"]["samples"] if s["phase"]=="flexible" and s["step"] in ("initial","rebuilt")]
    need(measured and measured[0]["step"] == "initial" and not b["five"]["samples"],"missing initial pose")
    initial = _poses(measured[0]["poses"],keys,motion)
    segments = []
    for step in measured[1:]:
        need(step["step"]=="rebuilt" and step["command_deg"] != 0,"missing commanded rebuild")
        segments.append(dict(driver=keys[step["driver"]],direction=1 if step["command_deg"]>0 else -1,
                             pose=_poses(step["poses"],keys,motion)))
    before, = a["before"]
    saved = _poses(before["poses"],keys,motion)
    return dict(schema=1,model="planar_delivery",basis="controlled",intent=intent,edit=edit,issue=issue,
                reopen=reopen,motion=dict(method="viewport",initial=initial,segments=segments,saved=saved))


def convert(issue, reopen, functional=False):
    """Call the full receipt audits before translating captures to a portable record."""
    from mechrunbook.delivery import check
    a,b = Path(issue).absolute(),Path(reopen).absolute()
    need(a.resolve() != b.resolve(),"expected independent runs")
    audit = runpy.run_path(str(FIVE/"issue.py"))["audit"]
    raw_a,raw_b = _snapshot(a),_snapshot(b)
    report_a = audit(a,functional=functional)
    report_b = audit(b,parent=a,functional=functional)
    need(report_b["parent_replayed"] is True and report_b["parent_pid"] == report_a["host_pid"]
         and report_b["parent_strict_receipt"] is report_a["strict_receipt"],"wrong parent run")
    need(raw_a == _snapshot(a) and raw_b == _snapshot(b),"records changed during audit")
    first = _load(raw_a,report_a,"five-issue",functional)
    second = _load(raw_b,report_b,"five-reopen",functional)
    spec = _request(first,second,runpy.run_path(str(FIVE/"motion.py")))
    result = check(spec)
    need(not result["failed"],"reconciliation failed: "+", ".join(result["failed"]))
    return spec


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("issue",type=Path)
    parser.add_argument("reopen",type=Path)
    parser.add_argument("--functional",action="store_true",help="retain a separately audited exit warning")
    args = parser.parse_args()
    sys.path.insert(0,str(SOURCE))
    try:
        spec = convert(args.issue,args.reopen,args.functional)
        print(json.dumps(spec,ensure_ascii=True,allow_nan=False))
        return 0
    except (OSError,LookupError,ValueError,TypeError,RuntimeError,ArithmeticError) as exc:
        print(json.dumps(dict(status="ERROR",error=str(exc)),ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
